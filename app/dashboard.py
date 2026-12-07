import sys
from pathlib import Path

import streamlit as st

# ============================================================
# CONFIGURACIÓN DEL PROYECTO
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from app.ui.components import (
    data_freshness,
    freshness_caption,
    icon,
    info_list,
    inject_css,
    page_header,
    pill,
    service_pill_state,
)
from app.views.auto_update import render_auto_update
from app.views.benchmark import render_benchmark
from app.views.comparison import render_comparison
from app.views.performance import render_performance
from app.views.prediction import render_prediction
from app.views.service import render_service
from energypredict import __version__
from energypredict.storage.history_repository import (
    get_history_metadata,
)
from energypredict.storage.history_repository import (
    load_recent_history as load_stored_history,
)
from energypredict.storage.service_repository import (
    get_effective_service_status,
)
from predict import get_recent_history

st.set_page_config(
    page_title="EnergyPredict AI | Dashboard",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="auto",
)

inject_css()


# ============================================================
# ESTADO DE LA APLICACIÓN
# ============================================================

DEFAULT_STATE = {
    "prediction_result": None,
    "last_update": None,
    "executed_horizon": None,
    "prediction_error": False,
    "recent_history": None,
    "history_snapshot_utc": None,
    "history_source": None,
    "last_service_success_utc": None,
}

for key, value in DEFAULT_STATE.items():
    if key not in st.session_state:
        st.session_state[key] = value


# Consulta manual a ENTSO-E
@st.cache_data(ttl=300, show_spinner=False)
def load_recent_history():
    return get_recent_history()


# Sincronización con el histórico del servicio autónomo
def sync_stored_history():

    metadata = get_history_metadata()

    snapshot = metadata["retrieved_at_utc"]

    if metadata["total_records"] == 0:
        return False

    if (
        snapshot == st.session_state.history_snapshot_utc
        and st.session_state.recent_history is not None
    ):
        return False

    history = load_stored_history()

    if history.empty:
        return False

    st.session_state.recent_history = history

    st.session_state.history_snapshot_utc = snapshot

    st.session_state.history_source = "service"

    return True


# Carga inicial y sincronización
try:
    sync_stored_history()

except Exception:
    pass


# Consulta alternativa si todavía no existe histórico
if st.session_state.recent_history is None:
    with st.spinner("Consultando datos de ENTSO-E..."):
        try:
            st.session_state.recent_history = load_recent_history()

            st.session_state.history_source = "api"

        except Exception:
            st.session_state.recent_history = None


# ============================================================
# NAVEGACIÓN
# ============================================================

SECTIONS = {
    "Predicción": (
        ":material/bolt:",
        "Predicción de demanda",
        "Demanda eléctrica horaria en España con Random Forest "
        "y datos reales de ENTSO-E.",
    ),
    "Comparativa": (
        ":material/compare_arrows:",
        "Comparativa de modelos",
        "Métodos recursivo, directo e híbrido sobre los mismos datos de entrada.",
    ),
    "Rendimiento": (
        ":material/monitoring:",
        "Rendimiento en producción",
        "Predicciones registradas evaluadas frente a la demanda real publicada.",
    ),
    "Benchmark": (
        ":material/science:",
        "Benchmark fuera de muestra",
        "Validación rolling-origin sin fuga de información "
        "frente a referencias ingenuas.",
    ),
    "Servicio": (
        ":material/dns:",
        "Estado del servicio",
        "Worker autónomo, histórico almacenado y exportaciones para Power BI.",
    ),
}


def keep_section():
    """Impide que la navegación quede sin selección al repetir clic."""

    if st.session_state.nav is None:
        st.session_state.nav = st.session_state.get("last_nav", "Predicción")

    st.session_state.last_nav = st.session_state.nav


if "nav" not in st.session_state:
    st.session_state.nav = "Predicción"


# ============================================================
# BARRA LATERAL
# ============================================================

with st.sidebar:
    st.html(
        '<div class="ep-brand">'
        f'<div class="ep-brand-mark">{icon("bolt", 18)}</div>'
        '<div><div class="ep-brand-name">EnergyPredict AI</div>'
        '<div class="ep-brand-sub">Demand forecasting · España</div></div>'
        "</div>"
    )

    refresh_data = st.button(
        "Actualizar datos",
        help="Descarga de nuevo el histórico reciente desde ENTSO-E.",
        width="stretch",
        icon=":material/refresh:",
    )

    if refresh_data:
        with st.spinner("Actualizando datos..."):
            try:
                load_recent_history.clear()

                st.session_state.recent_history = load_recent_history()

                st.session_state.history_source = "api"

            except Exception:
                st.warning("No se pudieron actualizar los datos.")

    recent_history = st.session_state.recent_history
    freshness = data_freshness(recent_history)

    source_label = {
        "service": "Servicio autónomo",
        "api": "Consulta directa",
    }.get(st.session_state.history_source, "—")

    st.html(
        '<div class="ep-side-label" style="margin-top:0.9rem">Datos reales</div>'
        f"{pill(freshness['label'], freshness['variant'])}"
        '<div style="margin-top:0.55rem">'
        + info_list(
            [
                ("Fuente del histórico", source_label),
                ("Horas cargadas", freshness["records"]),
                ("Interpoladas", freshness["interpolated"]),
            ]
        )
        + "</div>"
    )

    st.caption(freshness_caption(freshness))

    st.divider()

    render_auto_update()

    st.divider()

    st.html(
        '<div class="ep-side-label">Plataforma</div>'
        + info_list(
            [
                ("Fuente de datos", "ENTSO-E Transparency"),
                ("Modelos", "Random Forest"),
                ("Región", "España"),
            ]
        )
    )

    st.caption(f"EnergyPredict AI · v{__version__}")


# ============================================================
# CABECERA Y CONTENIDO
# ============================================================

st.segmented_control(
    "Sección",
    list(SECTIONS),
    key="nav",
    format_func=lambda name: f"{SECTIONS[name][0]} {name}",
    label_visibility="collapsed",
    on_change=keep_section,
)

section_name = st.session_state.nav or "Predicción"
_, title, subtitle = SECTIONS[section_name]

try:
    service_status = get_effective_service_status()
except Exception:
    service_status = None

pills = [
    (freshness["label"], freshness["variant"]),
    service_pill_state(service_status),
]

if section_name == "Predicción" and st.session_state.last_update is not None:
    pills.append((f"Predicción {st.session_state.last_update:%H:%M:%S}", "info"))

page_header(title, subtitle, pills)

if section_name == "Predicción":
    render_prediction()

elif section_name == "Comparativa":
    render_comparison(st.session_state.recent_history)

elif section_name == "Rendimiento":
    render_performance()

elif section_name == "Benchmark":
    render_benchmark()

else:
    render_service()
