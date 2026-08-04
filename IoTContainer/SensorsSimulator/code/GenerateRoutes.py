import googlemaps
from math import acos, sin, cos, radians


class RouteSimulator:
    EARTH_RADIUS_KM = 6371.0088

    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("A valid Google Maps API Key is required.")
        self.api_key = api_key
        self.gmaps = googlemaps.Client(key=api_key)

    def _decode_polyline(self, polyline_str: str):
        """High-performance generator for decoding Google polylines."""
        index, lat, lng = 0, 0, 0
        while index < len(polyline_str):
            res = []
            for _ in range(2):
                shift, result = 0, 0
                while True:
                    byte = ord(polyline_str[index]) - 63
                    index += 1
                    result |= (byte & 0x1f) << shift
                    shift += 5
                    if byte < 0x20: break
                res.append(~(result >> 1) if (result & 1) else (result >> 1))
            lat += res[0]
            lng += res[1]
            yield (lat / 100000.0, lng / 100000.0)

    def _calculate_distance(self, p1: dict, p2: dict) -> float:
        """Haversine-based distance between two points in KM with safety clipping."""
        try:
            cos_val = cos(radians(p1["lat"])) * cos(radians(p2["lat"])) * \
                      cos(radians(p2["lng"]) - radians(p1["lng"])) + \
                      sin(radians(p1["lat"])) * sin(radians(p2["lat"]))
            return self.EARTH_RADIUS_KM * acos(min(1.0, max(-1.0, cos_val)))
        except ValueError:
            return 0.0

    def _parse_duration(self, duration_str: str) -> float:
        """Converts Routes API duration string (e.g. '123s') to float seconds."""
        return float(duration_str.rstrip('s'))

    def get_simulation_points(self, origin: str, destination: str, min_distance_m: int = 10):
        response = self.gmaps.directions(origin, destination, mode="driving")
        steps = response[0]["legs"][0]["steps"]
        simulation = []

        for step in steps:
            # v2 uses distanceMeters and duration strings
            dist_total = step["distance"]["value"]
            time_total = step["duration"]["value"]
            if time_total == 0: continue

            avg_speed_ms = dist_total / time_total
            path = list(self._decode_polyline(step["polyline"]["points"]))

            p_start = {"lat": path[0][0], "lng": path[0][1]}

            for i in range(1, len(path)):
                p_end = {"lat": path[i][0], "lng": path[i][1]}
                dist_seg = self._calculate_distance(p_start, p_end) * 1000

                # Only record if we've moved significantly or hit a step boundary
                if dist_seg >= min_distance_m or i == len(path) - 1:
                    simulation.append({
                        "origin": p_start,
                        "destination": p_end,
                        "speed_kmh": round(avg_speed_ms * 3.6, 2),
                        "duration_s": round(dist_seg / avg_speed_ms, 2) if avg_speed_ms > 0 else 0
                    })
                    p_start = p_end

        return simulation


if __name__ == '__main__':
    # Ensure you use a valid key from the [Google Cloud Console](https://console.cloud.google.com/)
    simulator = RouteSimulator(api_key="AIzaSyBqtanLN2gp2rwif6VQhw-dlG5gDu0AEmk")

    try:
        route_data = simulator.get_simulation_points("Ayuntamiento de San Martín de la Vega", "Ayuntamiento de El Álamo")
        print(f"Simulation generated with {len(route_data)} segments.")
        for segment in route_data[:3]:  # Print first 3 segments
            print(segment)
    except Exception as e:
        print(f"Failed to generate simulation: {e}")