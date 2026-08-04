import os
import time

from flask import Flask, jsonify, request
from flask_cors import CORS
import requests

app = Flask(__name__)
CORS(app)

TELEMETRY_ADDRESS = os.getenv("TELEMETRY_MICROSERVICE_ADDRESS", "localhost")
TELEMETRY_PORT = os.getenv("TELEMETRY_MICROSERVICE_PORT", "5001")
DEVICES_ADDRESS = os.getenv("DEVICES_MICROSERVICE_ADDRESS", "localhost")
DEVICES_PORT = os.getenv("DEVICES_MICROSERVICE_PORT", "5002")

TELEMETRY_URL = f"http://{TELEMETRY_ADDRESS}:{TELEMETRY_PORT}"
DEVICES_URL = f"http://{DEVICES_ADDRESS}:{DEVICES_PORT}"


# -------------------------
# GET /containers/
# GET /containers/active/
# -------------------------

def _get_active_containers_with_positions():
    try:
        resp = requests.get(f"{DEVICES_URL}/containers/sessions/", timeout=5)
        resp.raise_for_status()
        active_containers = resp.json()
    except Exception as e:
        print(f"Error fetching active containers: {e}")
        return None

    if not active_containers:
        return []

    payload = [{"container_id": item["container_id"]} for item in active_containers]

    try:
        resp = requests.get(
            f"{TELEMETRY_URL}/telemetry/positions/",
            json=payload,
            timeout=5,
        )
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"Error fetching positions: {e}")
        return None


@app.route("/containers/", methods=["GET"])
def get_containers():
    result = _get_active_containers_with_positions()
    if result is None:
        return jsonify({"error": "Error retrieving containers"}), 500
    return jsonify(result), 200


@app.route("/containers/active/", methods=["GET"])
def get_active_containers():
    result = _get_active_containers_with_positions()
    if result is None:
        return jsonify({"error": "Error retrieving containers"}), 500
    return jsonify(result), 200


# -------------------------
# GET /containers/telemetry/
# -------------------------

@app.route("/containers/telemetry/", methods=["GET"])
def get_container_telemetry():
    container_id = request.args.get("container_id")
    if not container_id:
        return jsonify({"error": "container_id parameter is required"}), 400

    end_interval = time.time()
    init_interval = end_interval - 300

    payload = [{
        "container_id": container_id,
        "init_interval": init_interval,
        "end_interval": end_interval,
    }]

    try:
        resp = requests.get(
            f"{TELEMETRY_URL}/telemetry/",
            json=payload,
            timeout=5,
        )
        resp.raise_for_status()
        return jsonify(resp.json()), 200
    except Exception as e:
        print(f"Error fetching telemetry: {e}")
        return jsonify({"error": "Error retrieving telemetry"}), 500


# -------------------------
# GET /containers/config/
# -------------------------

@app.route("/containers/config/", methods=["GET"])
def get_container_config():
    container_id = request.args.get("container_id")
    if not container_id:
        return jsonify({"error": "container_id parameter is required"}), 400

    try:
        resp = requests.get(
            f"{DEVICES_URL}/containers/config/",
            json={"container_id": container_id},
            timeout=5,
        )
        resp.raise_for_status()
        return jsonify(resp.json()), 200
    except Exception as e:
        print(f"Error fetching config: {e}")
        return jsonify({"error": "Error retrieving config"}), 500


# -------------------------
# POST /containers/config/
# -------------------------

@app.route("/containers/config/", methods=["POST"])
def update_container_config():
    container_id = request.values.get("container_id") or (request.get_json(silent=True) or {}).get("container_id")
    rate = request.values.get("rate") or (request.get_json(silent=True) or {}).get("rate")
    sampling = request.values.get("sampling") or (request.get_json(silent=True) or {}).get("sampling")

    if not container_id or rate is None or sampling is None:
        return jsonify({"result": "Error: Container params not updated"}), 500

    try:
        config_resp = requests.get(
            f"{DEVICES_URL}/containers/config/",
            json={"container_id": container_id},
            timeout=5,
        )
        config_resp.raise_for_status()
        config_data = config_resp.json()
        container_hostname = config_data.get("container_hostname", container_id)
    except Exception as e:
        print(f"Error fetching hostname for config update: {e}")
        return jsonify({"result": "Error: Container params not updated"}), 500

    payload = {
        "container_id": container_id,
        "container_hostname": container_hostname,
        "telemetry_rate": int(float(rate)),
        "sensors_rate": int(float(sampling)),
    }

    try:
        resp = requests.post(
            f"{DEVICES_URL}/containers/config/",
            json=payload,
            timeout=5,
        )
        resp.raise_for_status()
        return jsonify({"result": "Success: Container params updated"}), 200
    except Exception as e:
        print(f"Error updating config: {e}")
        return jsonify({"result": "Error: Container params not updated"}), 500


# -------------------------
# HEALTH
# -------------------------

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


# -------------------------
# MAIN
# -------------------------

if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "5003"))
    app.run(host=host, port=port)
