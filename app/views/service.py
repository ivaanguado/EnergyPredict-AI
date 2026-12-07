"""Estado del servicio autónomo, datos almacenados y exportaciones Power BI."""

import pandas as pd
import streamlit as st

from app.ui.components import (
    card,
    empty_state,
    info_list,
    kpi_grid,
    section,
    service_pill_state,
)
from app.ui.theme import format_age, format_local, format_mw
from energypredict.exporting.powerbi_exporter import EXPORT_DIR
from energypredict.storage.history_repository import get_history_metadata
from energypredict.storage.service_repository import get_effective_service_status

STATUS_HELP = {
    "starting": "Preparando el primer ciclo.",
    "running": "Ejecutando el ciclo automático.",
    "waiting": "Esperando al siguiente ciclo programado.",
    "error": (
        "Se conservan los últimos datos válidos. El servicio volverá a intentarlo."
    ),
    "unresponsive": (
        "No se recibe el heartbeat del servicio. Comprueba el proceso autónomo."
    ),
    "stopped": "La generación automática está detenida.",
}

VARIANT_TO_KPI = {"ok": "ok", "info": "info", "error": "error", "neutral": "neutral"}


def _local(value):
    return format_local(value, "%d/%m/%Y · %H:%M:%S")


def render_exports():

    files = sorted(EXPORT_DIR.glob("*.csv")) if EXPORT_DIR.exists() else []

    if not files:
        st.info(
            "Todavía no hay exportaciones. "
            "El servicio las genera al final de cada ciclo.",
            icon=":material/info:",
        )
        return

    rows = []

    for path in files:
        stat = path.stat()

        with path.open("rb") as handle:
            lines = sum(1 for _ in handle)

        rows.append(
            {
                "Archivo": path.name,
                "Registros": max(0, lines - 1),
                "Tamaño (KB)": stat.st_size / 1024,
                "Actualizado": format_local(
                    pd.Timestamp(stat.st_mtime, unit="s"), "%d/%m/%Y %H:%M:%S"
                ),
            }
        )

    st.dataframe(
        pd.DataFrame(rows),
        width="stretch",
        hide_index=True,
        column_config={
            "Tamaño (KB)": st.column_config.NumberColumn(format="%.1f"),
        },
    )

    st.caption(f"Carpeta de exportación: {EXPORT_DIR}")


@st.fragment(run_every=15)
def render_service():

    try:
        status = get_effective_service_status()
        metadata = get_history_metadata()
    except Exception:
        st.error("No se pudo consultar el estado en SQLite.", icon=":material/error:")
        return

    if status is None:
        empty_state(
            "Servicio no inicializado",
            "Arranca el servicio autónomo con "
            "python -m energypredict.automation.service para descargar "
            "datos de ENTSO-E, generar y evaluar predicciones cada ciclo.",
            icon_name="repeat",
        )
        return

    label, variant = service_pill_state(status)
    effective = status.get("effective_status")
    heartbeat = status.get("heartbeat_age_seconds")

    success_age = None
    if status.get("last_success_utc"):
        success_age = (
            pd.Timestamp.now(tz="UTC") - pd.Timestamp(status["last_success_utc"])
        ).total_seconds()

    kpi_grid(
        [
            dict(
                label="Estado",
                value=label,
                caption=STATUS_HELP.get(effective, ""),
                variant=VARIANT_TO_KPI.get(variant, "neutral"),
                icon_name="activity",
            ),
            dict(
                label="Último ciclo correcto",
                value=f"hace {format_age(success_age)}"
                if success_age is not None
                else "—",
                caption=_local(status.get("last_success_utc")),
                variant="ok" if success_age is not None else "neutral",
                icon_name="check",
            ),
            dict(
                label="Heartbeat",
                value=f"hace {format_age(heartbeat)}"
                if heartbeat is not None and effective != "stopped"
                else "—",
                caption="Se emite cada 15 s mientras el servicio está activo",
                variant="info",
                icon_name="gauge",
            ),
            dict(
                label="Ciclos ejecutados",
                value=format_mw(status.get("cycle_count")),
                caption=(
                    f"Frecuencia: cada {status.get('interval_seconds', 0) // 60} min"
                    " · por ciclo horario"
                ),
                variant="violet",
                icon_name="repeat",
            ),
        ],
        min_width=200,
    )

    if status.get("last_error"):
        st.error(f"Último error: {status['last_error']}", icon=":material/error:")

    col1, col2, col3 = st.columns(3, gap="medium")

    with col1:
        duration = status.get("last_cycle_duration_seconds")
        card(
            "Resultados del último ciclo",
            info_list(
                [
                    (
                        "Observaciones procesadas",
                        format_mw(status.get("observations_processed")),
                    ),
                    (
                        "Predicciones generadas",
                        format_mw(status.get("predictions_generated")),
                    ),
                    (
                        "Predicciones evaluadas",
                        format_mw(status.get("predictions_evaluated")),
                    ),
                    (
                        "Duplicados evitados",
                        format_mw(status.get("duplicates_skipped")),
                    ),
                    (
                        "Duración",
                        f"{duration:.2f} s".replace(".", ",")
                        if duration is not None
                        else "—",
                    ),
                ]
            ),
            icon_name="activity",
        )

    with col2:
        card(
            "Ejecución",
            info_list(
                [
                    ("Iniciado", _local(status.get("started_at_utc"))),
                    ("Último intento", _local(status.get("last_attempt_utc"))),
                    ("Último éxito", _local(status.get("last_success_utc"))),
                    (
                        "Detenido",
                        _local(status.get("stopped_at_utc"))
                        if effective == "stopped"
                        else "—",
                    ),
                ]
            ),
            icon_name="clock",
        )

    with col3:
        card(
            "Histórico almacenado (ENTSO-E)",
            info_list(
                [
                    ("Registros horarios", format_mw(metadata.get("total_records"))),
                    ("Interpolados", format_mw(metadata.get("interpolated_records"))),
                    (
                        "Primera observación",
                        format_local(
                            metadata.get("first_observation_utc"), "%d/%m/%Y %H:%M"
                        ),
                    ),
                    (
                        "Última observación",
                        format_local(
                            metadata.get("last_observation_utc"), "%d/%m/%Y %H:%M"
                        ),
                    ),
                    ("Descargado", _local(metadata.get("retrieved_at_utc"))),
                ]
            ),
            icon_name="database",
        )

    section(
        "Exportaciones para Power BI",
        "CSV regenerados por el servicio al final de cada ciclo.",
    )

    render_exports()

    st.caption("Se actualiza automáticamente cada 15 s · Horas en Europe/Madrid")
