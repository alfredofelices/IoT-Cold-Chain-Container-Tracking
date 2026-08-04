import datetime
import json
import os
import random
import socket
import string
import threading
import time

from GenerateRoutes import RouteSimulator

# ── Configuracion ──────────────────────────────────────────────────
GOOGLE_API_KEY   = os.getenv("GOOGLE_API_KEY", "")
SAMPLE_FREQUENCY = int(os.getenv("SAMPLE_FREQUENCY", "10"))

POINTS_OF_INTEREST = [
    "Ayuntamiento de Buitrago de Lozoya",
    "Ayuntamiento de El Escorial",
    "Ayuntamiento de Torrelaguna",
    "Ayuntamiento de Arganda del Rey",
    "Ayuntamiento de San Martín de la Vega",
    "Ayuntamiento de El Álamo",
    "Ayuntamiento de Alcala de Henares",
    "Ayuntamiento de Leganes",
    "Ayuntamiento de Villanueva del Pardillo"

]

_shared_temperature = {"value": random.uniform(0.0, 30.0)}
_temp_lock          = threading.Lock()


def _now():
    return datetime.datetime.now().isoformat()

def _generate_driver_id():
    digits = "".join(str(random.randint(0, 9)) for _ in range(8))
    letter = random.choice(string.ascii_uppercase)
    return f"{digits}{letter}"


# ── Hilo 1 – GNSS ─────────────────────────────────────────────────
def simulate_positions():
    is_driver      = 0
    driver_present = 0
    my_frequency   = SAMPLE_FREQUENCY
    UC_SIMULATOR_HOST = os.getenv("UC_SIMULATOR_HOST")
    UC_SIMULATOR_PORT = int(os.getenv("UC_SIMULATOR_PORT"))

    simulator = RouteSimulator(api_key=GOOGLE_API_KEY)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.connect((UC_SIMULATOR_HOST, UC_SIMULATOR_PORT))
        while True:
            origin, destination = random.sample(POINTS_OF_INTEREST, 2)
            try:
                route_data = simulator.get_simulation_points(origin, destination)
                for segment in route_data:
                    pos = segment["origin"]
                    simulated_value = {
                        "Type": "GNSS",
                        "Position": {
                            "Latitude":  pos["lat"],
                            "Longitude": pos["lng"],
                        },
                        "Timestamp": _now(),
                    }
                    s.sendall(bytes(json.dumps(simulated_value), "utf-8"))
                    data = s.recv(1024)
                    try:
                        my_frequency = json.loads(data.decode("utf-8")).get("Sampling_Frequency", my_frequency)
                    except Exception:
                        pass
                    time.sleep(my_frequency)
            except Exception as e:
                print(f"{_now()} - [GNSS] Error: {e}")
                time.sleep(my_frequency)


# ── Hilo 2 – Temperatura y Humedad ────────────────────────────────
def simulate_environment():
    is_driver      = 0
    driver_present = 0
    my_frequency   = SAMPLE_FREQUENCY
    UC_SIMULATOR_HOST = os.getenv("UC_SIMULATOR_HOST")
    UC_SIMULATOR_PORT = int(os.getenv("UC_SIMULATOR_PORT"))

    temperature = random.uniform(0.0, 30.0)
    humidity    = random.uniform(30.0, 90.0)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.connect((UC_SIMULATOR_HOST, UC_SIMULATOR_PORT))
        while True:
            temperature += temperature * 0.05 * random.uniform(-1.0, 1.0)
            humidity    += humidity    * 0.05 * random.uniform(-1.0, 1.0)
            temperature  = max(0.0, min(50.0,  temperature))
            humidity     = max(0.0, min(100.0, humidity))
            with _temp_lock:
                _shared_temperature["value"] = temperature
            simulated_value = {
                "Type":        "Environment",
                "Temperature": round(temperature, 2),
                "Humidity":    round(humidity, 2),
                "Timestamp":   _now(),
            }
            s.sendall(bytes(json.dumps(simulated_value), "utf-8"))
            data = s.recv(1024)
            try:
                my_frequency = json.loads(data.decode("utf-8")).get("Sampling_Frequency", my_frequency)
            except Exception:
                pass
            time.sleep(my_frequency)


# ── Hilo 3 – Apertura de Puertas ──────────────────────────────────
def simulate_door():
    is_driver      = 0
    driver_present = 0
    my_frequency   = SAMPLE_FREQUENCY
    UC_SIMULATOR_HOST = os.getenv("UC_SIMULATOR_HOST")
    UC_SIMULATOR_PORT = int(os.getenv("UC_SIMULATOR_PORT"))

    driver_id = _generate_driver_id()
    is_open   = False

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.connect((UC_SIMULATOR_HOST, UC_SIMULATOR_PORT))
        while True:
            if random.random() < 0.3:
                is_open = not is_open
                if is_open:
                    driver_id = _generate_driver_id()
            simulated_value = {
                "Type":      "Door",
                "Status":    "Open" if is_open else "Close",
                "ID":        f"ID:{driver_id}" if is_open else "",
                "Timestamp": _now(),
            }
            s.sendall(bytes(json.dumps(simulated_value), "utf-8"))
            data = s.recv(1024)
            try:
                my_frequency = json.loads(data.decode("utf-8")).get("Sampling_Frequency", my_frequency)
            except Exception:
                pass
            time.sleep(my_frequency)


# ── Hilo 4 – Refrigerador ─────────────────────────────────────────
def simulate_refrigerator():
    is_driver      = 0
    driver_present = 0
    my_frequency   = SAMPLE_FREQUENCY
    UC_SIMULATOR_HOST = os.getenv("UC_SIMULATOR_HOST")
    UC_SIMULATOR_PORT = int(os.getenv("UC_SIMULATOR_PORT"))

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.connect((UC_SIMULATOR_HOST, UC_SIMULATOR_PORT))
        while True:
            with _temp_lock:
                temp = _shared_temperature["value"]
            if temp > 25.0:
                status    = "On"
                velocidad = min(100.0, 80.0 + 2.0 * (temp - 25.0))
            else:
                status    = "Off"
                velocidad = 0.0
            simulated_value = {
                "Type":      "Refrigerator",
                "Status":    status,
                "Velocidad": round(velocidad, 2),
                "Timestamp": _now(),
            }
            s.sendall(bytes(json.dumps(simulated_value), "utf-8"))
            data = s.recv(1024)
            try:
                my_frequency = json.loads(data.decode("utf-8")).get("Sampling_Frequency", my_frequency)
            except Exception:
                pass
            time.sleep(my_frequency)


# ── Main ──────────────────────────────────────────────────────────
if __name__ == '__main__':
    startup_delay = int(os.getenv("STARTUP_DELAY", "5"))
    time.sleep(startup_delay)

    t1 = threading.Thread(target=simulate_positions, args=(), daemon=True)
    t1.start()
    t2 = threading.Thread(target=simulate_environment, args=(), daemon=True)
    t2.start()
    t3 = threading.Thread(target=simulate_door, args=(), daemon=True)
    t3.start()
    t4 = threading.Thread(target=simulate_refrigerator, args=(), daemon=True)
    t4.start()

    t1.join()
    t2.join()
    t3.join()
    t4.join()