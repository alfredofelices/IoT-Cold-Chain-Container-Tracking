# IoT Cold-Chain Container Tracking

A simulated IoT platform for tracking refrigerated transport containers: sensor readings (GPS position, temperature, humidity, door status, refrigerator status) are generated, streamed over MQTT, ingested by a set of microservices, and displayed on a live web dashboard. Built as a university course project.

## Architecture

Two Docker Compose stacks, connected via a shared external Docker network (`iotcloudservices_fic-services`) and an MQTT broker.

### `IoTContainer/` — container simulator
- **SensorsSimulator** — generates a simulated GNSS route between points of interest (via the Google Routes API) plus temperature/humidity/door/refrigerator readings, sent over TCP to the control unit.
- **ControlUnit** — aggregates sensor state into a unified payload and publishes telemetry to the MQTT broker.
- `launch.sh` / `stop.sh` spin up **5 parallel container instances** (`contenedor_1`..`contenedor_5`), each its own Compose project, all joining the cloud stack's network.

### `IoTCloudServices/` — cloud backend
- **mosquitto** — MQTT broker that receives telemetry from every simulated container.
- **message_router** — Flask service subscribed to MQTT; forwards incoming telemetry to the devices/telemetry microservices over HTTP.
- **devices_microservice** / **telemetry_microservice** — Flask logic services, each backed by its own MySQL database, handling device registration/sessions and telemetry storage respectively.
- **webapp-backend** — Flask API that aggregates device and telemetry data for the frontend.
- **webapp-frontend** — static dashboard (container list, live positions, telemetry charts, configuration page).

```
SensorsSimulator → (TCP) → ControlUnit → (MQTT) → mosquitto → message_router → devices/telemetry microservices → webapp-backend → webapp-frontend
```

## Prerequisites
- Docker + Docker Compose

## Running it

1. Start the cloud backend first (it creates the shared network the simulators attach to):
   ```bash
   cd IoTCloudServices
   docker compose up -d --build
   ```
2. Set a Google API key (needed for route simulation) and start the container simulators:
   ```bash
   export GOOGLE_API_KEY=your_google_api_key
   cd IoTContainer
   ./launch.sh
   ```
   Stop them with `./stop.sh`.
3. Open the dashboard at [http://localhost:8888](http://localhost:8888).

## Contributors
Developed in collaboration with Mario Camara Latorre and Carmen Serrano Lopez.

## Notes
- `GOOGLE_API_KEY` must be set in your environment (or a `.env` file) before running `launch.sh` — no key is bundled with the repo.
- This is a student project, not production-hardened: database credentials in the compose files are placeholders and should be changed for any real deployment.
