import os
import json
import ast
import re
from datetime import datetime, timezone

from flask import Flask, jsonify, request

try:
    from flask_cors import CORS
except ImportError:
    def CORS(app):
        return app

from telemetry_db_manager import (
    get_container_telemetries,
    get_latest_telemetry,
    query_telemetry,
    register_new_telemetry,
    retrieve_containers_last_position,
)

app = Flask(__name__)
CORS(app)

REQUIRED_TELEMETRY_FIELDS = [
    "container_id",
    "latitude",
    "longitude",
    "temperature",
    "humidity",
    "door_open",
    "current_driver_id",
    "refrigerator_fan",
    "time_stamp",
]


def _telemetry_spec_error():
    return jsonify({"result": "Error registering telemetries"}), 500


def _read_json_payload():
    payload = request.get_json(silent=True)
    if payload is not None:
        return payload

    raw_body = request.get_data(as_text=True)
    if not raw_body:
        return None

    try:
        return json.loads(raw_body)
    except ValueError:
        pass

    # Windows curl.exe often sends JSON wrapped with single quotes.
    try:
        parsed = ast.literal_eval(raw_body)
        if isinstance(parsed, (dict, list)):
            return parsed
    except (ValueError, SyntaxError):
        pass

    # Last-resort fallback for quasi-JSON bodies where quotes are stripped by client/shell.
    # It extracts all container_id-like tokens and returns an equivalent JSON-list payload.
    matches = re.findall(r"(?:container_id|Container_id)\s*[:=]\s*['\"]?([A-Za-z0-9_.-]+)", raw_body)
    if matches:
        return [{"container_id": container_id} for container_id in matches]

    return None


def _normalize_door_open(value):
    if isinstance(value, str):
        return 1 if value.lower() == "true" else 0
    if isinstance(value, bool):
        return 1 if value else 0
    return int(value) if value is not None else 0


def _parse_spec_payload(payload):
    position = payload.get("Position", {})
    container_id = payload.get("Container_id") or payload.get("container_id")
    latitude = position.get("Latitude", payload.get("latitude"))
    longitude = position.get("Longitude", payload.get("longitude"))
    temperature = payload.get("Temperature", payload.get("temperature"))
    humidity = payload.get("Humidity", payload.get("humidity"))
    door_open = _normalize_door_open(
        payload.get("Door Open", payload.get("Door_Open", payload.get("door_open")))
    )
    driver = payload.get("Driver", payload.get("current_driver_id"))
    refrigerator_fan = payload.get("Refrigerator Fan", payload.get("Refrigerator_Fan", payload.get("refrigerator_fan")))
    timestamp = payload.get("time_stamp", payload.get("Timestamp"))

    required_ok = all(
        [
            container_id,
            latitude is not None,
            longitude is not None,
            temperature is not None,
            humidity is not None,
            timestamp is not None,
        ]
    )
    if not required_ok:
        return None

    return {
        "container_id": container_id,
        "latitude": float(latitude),
        "longitude": float(longitude),
        "temperature": float(temperature),
        "humidity": float(humidity),
        "door_open": door_open,
        "driver": str(driver) if driver else "Unknown",
        "refrigerator_fan": float(refrigerator_fan) if refrigerator_fan is not None else 0.0,
        "timestamp": _parse_timestamp(timestamp),
    }


def _parse_timestamp(value):
    if isinstance(value, (int, float)):
        return float(value)

    if isinstance(value, str):
        raw_value = value.strip()
        try:
            return float(raw_value)
        except ValueError:
            parsed_value = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
            if parsed_value.tzinfo is None:
                parsed_value = parsed_value.replace(tzinfo=timezone.utc)
            return parsed_value.timestamp()

    raise ValueError("Invalid timestamp")


# ============================================================================
# REQUIRED ENDPOINTS (SPECIFICATION)
# ============================================================================

