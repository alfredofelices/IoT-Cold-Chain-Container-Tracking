import socket
import threading
import datetime
import time
import json
import os
import subprocess
import paho.mqtt.client as mqtt
from GracefulKiller import GracefulKiller

# Estado unificado inicial
current_state = {
    "Position": {"Latitude": 0.0, "Longitude": 0.0},
    "Environment": {"Temperature": 0.0, "Humidity": 0.0},
    "Door": {"Status": "Close", "ID": ""},
    "Refrigerator": {"Status": "Off", "Velocidad": 0.0},
    "Timestamp": ""
}
state_lock = threading.Lock()

# Variables globales MQTT
# container_id is assigned by the server after authorization (UC3M-Container-N)
container_id = ""
connection_granted = False
disconnected = False
logs = []
number_telemetries_sent = 0
mqtt_client = None
telemetry_frequency = 10   # seconds between MQTT publishes to the broker
sensors_frequency = 10     # seconds between sensor readings (sent back via TCP)

monitor = GracefulKiller()


def get_host_name():
    try:
        bashCommandName = 'echo $HOSTNAME'
        host = subprocess.check_output(['bash', '-c', bashCommandName]).decode("utf-8")[0:-1]
        return host
    except:
        return "0.0.0.0"


def process_received_message(data):
    global current_state, logs
    try:
        msg = json.loads(data)
        msg_type = msg.get("Type")

        with state_lock:
            if msg_type == "GNSS":
                current_state["Position"] = msg["Position"]
            elif msg_type == "Environment":
                current_state["Environment"]["Temperature"] = msg["Temperature"]
                current_state["Environment"]["Humidity"] = msg["Humidity"]
            elif msg_type == "Door":
                current_state["Door"]["Status"] = msg["Status"]
                current_state["Door"]["ID"] = msg["ID"]
            elif msg_type == "Refrigerator":
                current_state["Refrigerator"]["Status"] = msg["Status"]
                current_state["Refrigerator"]["Velocidad"] = msg["Velocidad"]

            current_state["Timestamp"] = msg.get("Timestamp", str(datetime.datetime.now()))
            logs.append(dict(current_state))

            print("\n--- ESTADO ACTUALIZADO DEL GEMELO DIGITAL ---")
            print(json.dumps(current_state, indent=4))

    except json.JSONDecodeError:
        print("Error decodificando el mensaje JSON.")


def publish_telemetry(client):
    global number_telemetries_sent, logs
    STATE_TOPIC = "/fic/containers/" + get_host_name() + "/telemetry/"
    with state_lock:
        snapshot = list(logs)
    while number_telemetries_sent < len(snapshot):
        client.publish(STATE_TOPIC,
                       payload=json.dumps(snapshot[number_telemetries_sent]),
                       qos=1, retain=False)
        print(f"{datetime.datetime.now()} - Telemetría publicada: {snapshot[number_telemetries_sent]}")
        number_telemetries_sent += 1


def on_connect(client, userdata, flags, rc):
    print(f"{datetime.datetime.now()} - Conectado al broker con código: {rc}")
    if rc == 0:
        hostname = get_host_name()
        CONFIG_TOPIC = "/fic/containers/" + hostname + "/config/"
        client.subscribe(CONFIG_TOPIC)
        print(f"Suscrito a {CONFIG_TOPIC}")
        REQUEST_ACCESS_TOPIC = "/fic/containers/" + hostname + "/request_access/"
        # Send hostname as temporary identifier — server will assign the real UC3M-Container-N id
        request_access_message = {
            "Container_id": hostname,
            "Timestamp": datetime.datetime.timestamp(datetime.datetime.now()) * 1000
        }
        client.publish(REQUEST_ACCESS_TOPIC,
                       payload=json.dumps(request_access_message),
                       qos=1, retain=False)


def on_message(client, userdata, msg):
    global connection_granted, disconnected, telemetry_frequency, sensors_frequency, container_id
    print(f"{datetime.datetime.now()} - Mensaje recibido en {msg.topic}: {msg.payload.decode()}")

    if "config" in msg.topic:
        try:
            json_config_received = json.loads(msg.payload.decode())

            if "Authorization" in json_config_received:
                if json_config_received["Authorization"] == "True":
                    # Server sends back the assigned UC3M-Container-N id
                    assigned_id = json_config_received.get("Container_id", "")
                    if assigned_id:
                        container_id = assigned_id
                        print(f"Container ID asignado por el servidor: {container_id}")
                    print("Acceso concedido.")
                    connection_granted = True
                elif json_config_received["Authorization"] == "False":
                    print("Acceso denegado. Desconectando...")
                    disconnected = True
                    client.disconnect()

            if "Telemetry_Frequency" in json_config_received:
                telemetry_frequency = json_config_received["Telemetry_Frequency"]
                print(f"Frecuencia de telemetría actualizada a {telemetry_frequency}s")

            if "Sensors_Frequency" in json_config_received:
                sensors_frequency = json_config_received["Sensors_Frequency"]
                print(f"Frecuencia de sensores actualizada a {sensors_frequency}s")

        except Exception as e:
            print(f"Error procesando config: {e}")

def mqtt_communications():
    global mqtt_client, connection_granted, disconnected
    client = mqtt.Client()
    mqtt_client = client
    client.username_pw_set(username="fic_server", password="fic_password")
    client.on_connect = on_connect
    client.on_message = on_message

    hostname = get_host_name()
    SESSION_TOPIC = "/fic/containers/" + hostname + "/session/"
    # LWT uses hostname; message_router resolves the real container_id via its hostname→id map
    connection_dict = {"Container_id": hostname, "Status": "Off - Unregulate Disconnection"}
    client.will_set(SESSION_TOPIC, json.dumps(connection_dict))

    MQTT_SERVER = os.getenv("MQTT_SERVER_ADDRESS")
    MQTT_PORT = int(os.getenv("MQTT_SERVER_PORT"))
    client.connect(MQTT_SERVER, MQTT_PORT, 60)

    client.loop_start()

    while not disconnected:
        if connection_granted:
            publish_telemetry(client)
        time.sleep(telemetry_frequency)

    client.loop_stop()
    client.disconnect()


def client_listener(connection, address):
    while not monitor.kill_now:
        try:
            data = connection.recv(1024)
            if not data:
                break
            else:
                data = data.decode("utf-8")
                process_received_message(data)
                response = {"ok": str(time.time()), "Sampling_Frequency": sensors_frequency}
                connection.sendall(bytes(json.dumps(response), "utf-8"))
        except:
            break
    connection.close()


def main():
    # Hilo MQTT
    t_mqtt = threading.Thread(target=mqtt_communications, daemon=True)
    t_mqtt.start()

    HOST = get_host_name()
    PORT = int(os.getenv("PORT"))

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("", PORT))
        s.listen(4)
        print(f"Unidad de Control iniciada en {HOST}:{PORT}")
        while not monitor.kill_now:
            print("{} - Waiting for connection...".format(datetime.datetime.now()))
            connection, address = s.accept()
            threading.Thread(target=client_listener, args=(connection, address)).start()

    t_mqtt.join()


if __name__ == "__main__":
    main()
