import os
import time
import traceback

import mysql.connector
from mysql.connector import Error


DB_HOST = os.getenv("DBHOST", os.getenv("DB_HOST", "dbservice"))
DB_USER = os.getenv("DBUSER", os.getenv("DB_USER", "fic_db_user"))
DB_PASSWORD = os.getenv("DBPASSWORD", os.getenv("DB_PASSWORD", "secret1234"))
DB_NAME = os.getenv("DBDATABASE", os.getenv("DB_NAME", "fic_data"))
DB_PORT = int(os.getenv("DBPORT", os.getenv("DB_PORT", "3306")))


CONTAINER_FIELDS = "container_id, container_hostname, telemetry_rate, sensors_rate, status"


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


def save_container_config(container_id, container_hostname, telemetry_rate, sensors_rate):
    """Save container config and return (hostname, config_dict) or ("", {}) on error."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            f"SELECT {CONTAINER_FIELDS} FROM containers WHERE container_id = %s",
            (container_id,),
        )
        current = cursor.fetchone()

        if not current:
            return "", {}

        cursor.execute(
            "UPDATE containers SET container_hostname = %s, telemetry_rate = %s, sensors_rate = %s "
            "WHERE container_id = %s",
            (container_hostname, telemetry_rate, sensors_rate, container_id),
        )
        connection.commit()

        config = {
            "container_id": container_id,
            "container_hostname": container_hostname,
            "telemetry_rate": telemetry_rate,
            "sensors_rate": sensors_rate,
        }
        return container_hostname, config

    except Error:
        print("Error saving container config in DB")
        traceback.print_exc()
        if connection:
            connection.rollback()
        return "", {}
    finally:
        _close_db_resources(cursor, connection)


def restore_container_config(container_id, old_config):
    """Restore old configuration after a failed integration call."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute(
            "UPDATE containers SET container_hostname = %s, telemetry_rate = %s, sensors_rate = %s "
            "WHERE container_id = %s",
            (
                old_config.get("container_hostname", ""),
                old_config.get("telemetry_rate", 0),
                old_config.get("sensors_rate", 0),
                container_id,
            ),
        )
        connection.commit()
        return True
    except Error:
        print("Error restoring container config in DB")
        traceback.print_exc()
        if connection:
            connection.rollback()
        return False
    finally:
        _close_db_resources(cursor, connection)


def get_container_config(container_id):
    """Return container config by id or None if not found."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            f"SELECT {CONTAINER_FIELDS} FROM containers WHERE container_id = %s",
            (container_id,),
        )
        return cursor.fetchone()
    except Error:
        print("Error retrieving container config from DB")
        traceback.print_exc()
        return None
    finally:
        _close_db_resources(cursor, connection)


def get_all_containers():
    """Return all containers."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            f"SELECT {CONTAINER_FIELDS} FROM containers ORDER BY container_id"
        )
        return cursor.fetchall()
    except Error:
        print("Error retrieving containers from DB")
        traceback.print_exc()
        return []
    finally:
        _close_db_resources(cursor, connection)

# -------------------------
# SESSIONS MANAGEMENT
# -------------------------

def get_active_containers():
    """Return list of active containers with id and hostname (status = 1)."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT container_id, container_hostname FROM containers WHERE status = 1 ORDER BY container_id"
        )
        return cursor.fetchall()
    except Error:
        print("Error retrieving active containers")
        traceback.print_exc()
        return []
    finally:
        _close_db_resources(cursor, connection)


def register_container_connection(container_hostname):
    """Assign the lowest available UC3M-Container-N id and insert a fresh record with default
    frequencies (10 s). Uses SELECT FOR UPDATE so concurrent registrations never collide.
    When containers disconnect their slot is freed, so IDs are always reused from 1 upward.
    Returns the assigned container_id string, or '' on failure."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        # Lock all existing rows so no other transaction can insert until we commit.
        # This prevents two simultaneous registrations from picking the same number.
        cursor.execute("SELECT container_id FROM containers FOR UPDATE")
        rows = cursor.fetchall()

        # Collect numbers already in use (e.g. "UC3M-Container-3" → 3)
        used = set()
        for (cid,) in rows:
            if cid and cid.startswith("UC3M-Container-"):
                try:
                    used.add(int(cid[len("UC3M-Container-"):]))
                except ValueError:
                    pass

        # Pick the smallest positive integer not currently taken
        seq_id = 1
        while seq_id in used:
            seq_id += 1
        container_id = f"UC3M-Container-{seq_id}"

        # Insert a fresh record with default frequencies
        cursor.execute(
            "INSERT INTO containers (container_id, container_hostname, telemetry_rate, sensors_rate, status) "
            "VALUES (%s, %s, 10, 10, 1) "
            "ON DUPLICATE KEY UPDATE container_hostname = VALUES(container_hostname), status = 1",
            (container_id, container_hostname)
        )

        connection.commit()
        return container_id

    except Error:
        print("Error registering container connection")
        traceback.print_exc()
        if connection:
            connection.rollback()
        return ""
    finally:
        _close_db_resources(cursor, connection)


def register_container_disconnection(container_id):
    """Delete the container record so the next reconnect starts fresh with default frequencies."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            "DELETE FROM containers WHERE container_id = %s",
            (container_id,)
        )

        if cursor.rowcount == 0:
            return False

        connection.commit()
        return True

    except Error:
        print("Error registering container disconnection")
        traceback.print_exc()
        if connection:
            connection.rollback()
        return False
    finally:
        _close_db_resources(cursor, connection)


def delete_all_containers():
    """Delete every container record (called on service shutdown)."""
    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor()
        cursor.execute("DELETE FROM containers")
        connection.commit()
        print(f"Shutdown cleanup: deleted {cursor.rowcount} container(s) from DB")
        return True
    except Error:
        print("Error deleting all containers on shutdown")
        traceback.print_exc()
        if connection:
            connection.rollback()
        return False
    finally:
        _close_db_resources(cursor, connection)


# -------------------------
# RETRIEVE CONTAINER (for config endpoint)
# -------------------------

def retrieve_container(params):
    """Retrieve container by params dict (expects container_id)."""
    container_id = params.get("container_id")

    if not container_id:
        return None

    connection = None
    cursor = None
    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            f"SELECT {CONTAINER_FIELDS} FROM containers WHERE container_id = %s",
            (container_id,)
        )

        return cursor.fetchone()

    except Error:
        print("Error retrieving container")
        traceback.print_exc()
        return None
    finally:
        _close_db_resources(cursor, connection)