# -------------------------
# CREATE TELEMETRY (POST /telemetry/)
# -------------------------
@app.route("/telemetry/", methods=["POST"])
def create_telemetry_spec():
    """
    Register new telemetry data according to specification.
    Expected fields:
    - Container_id, Position{Latitude, Longitude}, Temperature, Humidity,
      Door_Open, Driver, Refrigerator_Fan, Timestamp
    
    Returns:
    - 201: {"result": "Telemetry registered"}
    - 500: {"result": "Error registering telemetries"}
    """
    payload = _read_json_payload()
    if not payload:
        return _telemetry_spec_error()

    try:
        parsed_payload = _parse_spec_payload(payload)
        if not parsed_payload:
            return _telemetry_spec_error()

        success = register_new_telemetry(
            parsed_payload["container_id"],
            parsed_payload["latitude"],
            parsed_payload["longitude"],
            parsed_payload["temperature"],
            parsed_payload["humidity"],
            parsed_payload["door_open"],
            parsed_payload["driver"],
            parsed_payload["refrigerator_fan"],
            parsed_payload["timestamp"],
        )

        if success:
            return jsonify({"result": "Telemetry registered"}), 201
        return _telemetry_spec_error()

    except Exception:
        return _telemetry_spec_error()


# -------------------------
# GET TELEMETRY BY INTERVAL (GET /telemetry/)
# -------------------------
@app.route("/telemetry/", methods=["GET"])
def query_telemetry_spec():
    """
    Query telemetry by container and time interval according to specification.
    Receives a JSON list with one item containing:
    - container_id: Container identifier
    - init_interval: Start time (DD/MM/YYYY HH:MM:SS or Unix timestamp)
    - end_interval: End time (DD/MM/YYYY HH:MM:SS or Unix timestamp)
    
    Returns:
    - 200: List of telemetry records
    - 404: No data found
    - 400: Missing or invalid parameters
    """
    payload = _read_json_payload()
    if isinstance(payload, list) and payload:
        payload = payload[0]

    if not isinstance(payload, dict):
        return jsonify({"error": "Request body must be a JSON array"}), 500

    container_id = payload.get("container_id") or payload.get("Container_id")
    init_interval = payload.get("init_interval")
    end_interval = payload.get("end_interval")

    if not all([container_id, init_interval, end_interval]):
        return jsonify({"error": "Missing parameters: container_id, init_interval, end_interval"}), 400

    try:
        result = query_telemetry(container_id, init_interval, end_interval)
        return jsonify(result), 200
    except Exception as e:
        print(f"Error in query_telemetry_spec: {str(e)}")
        return jsonify({"error": str(e)}), 400


# -------------------------
# GET LAST POSITIONS (GET /telemetry/positions/)
# -------------------------
@app.route("/telemetry/positions/", methods=["GET"])
def get_positions_spec_get():
    """
    Get last positions of containers (GET endpoint).
    Receives a JSON list with one or more items containing container_id.
    
    Returns:
    - 200: List of containers with their last positions
    - 400: Missing or invalid parameters
    """
    payload = _read_json_payload()

    if payload is None:
        query_container_ids = request.args.getlist("container_id")
        if query_container_ids:
            payload = [{"container_id": container_id} for container_id in query_container_ids]
        else:
            return jsonify({"error": "Request body must be a JSON array"}), 400

    if isinstance(payload, dict):
        fallback_container_id = payload.get("container_id") or payload.get("Container_id")
        if fallback_container_id:
            payload = [{"container_id": fallback_container_id}]
        else:
            return jsonify({"error": "Request body must be a JSON array"}), 400

    if not isinstance(payload, list):
        return jsonify({"error": "Request body must be a JSON array"}), 400

    if not payload:
        return jsonify([]), 200

    normalized_payload = []
    for item in payload:
        if not isinstance(item, dict):
            return jsonify({"error": "Each item must include container_id"}), 400

        container_id = item.get("container_id") or item.get("Container_id")
        if not container_id:
            return jsonify({"error": "Each item must include container_id"}), 400

        normalized_payload.append({"container_id": str(container_id).strip()})

    try:
        error_message, result = retrieve_containers_last_position(normalized_payload)
        if error_message == "":
            return jsonify(result), 200
        else:
            return jsonify({"error": error_message}), 400
    except Exception as e:
        print(f"Error in get_positions_spec_get: {str(e)}")
        return jsonify({"error": str(e)}), 500


