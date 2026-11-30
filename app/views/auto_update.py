import pandas as pd
import streamlit as st

from energypredict.storage.service_repository import (
    get_effective_service_status,
)

from energypredict.storage.history_repository import (
    get_history_metadata,
)

MONITOR_INTERVAL = 15


STATUS_LABELS = {
    "starting": "🟡 Iniciando servicio",
    "running": "🔵 Procesando datos",
    "waiting": "🟢 Servicio autónomo activo",
    "error": "🔴 Error en el último ciclo",
    "stopped": "⚪ Servicio detenido",
    "unresponsive": "🔴 Servicio sin respuesta",
}


def format_local_datetime(value):

    if value is None:
        return "Sin registros"

    timestamp = pd.Timestamp(value)

    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize("UTC")

    timestamp = timestamp.tz_convert(
        "Europe/Madrid"
    )

    return timestamp.strftime(
        "%d/%m/%Y · %H:%M:%S"
    )


def format_interval(seconds):

    if seconds % 60 == 0:
        return f"{seconds // 60} min"

    return f"{seconds} s"


@st.fragment(run_every=MONITOR_INTERVAL)
def render_auto_update():

    st.markdown("**Servicio autónomo**")

    try:
        status = get_effective_service_status()

    except Exception:
        st.caption(
            "🔴 No se pudo consultar el servicio."
        )
        return

    if status is None:
        st.caption(
            "⚪ Servicio no inicializado."
        )
        return

    # Detectar actualizaciones del histórico y del servicio
    try:

        metadata = get_history_metadata()

        stored_snapshot = metadata["retrieved_at_utc"]

        current_snapshot = st.session_state.get(
            "history_snapshot_utc"
        )

        last_success = status["last_success_utc"]

        previous_success = st.session_state.get(
            "last_service_success_utc"
        )

        history_updated = (
            stored_snapshot is not None
            and stored_snapshot != current_snapshot
        )

        cycle_completed = (
            last_success is not None
            and last_success != previous_success
        )

    except Exception:

        history_updated = False
        cycle_completed = False

    if history_updated or cycle_completed:

        st.session_state.last_service_success_utc = (
            last_success
        )

        st.rerun()

    effective_status = status["effective_status"]

    st.caption(
        STATUS_LABELS.get(
            effective_status,
            "⚪ Estado desconocido",
        )
    )

    # Información contextual del estado
    if effective_status == "starting":

        st.caption(
            "Preparando el primer ciclo."
        )

    elif effective_status == "running":

        st.caption(
            "Ejecutando el ciclo automático."
        )

    elif effective_status == "error":

        st.caption(
            "Se conservan los últimos datos válidos. "
            "El servicio volverá a intentarlo."
        )

    elif effective_status == "unresponsive":

        st.caption(
            "No se recibe el heartbeat del servicio. "
            "Comprueba el proceso autónomo."
        )

    elif effective_status == "stopped":

        st.caption(
            "La generación automática está detenida."
        )

    # Frecuencia del servicio
    interval = format_interval(
        status["interval_seconds"]
    )

    st.caption(
        f"Frecuencia: cada {interval}"
    )

    st.caption(
        "Generación: por ciclo horario"
    )

    # Fechas de ejecución
    st.caption(
        "Último intento: "
        + format_local_datetime(
            status["last_attempt_utc"]
        )
    )

    st.caption(
        "Último éxito: "
        + format_local_datetime(
            status["last_success_utc"]
        )
    )

    # Heartbeat
    heartbeat_age = status[
        "heartbeat_age_seconds"
    ]

    if (
        heartbeat_age is not None
        and effective_status != "stopped"
    ):

        st.caption(
            f"Último heartbeat: hace "
            f"{heartbeat_age:.0f} s"
        )

    # Ciclos ejecutados
    st.caption(
        f"Ciclos ejecutados: "
        f"{status['cycle_count']}"
    )

    # Resultados del último ciclo correcto
    st.markdown("**Último ciclo correcto**")

    if status["last_success_utc"] is None:

        st.caption(
            "Todavía no hay ciclos completados."
        )

    else:

        st.caption(
            "Observaciones procesadas: "
            f"{status['observations_processed']}"
        )

        st.caption(
            "Predicciones generadas: "
            f"{status['predictions_generated']}"
        )

        st.caption(
            "Predicciones evaluadas: "
            f"{status['predictions_evaluated']}"
        )

        st.caption(
            "Duplicados evitados: "
            f"{status['duplicates_skipped']}"
        )

        duration = status[
            "last_cycle_duration_seconds"
        ]

        if duration is not None:

            st.caption(
                f"Duración del ciclo: "
                f"{duration:.2f} s"
            )

    # Último error registrado
    if status["last_error"]:

        st.caption(
            f"Último error: {status['last_error']}"
        )