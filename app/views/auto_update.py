import pandas as pd
import streamlit as st

from app.ui.components import info_list, pill, service_pill_state
from app.ui.theme import format_age
from energypredict.storage.history_repository import (
    get_history_metadata,
)
from energypredict.storage.service_repository import (
    get_effective_service_status,
)

MONITOR_INTERVAL = 15


def format_local_datetime(value):

    if value is None:
        return "Sin registros"

    timestamp = pd.Timestamp(value)

    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize("UTC")

    timestamp = timestamp.tz_convert("Europe/Madrid")

    return timestamp.strftime("%d/%m · %H:%M:%S")


def format_interval(seconds):

    if seconds % 60 == 0:
        return f"{seconds // 60} min"

    return f"{seconds} s"


@st.fragment(run_every=MONITOR_INTERVAL)
def render_auto_update():

    try:
        status = get_effective_service_status()

    except Exception:
        st.html(pill("No se pudo consultar el servicio", "error"))
        return

    if status is None:
        st.html(pill("Servicio no inicializado", "neutral"))
        return

    # Detectar actualizaciones del histórico y del servicio
    try:
        metadata = get_history_metadata()

        stored_snapshot = metadata["retrieved_at_utc"]

        current_snapshot = st.session_state.get("history_snapshot_utc")

        last_success = status["last_success_utc"]

        previous_success = st.session_state.get("last_service_success_utc")

        history_updated = (
            stored_snapshot is not None and stored_snapshot != current_snapshot
        )

        cycle_completed = last_success is not None and last_success != previous_success

    except Exception:
        history_updated = False
        cycle_completed = False

    if history_updated or cycle_completed:
        st.session_state.last_service_success_utc = last_success

        st.rerun()

    label, variant = service_pill_state(status)

    rows = [
        ("Último éxito", format_local_datetime(status["last_success_utc"])),
        ("Frecuencia", f"cada {format_interval(status['interval_seconds'])}"),
    ]

    heartbeat_age = status["heartbeat_age_seconds"]

    if heartbeat_age is not None and status["effective_status"] != "stopped":
        rows.append(("Heartbeat", f"hace {format_age(heartbeat_age)}"))

    rows.append(("Ciclos", status["cycle_count"]))

    st.html(
        f'<div class="ep-side-label">Servicio autónomo</div>'
        f"{pill(label, variant)}"
        f'<div style="margin-top:0.55rem">{info_list(rows)}</div>'
    )

    if status["last_error"]:
        st.caption(f"Último error: {status['last_error']}")
