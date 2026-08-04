import json
import logging
import os
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt
import requests
from flask import Flask, jsonify, request
from flask_cors import CORS



MQTT_SERVER_ADDRESS = os.getenv("MQTT_SERVER_ADDRESS", "mosquitto")
MQTT_SERVER_PORT = int(os.getenv("MQTT_SERVER_PORT", "1883"))
MQTT_TIMEOUT = int(os.getenv("MQTT_TIMEOUT", "60"))
MQTT_USER = os.getenv("MQTT_USER")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD")

TELEMETRY_API_URL = os.getenv("TELEMETRY_API_URL", "http://telemetry_microservice:5001").rstrip("/")
DEVICES_API_URL = os.getenv("DEVICES_API_URL", "http://devices_microservice:5002").rstrip("/")

HTTP_TIMEOUT = int(os.getenv("HTTP_TIMEOUT", "5"))
API_HOST = os.getenv("HOST", "0.0.0.0")
API_PORT = int(os.getenv("PORT", "5000"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("MessageRouter")

app = Flask(__name__)
CORS(app)

REQUIRED_CONFIG_FIELDS = [
    "container_id",
    "container_hostname",
    "telemetry_rate",
    "sensors_rate",
]


def _normalize_timestamp(value):
    if value is None:
        return datetime.now(timezone.utc).timestamp()

    if isinstance(value, (int, float)):
        return float(value)

    if isinstance(value, str):
        raw_value = value.strip()
        if not raw_value:
            return datetime.now(timezone.utc).timestamp()

        try:
            return float(raw_value)
        except ValueError:
            parsed_value = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
            if parsed_value.tzinfo is None:
                parsed_value = parsed_value.replace(tzinfo=timezone.utc)
            return parsed_value.timestamp()

    return datetime.now(timezone.utc).timestamp()


def _parse_container_tokens(topic):
    return [token for token in topic.split("/") if token]


def _extract_container_id(payload, topic):
    for key in ("container_id", "Container_id"):
        value = payload.get(key)
        if value:
            return str(value)

    tokens = _parse_container_tokens(topic)
    if not tokens:
        return ""

    if tokens[0] == "status" and len(tokens) >= 2:
        return tokens[1]

    if tokens[0] == "fic" and len(tokens) >= 3 and tokens[1] == "containers":
        return tokens[2]

    return tokens[0]


def _extract_container_hostname(payload, topic, container_id):
    for key in ("container_hostname", "Container_hostname"):
        value = payload.get(key)
        if value:
            return str(value)

    tokens = _parse_container_tokens(topic)
    if tokens and tokens[0] == "fic" and len(tokens) >= 4 and tokens[1] == "containers":
        return tokens[2]

    return container_id


def _normalize_telemetry_payload(payload, topic):
    container_id = payload.get("container_id") or payload.get("Container_id")
    if not container_id:
        container_id = _extract_container_id(payload, topic)

    position = payload.get("Position") or {}
    environment = payload.get("Environment") or {}
    door = payload.get("Door") or {}
    refrigerator = payload.get("Refrigerator") or {}

    latitude = position.get("Latitude", payload.get("latitude"))
    longitude = position.get("Longitude", payload.get("longitude"))
    temperature = payload.get("Temperature", environment.get("Temperature"))
    humidity = payload.get("Humidity", environment.get("Humidity"))
    door_open = payload.get("Door_Open")
    if door_open is None:
        door_status = door.get("Status")
        if isinstance(door_status, str):
            door_open = 1 if door_status.lower() == "open" else 0
        else:
            door_open = 1 if door_status else 0

    current_driver_id = payload.get("current_driver_id") or payload.get("Driver")
    if not current_driver_id:
        current_driver_id = door.get("ID") or "Unknown"
    if isinstance(current_driver_id, str) and current_driver_id.startswith("ID:"):
        current_driver_id = current_driver_id[3:]

    refrigerator_fan = payload.get("Refrigerator_Fan", refrigerator.get("Velocidad"))
    timestamp = _normalize_timestamp(payload.get("Timestamp") or payload.get("time_stamp"))

    required_values = [container_id, latitude, longitude, temperature, humidity]
    if any(value is None for value in required_values):
        return None

    return {
        "container_id": str(container_id),
        "latitude": float(latitude),
        "longitude": float(longitude),
        "temperature": float(temperature),
        "humidity": float(humidity),
        "door_open": int(door_open),
        "current_driver_id": str(current_driver_id),
        "refrigerator_fan": float(refrigerator_fan) if refrigerator_fan is not None else 0.0,
        "time_stamp": float(timestamp),
    }


class MQTTMessageRouter:
    """MQTT client that routes telemetry and session messages to REST APIs."""

    def __init__(self):
        self.client = mqtt.Client(client_id="message_router")
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message
        self.client.on_disconnect = self.on_disconnect
        self.connected = False
        self.hostname_to_container_id = {}

    def on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            logger.info("Connected to MQTT broker")
            self.connected = True
            for topic in (
                "telemetry/#",
                "status/#",
                "/fic/containers/+/telemetry/",
                "/fic/containers/+/status/",
                "/fic/containers/+/session/",
                "/fic/containers/+/request_access/",
            ):
                client.subscribe(topic, qos=1)
            logger.info("Subscribed to telemetry, status, session and request_access topics")
        else:
            logger.error(f"Failed to connect to MQTT broker. Return code: {rc}")
            self.connected = False

    def on_disconnect(self, client, userdata, rc):
        if rc != 0:
            logger.warning(f"Unexpected disconnection from MQTT broker. Return code: {rc}")
        else:
            logger.info("Disconnected from MQTT broker")
        self.connected = False

    def on_message(self, client, userdata, msg):
        try:
            topic = msg.topic
            payload_str = msg.payload.decode("utf-8", errors="replace")

            logger.info(f"Received message on topic: {topic}")

            if self._is_telemetry_topic(topic):
                self._handle_telemetry_message(payload_str, topic)
            elif self._is_presence_topic(topic):
                self._handle_presence_message(payload_str, topic)
            else:
                logger.warning(f"Unknown topic: {topic}")
        except Exception as exc:
            logger.error(f"Error processing message: {exc}")

    def _is_telemetry_topic(self, topic):
        return (
            topic.startswith("telemetry/")
            or topic.endswith("/telemetry/")
            or "/telemetry/" in topic
        )

    def _is_presence_topic(self, topic):
        return (
            topic.startswith("status/")
            or "/status/" in topic
            or topic.endswith("/request_access/")
            or topic.endswith("/session/")
            or "/request_access/" in topic
            or "/session/" in topic
        )

    def _handle_telemetry_message(self, payload_str, topic):
        try:
            payload = json.loads(payload_str)
        except json.JSONDecodeError as exc:
            logger.error(f"Invalid JSON in telemetry payload: {exc}")
            return

        normalized_payload = _normalize_telemetry_payload(payload, topic)
        if not normalized_payload:
            logger.error("Telemetry payload missing required fields")
            return

        topic_tokens = _parse_container_tokens(topic)
        if len(topic_tokens) >= 4 and topic_tokens[0] == "fic" and topic_tokens[1] == "containers":
            container_hostname = topic_tokens[2]
            mapped_container_id = self.hostname_to_container_id.get(container_hostname)
            if not mapped_container_id:
                mapped_container_id = self._resolve_container_id_by_hostname(container_hostname)
                if mapped_container_id:
                    self.hostname_to_container_id[container_hostname] = mapped_container_id
            if mapped_container_id:
                normalized_payload["container_id"] = mapped_container_id

        try:
            response = requests.post(
                f"{TELEMETRY_API_URL}/telemetry/",
                json=normalized_payload,
                timeout=HTTP_TIMEOUT,
            )

            if response.status_code in [200, 201]:
                logger.info(f"Telemetry forwarded successfully. Status: {response.status_code}")
            else:
                logger.warning(f"Telemetry API returned status: {response.status_code}")
        except requests.exceptions.RequestException as exc:
            logger.error(f"Failed to reach telemetry API: {exc}")

    def _handle_presence_message(self, payload_str, topic):
        try:
            payload = json.loads(payload_str)
        except json.JSONDecodeError:
            payload = {}

        if not isinstance(payload, dict):
            payload = {}

        container_id = _extract_container_id(payload, topic)
        container_hostname = _extract_container_hostname(payload, topic, container_id)
        status_value = str(
            payload.get("status")
            or payload.get("Status")
            or payload.get("message")
            or payload_str
        ).strip().lower()
        topic_value = topic.lower()

        is_offline_status = (
            "offline" in status_value
            or "disconnected" in status_value
            or "disconnect" in status_value
            or status_value.startswith("off")
        )

        is_request_access = topic.endswith("/request_access/") or "/request_access/" in topic

        if "offline" in topic_value or "disconnected" in topic_value or is_offline_status:
            # Use the hostname→id mapping to find the real container_id assigned by the server
            real_container_id = self.hostname_to_container_id.pop(container_hostname, None) or container_id
            self._register_device_disconnection(real_container_id)
            return

        if container_hostname:
            assigned_id = self._register_device_connection(container_hostname)
            if assigned_id:
                self.hostname_to_container_id[container_hostname] = assigned_id
            if is_request_access:
                self._send_authorization_response(assigned_id, container_hostname, bool(assigned_id))

    def _resolve_container_id_by_hostname(self, container_hostname):
        try:
            response = requests.get(
                f"{DEVICES_API_URL}/containers/sessions/",
                timeout=HTTP_TIMEOUT,
            )
            if response.status_code not in [200, 201]:
                return ""

            sessions = response.json()
            if not isinstance(sessions, list):
                return ""

            for session in sessions:
                if not isinstance(session, dict):
                    continue
                if str(session.get("container_hostname", "")).strip() == container_hostname:
                    resolved_id = str(session.get("container_id", "")).strip()
                    if resolved_id:
                        return resolved_id
        except requests.exceptions.RequestException as exc:
            logger.warning(f"Failed to resolve container_id for hostname {container_hostname}: {exc}")
        except ValueError:
            logger.warning("Invalid JSON while resolving active sessions")

        return ""

    def _send_authorization_response(self, container_id, container_hostname, authorized):
        if not self.connected:
            logger.warning("Skipping authorization response: MQTT client not connected")
            return

        topic = f"/fic/containers/{container_hostname}/config/"
        payload = {
            "Container_id": container_id,
            "Authorization": "True" if authorized else "False",
        }

        result = self.client.publish(topic, payload=json.dumps(payload), qos=1, retain=False)
        if result.rc == mqtt.MQTT_ERR_SUCCESS:
            logger.info(f"Authorization sent to {container_hostname}: {payload['Authorization']}")
        else:
            logger.warning(f"Failed to send authorization to {container_hostname}. MQTT rc={result.rc}")

    def _register_device_connection(self, container_hostname):
        """Register a new connection and return the server-assigned container_id, or '' on failure."""
        try:
            response = requests.post(
                f"{DEVICES_API_URL}/containers/sessions/",
                json={"container_hostname": container_hostname},
                timeout=HTTP_TIMEOUT,
            )

            if response.status_code in [200, 201]:
                assigned_id = response.json().get("container_id", "")
                logger.info(f"Device connection registered. Assigned id: {assigned_id}")
                return assigned_id
            else:
                logger.warning(f"Devices API returned status: {response.status_code}")
                return ""
        except requests.exceptions.ConnectionError:
            logger.error("Connection refused while registering device connection")
            return ""
        except requests.exceptions.RequestException as exc:
            logger.error(f"Failed to register device connection: {exc}")
            return ""

    def _register_device_disconnection(self, container_id):
        try:
            response = requests.put(
                f"{DEVICES_API_URL}/containers/sessions/",
                json={
                    "container_id": container_id,
                    "container_hostname": "",
                },
                timeout=HTTP_TIMEOUT,
            )

            if response.status_code in [200, 201]:
                logger.info(f"Device disconnection registered for {container_id}")
            else:
                logger.warning(f"Devices API returned status: {response.status_code}")
        except requests.exceptions.ConnectionError:
            logger.error("Connection refused while registering device disconnection")
        except requests.exceptions.RequestException as exc:
            logger.error(f"Failed to register device disconnection: {exc}")

    def send_configuration(self, container_id, container_hostname, parameter, value):
        if not self.connected:
            raise RuntimeError("MQTT client is not connected")

        topic = f"/fic/containers/{container_hostname}/config/"
        payload = {
            "container_id": container_id,
            "container_hostname": container_hostname,
            parameter: value,
        }

        if parameter == "telemetry_frequency":
            payload["Telemetry_Frequency"] = value
        elif parameter == "sensors_frequency":
            payload["Sensors_Frequency"] = value

        result = self.client.publish(topic, payload=json.dumps(payload), qos=1, retain=False)
        if result.rc != mqtt.MQTT_ERR_SUCCESS:
            raise RuntimeError(f"MQTT publish failed with code {result.rc}")

    def connect(self):
        retries = 5
        delay = 2

        for attempt in range(retries):
            try:
                logger.info(
                    f"Connecting to MQTT broker at {MQTT_SERVER_ADDRESS}:{MQTT_SERVER_PORT} "
                    f"(attempt {attempt + 1}/{retries})"
                )
                if MQTT_USER and MQTT_PASSWORD:
                    self.client.username_pw_set(username=MQTT_USER, password=MQTT_PASSWORD)
                self.client.connect(MQTT_SERVER_ADDRESS, MQTT_SERVER_PORT, MQTT_TIMEOUT)
                self.client.loop_start()
                logger.info("MQTT client loop started")
                return True
            except Exception as exc:
                logger.warning(f"Connection attempt {attempt + 1} failed: {exc}")
                if attempt < retries - 1:
                    time.sleep(delay)

        logger.error("Failed to connect to MQTT broker after all retries")
        return False


message_router = MQTTMessageRouter()


def _json_error(message, status_code=500):
    return jsonify({"Result": message}), status_code


@app.route("/containers/config/", methods=["POST"])
@app.route("/tachographs/params/", methods=["POST"])
def send_params():
    try:
        params = request.get_json(silent=True)
        if not params:
            return _json_error("Internal Server Error", 500)

        missing = [field for field in REQUIRED_CONFIG_FIELDS if field not in params]
        if missing:
            return _json_error("Internal Server Error", 500)

        message_router.send_configuration(
            params["container_id"],
            params["container_hostname"],
            "telemetry_frequency",
            params["telemetry_rate"],
        )
        message_router.send_configuration(
            params["container_id"],
            params["container_hostname"],
            "sensors_frequency",
            params["sensors_rate"],
        )
        return jsonify({"Result": "Configuration successfully sent"}), 201
    except Exception as exc:
        logger.error(f"Error sending configuration: {exc}")
        return _json_error("Internal Server Error", 500)


def main():
    if not message_router.connect():
        raise RuntimeError("Failed to connect to MQTT broker")

    app.run(host=API_HOST, port=API_PORT, debug=True, use_reloader=False)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        logger.error(f"Fatal error: {exc}")
        raise