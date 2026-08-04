import os
import time
import traceback
from datetime import datetime, timezone

import mysql.connector
from mysql.connector import Error


DB_HOST = os.getenv("DBHOST", os.getenv("DB_HOST", "telemetry_dbservice"))
DB_USER = os.getenv("DBUSER", os.getenv("DB_USER", "fic_db_user"))
DB_PASSWORD = os.getenv("DBPASSWORD", os.getenv("DB_PASSWORD", "secret1234"))
DB_NAME = os.getenv("DBDATABASE", os.getenv("DB_NAME", "fic_data"))
DB_PORT = int(os.getenv("DBPORT", os.getenv("DB_PORT", "3306")))


TELEMETRY_FIELDS = (
    "container_id, latitude, longitude, temperature, humidity, "
    "door_open, current_driver_id, refrigerator_fan, time_stamp"
)


def _close_db_resources(cursor, connection):
    if cursor:
        cursor.close()
    if connection:
        connection.close()


def get_db_connection():
    """Return a MariaDB connection with startup retries."""
    retries = int(os.getenv("DB_CONNECT_RETRIES", "5"))
    delay = float(os.getenv("DB_CONNECT_RETRY_DELAY", "2"))
    last_error = None

    for _ in range(retries):
        try:
            return mysql.connector.connect(
                host=DB_HOST,
                user=DB_USER,
                password=DB_PASSWORD,
                database=DB_NAME,
                port=DB_PORT,
            )
        except Error as ex:
            last_error = ex
            print(f"DB connection failed, retrying in {delay}s: {ex}")
            time.sleep(delay)

    raise last_error if last_error else RuntimeError("Unknown DB connection error")


def _normalize_time_value(value):
    """Convert datetime-like values to a comparable Unix timestamp."""
    if value is None:
        raise ValueError("time value cannot be empty")

    if isinstance(value, (int, float)):
        return float(value)

    if isinstance(value, str):
        raw_value = value.strip()
        if not raw_value:
            raise ValueError("time value cannot be empty")

        try:
            return float(raw_value)
        except ValueError:
            parsed_value = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
            if parsed_value.tzinfo is None:
                parsed_value = parsed_value.replace(tzinfo=timezone.utc)
            return parsed_value.timestamp()

    raise ValueError("Unsupported time value type")


def register_new_telemetry(
    container_id,
    latitude,
    longitude,
    temperature,
    humidity,
    door_open,
    current_driver_id,
    refrigerator_fan,
    time_stamp,
):
    """Save telemetry row in DB, returns True on success."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        query = (
            "INSERT INTO telemetry "
            "(container_id, latitude, longitude, temperature, humidity, door_open, "
            "current_driver_id, refrigerator_fan, time_stamp) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
        )
        if isinstance(time_stamp, str):
            try:
                time_stamp = float(time_stamp)
            except ValueError:
                parsed_time = datetime.fromisoformat(time_stamp.replace("Z", "+00:00"))
                if parsed_time.tzinfo is None:
                    parsed_time = parsed_time.replace(tzinfo=timezone.utc)
                time_stamp = parsed_time.timestamp()

        cursor.execute(
            query,
            (
                container_id,
                latitude,
                longitude,
                temperature,
                humidity,
                door_open,
                current_driver_id,
                refrigerator_fan,
                time_stamp,
            ),
        )
        connection.commit()
        return True
    except Error:
        print("Error saving telemetry in DB")
        traceback.print_exc()
        if connection:
            connection.rollback()
        return False
    finally:
        _close_db_resources(cursor, connection)


def get_container_telemetries(container_id, limit=100):
    """Return telemetry list for a container ordered by latest first."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        query = (
            f"SELECT {TELEMETRY_FIELDS} "
            "FROM telemetry WHERE container_id = %s "
            "ORDER BY time_stamp DESC LIMIT %s"
        )
        cursor.execute(query, (container_id, int(limit)))
        rows = cursor.fetchall()
        return rows
    except Error:
        print("Error retrieving telemetries from DB")
        traceback.print_exc()
        return []
    finally:
        _close_db_resources(cursor, connection)


def get_latest_telemetry(container_id):
    """Return the latest telemetry row for a container or None."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        query = (
            f"SELECT {TELEMETRY_FIELDS} "
            "FROM telemetry WHERE container_id = %s "
            "ORDER BY time_stamp DESC LIMIT 1"
        )
        cursor.execute(query, (container_id,))
        row = cursor.fetchone()
        return row
    except Error:
        print("Error retrieving latest telemetry from DB")
        traceback.print_exc()
        return None
    finally:
        _close_db_resources(cursor, connection)


def query_telemetry(container_id, init_interval, end_interval):
    """Return telemetries for a container between two timestamps."""
    connection = None
    cursor = None
    try:
        start_time = _normalize_time_value(init_interval)
        end_time = _normalize_time_value(end_interval)

        if start_time > end_time:
            start_time, end_time = end_time, start_time

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        query = (
            f"SELECT {TELEMETRY_FIELDS} "
            "FROM telemetry WHERE container_id = %s AND time_stamp BETWEEN %s AND %s "
            "ORDER BY time_stamp DESC"
        )
        cursor.execute(query, (container_id, start_time, end_time))
        rows = cursor.fetchall()
        return rows
    except ValueError:
        print("Invalid telemetry interval")
        traceback.print_exc()
        return []
    except Error:
        print("Error querying telemetry from DB")
        traceback.print_exc()
        return []
    finally:
        _close_db_resources(cursor, connection)


def get_containers_last_position(container_ids):
    """Return the latest latitude/longitude for each requested container."""
    connection = None
    cursor = None
    try:
        if not container_ids:
            return "", []

        # Extract container_id from each dictionary item and keep user input order while removing duplicates.
        unique_ids = []
        for item in container_ids:
            # Handle both dict format ({"container_id": "..."}) and plain string format
            if isinstance(item, dict):
                container_id = item.get("container_id")
            else:
                container_id = item
            
            if container_id and container_id not in unique_ids:
                unique_ids.append(container_id)

        placeholders = ", ".join(["%s"] * len(unique_ids))
        query = (
            "SELECT t.container_id AS Container_id, t.latitude, t.longitude "
            "FROM telemetry t "
            "INNER JOIN ("
            "    SELECT container_id, MAX(time_stamp) AS max_time_stamp "
            "    FROM telemetry "
            f"    WHERE container_id IN ({placeholders}) "
            "    GROUP BY container_id"
            ") latest "
            "ON t.container_id = latest.container_id "
            "AND t.time_stamp = latest.max_time_stamp"
        )

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(query, tuple(unique_ids))
        rows = cursor.fetchall()

        rows_by_id = {row["Container_id"]: row for row in rows}
        ordered_rows = [rows_by_id[container_id] for container_id in unique_ids if container_id in rows_by_id]

        return "", ordered_rows
    except Error as ex:
        print("Error retrieving containers last position from DB")
        traceback.print_exc()
        return str(ex), []
    finally:
        _close_db_resources(cursor, connection)


def retrieve_containers_last_position(container_ids):
    return get_containers_last_position(container_ids)


