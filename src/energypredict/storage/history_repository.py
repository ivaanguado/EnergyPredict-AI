import numpy as np
import pandas as pd

from energypredict.storage.database import (
    get_connection,
    initialize_database,
)

REQUIRED_COLUMNS = [
    "datetime_utc",
    "demand_mw",
    "contains_interpolation",
]


def save_recent_history(history):
    """Guarda una copia completa del histórico reciente."""

    if history is None or history.empty:
        raise ValueError(
            "No hay datos históricos para almacenar."
        )

    missing_columns = set(REQUIRED_COLUMNS) - set(
        history.columns
    )

    if missing_columns:
        raise ValueError(
            f"Faltan columnas obligatorias: {missing_columns}"
        )

    data = history[REQUIRED_COLUMNS].copy()

    data["datetime_utc"] = pd.to_datetime(
        data["datetime_utc"],
        utc=True,
    )

    data["demand_mw"] = pd.to_numeric(
        data["demand_mw"],
        errors="raise",
    )

    if data.isna().any().any():
        raise ValueError(
            "El histórico contiene valores nulos."
        )

    if not np.isfinite(data["demand_mw"]).all():
        raise ValueError(
            "El histórico contiene valores no finitos."
        )

    if data["datetime_utc"].duplicated().any():
        raise ValueError(
            "El histórico contiene fechas duplicadas."
        )

    if (data["demand_mw"] <= 0).any():
        raise ValueError(
            "El histórico contiene valores de demanda inválidos."
        )

    if not data["contains_interpolation"].isin(
        [True, False]
    ).all():
        raise ValueError(
            "Los indicadores de interpolación no son válidos."
        )

    data = data.sort_values("datetime_utc")

    retrieved_at = pd.Timestamp.now(
        tz="UTC"
    ).isoformat()

    records = [
        (
            row.datetime_utc.isoformat(),
            float(row.demand_mw),
            int(row.contains_interpolation),
            retrieved_at,
        )
        for row in data.itertuples(index=False)
    ]

    initialize_database()

    connection = get_connection()

    try:
        with connection:

            connection.execute("""
                DELETE FROM recent_history
            """)

            connection.executemany("""
                INSERT INTO recent_history (
                    datetime_utc,
                    demand_mw,
                    contains_interpolation,
                    retrieved_at_utc
                )
                VALUES (?, ?, ?, ?)
            """, records)

        return len(records)

    finally:
        connection.close()


def load_recent_history():
    """Recupera el último histórico almacenado."""

    initialize_database()

    connection = get_connection()

    try:
        history = pd.read_sql_query("""
            SELECT
                datetime_utc,
                demand_mw,
                contains_interpolation
            FROM recent_history
            ORDER BY datetime_utc ASC
        """, connection)

    finally:
        connection.close()

    history["datetime_utc"] = pd.to_datetime(
        history["datetime_utc"],
        utc=True,
    )

    history["demand_mw"] = history[
        "demand_mw"
    ].astype(float)

    history["contains_interpolation"] = history[
        "contains_interpolation"
    ].astype(bool)

    return history


def get_history_metadata():
    """Obtiene información sobre el histórico almacenado."""

    initialize_database()

    connection = get_connection()

    try:
        row = connection.execute("""
            SELECT
                COUNT(*) AS total_records,
                MIN(datetime_utc) AS first_observation_utc,
                MAX(datetime_utc) AS last_observation_utc,
                MAX(retrieved_at_utc) AS retrieved_at_utc,
                COALESCE(
                    SUM(contains_interpolation),
                    0
                ) AS interpolated_records
            FROM recent_history
        """).fetchone()

        return dict(row)

    finally:
        connection.close()


if __name__ == "__main__":
    print("Repositorio del histórico operativo.")
    print("-" * 50)

    metadata = get_history_metadata()

    for key, value in metadata.items():
        print(f"{key}: {value}")
