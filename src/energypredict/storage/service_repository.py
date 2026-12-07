from datetime import datetime, timezone

from energypredict.storage.database import (
    get_connection,
    initialize_database,
)


def utc_now():
    """Devuelve la fecha actual en formato ISO UTC."""

    return datetime.now(timezone.utc).isoformat()


def get_service_status():
    """Obtiene el estado persistente del servicio."""

    initialize_database()

    connection = get_connection()

    try:
        row = connection.execute("""
            SELECT *
            FROM service_status
            WHERE id = 1
        """).fetchone()

        return dict(row) if row is not None else None

    finally:
        connection.close()

HEARTBEAT_TIMEOUTS = {
    "starting": 60,
    "running": 300,
    "waiting": 45,
    "error": 45,
}


def get_effective_service_status():
    """Calcula el estado efectivo del servicio."""

    status = get_service_status()

    if status is None:
        return None

    result = status.copy()

    registered_status = status["status"]
    heartbeat = status["heartbeat_utc"]

    result["effective_status"] = registered_status
    result["heartbeat_age_seconds"] = None
    result["heartbeat_timeout_seconds"] = None
    result["is_active"] = False

    if heartbeat is not None:
        heartbeat_datetime = datetime.fromisoformat(
            heartbeat
        )

        age_seconds = (
            datetime.now(timezone.utc)
            - heartbeat_datetime
        ).total_seconds()

        result["heartbeat_age_seconds"] = max(
            0.0,
            age_seconds,
        )

    if registered_status == "stopped":
        return result

    timeout = HEARTBEAT_TIMEOUTS.get(
        registered_status,
        45,
    )

    result["heartbeat_timeout_seconds"] = timeout

    if (
        heartbeat is None
        or result["heartbeat_age_seconds"] > timeout
    ):
        result["effective_status"] = "unresponsive"

        return result

    result["is_active"] = True

    return result

def mark_service_started(interval_seconds):
    """Registra el inicio de una nueva sesión."""

    if interval_seconds <= 0:
        raise ValueError(
            "El intervalo debe ser mayor que cero."
        )

    initialize_database()

    now = utc_now()

    connection = get_connection()

    try:
        connection.execute("""
            UPDATE service_status
            SET
                status = 'starting',
                started_at_utc = ?,
                stopped_at_utc = NULL,
                heartbeat_utc = ?,
                interval_seconds = ?,
                cycle_count = 0,
                last_error = NULL
            WHERE id = 1
        """, (
            now,
            now,
            interval_seconds,
        ))

        connection.commit()

    finally:
        connection.close()


def mark_cycle_started():
    """Registra el inicio de un ciclo automático."""

    now = utc_now()

    connection = get_connection()

    try:
        connection.execute("""
            UPDATE service_status
            SET
                status = 'running',
                last_attempt_utc = ?,
                heartbeat_utc = ?,
                cycle_count = cycle_count + 1
            WHERE id = 1
        """, (
            now,
            now,
        ))

        connection.commit()

    finally:
        connection.close()


def mark_cycle_success(results, duration_seconds):
    """Almacena los resultados del último ciclo correcto."""

    evaluation = results["evaluation"]
    generation = results["generation"]

    now = utc_now()

    connection = get_connection()

    try:
        connection.execute("""
            UPDATE service_status
            SET
                status = 'waiting',
                last_success_utc = ?,
                heartbeat_utc = ?,
                observations_processed = ?,
                predictions_generated = ?,
                predictions_evaluated = ?,
                duplicates_skipped = ?,
                last_cycle_duration_seconds = ?,
                last_error = NULL
            WHERE id = 1
        """, (
            now,
            now,
            evaluation["observations_saved"],
            generation["saved_predictions"],
            evaluation["predictions_evaluated"],
            generation["skipped_predictions"],
            duration_seconds,
        ))

        connection.commit()

    finally:
        connection.close()


def mark_cycle_error(error):
    """Registra un fallo sin almacenar información sensible."""

    now = utc_now()

    error_name = type(error).__name__

    connection = get_connection()

    try:
        connection.execute("""
            UPDATE service_status
            SET
                status = 'error',
                heartbeat_utc = ?,
                last_error = ?
            WHERE id = 1
        """, (
            now,
            error_name,
        ))

        connection.commit()

    finally:
        connection.close()


def update_heartbeat():
    """Actualiza la última señal de actividad."""

    connection = get_connection()

    try:
        connection.execute("""
            UPDATE service_status
            SET heartbeat_utc = ?
            WHERE id = 1
        """, (utc_now(),))

        connection.commit()

    finally:
        connection.close()


def mark_service_stopped():
    """Registra la detención controlada del servicio."""

    now = utc_now()

    connection = get_connection()

    try:
        connection.execute("""
            UPDATE service_status
            SET
                status = 'stopped',
                stopped_at_utc = ?,
                heartbeat_utc = ?
            WHERE id = 1
        """, (
            now,
            now,
        ))

        connection.commit()

    finally:
        connection.close()


if __name__ == "__main__":
    print("Repositorio del servicio operativo.")
    print("-" * 50)

    status = get_effective_service_status()

    for key, value in status.items():
        print(f"{key}: {value}")
