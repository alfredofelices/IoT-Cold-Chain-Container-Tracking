import os
import signal
import traceback

from flask import Flask, jsonify, request
from flask_cors import CORS
import requests

from devices_db_manager import (
    delete_all_containers,
    get_container_config,
    get_active_containers,
    get_all_containers,
    register_container_connection,
    register_container_disconnection,
    restore_container_config,
    retrieve_container,
    save_container_config,
)

app = Flask(__name__)
CORS(app)

REQUIRED_SESSION_FIELDS_POST = ["container_hostname"]        # server assigns the id
REQUIRED_SESSION_FIELDS_PUT  = ["container_id", "container_hostname"]  # id already known

REQUIRED_CONFIG_FIELDS = [
    "container_id",
    "container_hostname",
    "telemetry_rate",
    "sensors_rate",
]

PARAMS_NOT_UPDATED_MSG = {"result": "Error: Container params not updated"}


def _json_error(message, status_code=400):
    return jsonify({"error": message}), status_code


def _get_json_and_validate(required_fields):
    payload = request.get_json(silent=True)
    if not payload:
        return None, _json_error("Invalid or empty JSON body", 400)

    missing = [f for f in required_fields if f not in payload]
    if missing:
        return None, _json_error(f"Missing fields: {', '.join(missing)}", 400)

    return payload, None


def send_configuration_to_message_router(config_payload):
    host = os.getenv("MESSAGE_ROUTER_ADDRESS")
    port = os.getenv("MESSAGE_ROUTER_PORT")
    if not host or not port:
        return None

    try:
        return requests.post(
            "http://" + host + ":" + port + "/tachographs/params/",
            json=config_payload,
            timeout=5,
        )
    except requests.exceptions.ConnectionError:
        return None

# -------------------------
# CONTAINERS MANAGEMENT
# -------------------------

@app.route("/containers/", methods=["GET"])
def get_containers():
    """
    GET /containers/
    Returns all containers with their configuration.
    """
    try:
        containers = get_all_containers()
        return jsonify({
            "containers": containers,
            "total": len(containers)
        }), 200
    except Exception:
        traceback.print_exc()
        return jsonify({"error": "Error retrieving containers"}), 500


# -------------------------
# SESSIONS
# -------------------------

@app.route("/containers/sessions/", methods=["GET"])
def get_sessions():
    try:
        containers = get_active_containers()
        return jsonify(containers), 200
    except Exception:
        traceback.print_exc()
        return jsonify({"error": "Error retrieving active containers"}), 500


@app.route("/containers/sessions/", methods=["POST"])
def create_session():
    params, error_response = _get_json_and_validate(REQUIRED_SESSION_FIELDS_POST)
    if error_response:
        return error_response

    container_hostname = params["container_hostname"]

    try:
        container_id = register_container_connection(container_hostname)
    except Exception:
        traceback.print_exc()
        container_id = ""

    if container_id:
        return jsonify({
            "container_id": container_id,
            "container_hostname": container_hostname,
            "active": "True"
        }), 201

    return jsonify({
        "container_hostname": "",
        "Message": "Session could not be registered"
    }), 500


@app.route("/containers/sessions/", methods=["PUT"])
def close_session():
    params, error_response = _get_json_and_validate(REQUIRED_SESSION_FIELDS_PUT)
    if error_response:
        return error_response

    container_id = params["container_id"]

    try:
        success = register_container_disconnection(container_id)
    except Exception:
        traceback.print_exc()
        success = False

    if success:
        return jsonify({
            "container_id": container_id,
            "active": "False"
        }), 201

    return jsonify({
        "container_id": "",
        "Message": "Session disconnection could not be registered"
    }), 500


# -------------------------
# CONFIGURATION
# -------------------------

@app.route("/containers/config/", methods=["GET"])
def get_container_configuration():
    """
    GET /containers/config/
    Receives JSON body: {"container_id": "<id>"}
    Returns container configuration if it's active (status = 1)
    """
    params = request.get_json(silent=True)
    if not params:
        return jsonify({"result": "Error: Invalid or empty JSON body"}), 500

    container_id = params.get("container_id")

    if not container_id:
        return jsonify({"result": "Error: container_id is required"}), 400

    try:
        config = retrieve_container({"container_id": container_id})
    except Exception:
        traceback.print_exc()
        return jsonify({"result": "Error: Internal error retrieving container"}), 500

    if not config:
        return jsonify({"result": "Error: Container not found"}), 500

    return jsonify({
        "container_id": config.get("container_id"),
        "container_hostname": config.get("container_hostname"),
        "sensors_rate": config.get("sensors_rate"),
        "telemetry_rate": config.get("telemetry_rate"),
        "status": config.get("status")
    }), 200


def _update_container_configuration_impl(params):
    """Update container configuration directly in the database."""
    if not params:
        return jsonify(PARAMS_NOT_UPDATED_MSG), 500

    missing = [f for f in REQUIRED_CONFIG_FIELDS if f not in params]
    if missing:
        return jsonify(PARAMS_NOT_UPDATED_MSG), 500

    container_id = params["container_id"]

    try:
        old_config = get_container_config(container_id)
        hostname, config = save_container_config(
            container_id,
            params["container_hostname"],
            params["telemetry_rate"],
            params["sensors_rate"],
        )
    except Exception:
        traceback.print_exc()
        return jsonify(PARAMS_NOT_UPDATED_MSG), 500

    if config == {}:
        return jsonify(PARAMS_NOT_UPDATED_MSG), 500
    # Forward configuration to the message router so the IoT container receives it via MQTT
    router_resp = send_configuration_to_message_router(config)
    if router_resp is None or not router_resp.ok:
        # Rollback DB change if message router couldn't be reached
        restore_container_config(container_id, old_config or {})
        return jsonify(PARAMS_NOT_UPDATED_MSG), 500

    return jsonify({
        "container_hostname": hostname,
        "container_config": config,
    }), 200


@app.route("/tachographs/config/", methods=["POST"])
def update_tachograph_config():
    """POST /tachographs/config/ according to specification."""
    params, error_response = _get_json_and_validate(REQUIRED_CONFIG_FIELDS)
    if error_response:
        return jsonify(PARAMS_NOT_UPDATED_MSG), 500
    return _update_container_configuration_impl(params)


@app.route("/containers/config/", methods=["POST"])
def update_container_config():
    """Backward-compatible alias to update container configuration."""
    params, error_response = _get_json_and_validate(REQUIRED_CONFIG_FIELDS)
    if error_response:
        return jsonify(PARAMS_NOT_UPDATED_MSG), 500

    return _update_container_configuration_impl(params)


# -------------------------
# HEALTH CHECK
# -------------------------

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


# -------------------------
# MAIN
# -------------------------

def _shutdown_handler(signum, frame):
    print("Shutdown signal received — cleaning up containers from DB...")
    delete_all_containers()
    raise SystemExit(0)


signal.signal(signal.SIGTERM, _shutdown_handler)
signal.signal(signal.SIGINT, _shutdown_handler)


if __name__ == "__main__":
    host = os.getenv("HOST")
    port = int(os.getenv("PORT", "5002"))

    app.run(host=host, port=port)