# -------------------------
# CREATE TELEMETRY (POST /telemetries/)
# -------------------------
@app.route("/telemetries/", methods=["POST"])
def create_telemetry():
    """Create telemetry with snake_case field names."""
    payload = request.get_json(silent=True)
    if not payload:
        return jsonify({"error": "Invalid or empty JSON body"}), 400

    missing = [field for field in REQUIRED_TELEMETRY_FIELDS if field not in payload]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    saved = register_new_telemetry(
        payload["container_id"],
        payload["latitude"],
        payload["longitude"],
        payload["temperature"],
        payload["humidity"],
        payload["door_open"],
        payload["current_driver_id"],
        payload["refrigerator_fan"],
        payload["time_stamp"],
    )

    if not saved:
        return jsonify({"error": "Error saving telemetry"}), 500

    return jsonify({"result": "Telemetry saved successfully"}), 201


# -------------------------
# GET TELEMETRIES BY CONTAINER
# -------------------------
@app.route("/telemetries/<container_id>", methods=["GET"])
def read_container_telemetries(container_id):
    raw_limit = request.args.get("limit", "100")

    try:
        limit = int(raw_limit)
    except ValueError:
        return jsonify({"error": "limit must be an integer"}), 400

    telemetries = get_container_telemetries(container_id, limit=limit)

    if not telemetries:
        return jsonify({"error": "No telemetry found for container"}), 404

    return jsonify(telemetries), 200


# -------------------------
# GET LATEST TELEMETRY
# -------------------------
@app.route("/telemetries/<container_id>/latest", methods=["GET"])
def read_latest_telemetry(container_id):
    telemetry = get_latest_telemetry(container_id)

    if telemetry is None:
        return jsonify({"error": "No telemetry found for container"}), 404

    return jsonify(telemetry), 200


# -------------------------
# QUERY BY INTERVAL
# -------------------------
@app.route("/telemetries/<container_id>/range", methods=["GET"])
def query_telemetry_interval(container_id):
    """
    Ejemplo:
    GET /telemetries/C1/range?start=1700000000&end=1800000000
    """

    start = request.args.get("start")
    end = request.args.get("end")

    if start is None or end is None:
        return jsonify({
            "error": "Missing query params: start and end are required"
        }), 400

    try:
        result = query_telemetry(container_id, start, end)
    except Exception:
        return jsonify({"error": "Invalid interval values"}), 400

    if not result:
        return jsonify({"message": "No data in interval"}), 404

    return jsonify(result), 200


# -------------------------
# LAST POSITIONS (MULTIPLE CONTAINERS)
# -------------------------
@app.route("/telemetry/positions/", methods=["POST"])
def query_containers_last_positions():
    """
    Get last positions of containers (POST endpoint).
    Body format: [{"Container_id": "uc3m-container-1"}, ...]
    """
    payload = request.get_json(silent=True)
    if payload is None:
        raw_body = request.get_data(as_text=True)
        if raw_body:
            try:
                payload = json.loads(raw_body)
            except ValueError:
                payload = None

    if not isinstance(payload, list):
        return jsonify({"error": "Request body must be a JSON array"}), 400

    container_ids = []
    for item in payload:
        if not isinstance(item, dict) or "Container_id" not in item:
            return jsonify({"error": "Each item must include Container_id"}), 400

        container_id = str(item["Container_id"]).strip()
        if not container_id:
            return jsonify({"error": "Container_id cannot be empty"}), 400

        container_ids.append(container_id)

    if not container_ids:
        return jsonify({"error": "At least one Container_id is required"}), 400

    error_message, result = retrieve_containers_last_position(container_ids)

    if error_message == "":
        return jsonify(result), 200
    else:
        return jsonify({"error": error_message}), 400


# -------------------------
# HEALTH CHECK
# -------------------------
@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


# -------------------------
# MAIN
# -------------------------
if __name__ == "__main__":
    HOST = os.getenv("HOST")
    PORT = int(os.getenv("PORT", "5001"))

    app.run(host=HOST, port=PORT)
