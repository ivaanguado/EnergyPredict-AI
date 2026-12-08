"""EnergyPredict AI: read-only public dashboard (Streamlit Community Cloud).

Reads the bundle published by the scheduled worker (see
docs/cloud-deployment.md). It never loads models, opens the SQLite database or
calls ENTSO-E, so it needs no API token.

Configuration: ENERGYPREDICT_PUBLICATION_URL (environment variable or
Streamlit secret), an HTTPS base URL or a local directory.
"""

import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from app.ui.components import (
    card,
    empty_state,
    info_list,
    inject_css,
    kpi_grid,
    page_header,
    section,
)
from app.ui.theme import (
    COLORS,
    METHOD_COLORS,
    METHOD_LABELS,
    PLOTLY_CONFIG,
    SPAIN_TZ,
    format_age,
    format_local,
    format_mw,
    format_pct,
    style_figure,
)
from app.views.benchmark import render_benchmark
from energypredict import __version__
from energypredict.publishing.remote import PublicationError, load_publication

SOURCE_KEY = "ENERGYPREDICT_PUBLICATION_URL"
STALE_AFTER_SECONDS = 3 * 3600

st.set_page_config(
    page_title="EnergyPredict AI | Demo pública",
    page_icon="⚡",
    layout="wide",
)
inject_css()


def publication_source():
    value = os.environ.get(SOURCE_KEY)
    if value:
        return value
    try:
        return st.secrets.get(SOURCE_KEY)
    except Exception:
        return None


@st.cache_data(ttl=600, show_spinner="Cargando datos publicados...")
def load_cached(source):
    return load_publication(source)


def local_series(series):
    return series.dt.tz_convert(SPAIN_TZ)


def bundle_age_seconds(manifest):
    generated = datetime.fromisoformat(manifest["generated_at_utc"])
    return (datetime.now(UTC) - generated).total_seconds()


# ============================================================
# SECCIONES
# ============================================================


def render_forecast(publication):
    predictions = publication.predictions

    if predictions is None or predictions.empty:
        empty_state(
            "Sin predicciones publicadas",
            "El worker todavía no ha publicado predicciones.",
            icon_name="clock",
        )
        return

    latest_hour = predictions["generation_hour_utc"].max()
    latest = predictions[predictions["generation_hour_utc"] == latest_hour]
    last_observation = latest["last_observation_utc"].max()

    kpi_grid(
        [
            {
                "label": "Última generación",
                "value": format_local(latest_hour, "%d/%m · %H:%M"),
                "caption": "Hora peninsular",
                "icon_name": "clock",
            },
            {
                "label": "Último dato real usado",
                "value": format_local(last_observation, "%d/%m · %H:%M"),
                "caption": "Fuente: ENTSO-E",
                "icon_name": "database",
            },
            {
                "label": "Horizonte máximo",
                "value": int(latest["horizon_hours"].max()),
                "unit": "h",
                "caption": "Ajustado a la frescura de los datos",
                "icon_name": "layers",
            },
        ]
    )

    section("Predicción más reciente", "Demanda prevista por método (MW).")

    fig = go.Figure()

    observations = publication.observations
    if observations is not None and not observations.empty:
        recent = observations[
            observations["datetime_utc"]
            >= latest["target_datetime_utc"].max() - pd.Timedelta(hours=48)
        ]
        fig.add_scatter(
            x=local_series(recent["datetime_utc"]),
            y=recent["demand_mw"],
            name="Demanda real",
            line={"color": COLORS["observed"], "width": 2},
        )

    for method, rows in latest.groupby("method"):
        rows = rows.sort_values("target_datetime_utc")
        fig.add_scatter(
            x=local_series(rows["target_datetime_utc"]),
            y=rows["predicted_demand_mw"],
            name=METHOD_LABELS.get(method, method),
            mode="lines+markers",
            line={"color": METHOD_COLORS.get(method), "width": 2},
        )

    style_figure(fig, y_title="MW")
    st.plotly_chart(fig, config=PLOTLY_CONFIG, width="stretch")

    table = latest.pivot_table(
        index="target_datetime_utc",
        columns="method",
        values="predicted_demand_mw",
    ).sort_index()
    table.index = [format_local(value, "%d/%m %H:%M") for value in table.index]
    table.columns = [METHOD_LABELS.get(c, c) for c in table.columns]
    st.dataframe(table.map(format_mw), width="stretch")


def render_metrics(publication):
    metrics = publication.metrics
    min_samples = publication.manifest.get("metrics_min_samples")

    if metrics is None or metrics.empty:
        empty_state(
            "Métricas aún no disponibles",
            f"Se publican cuando cada grupo reúne al menos {min_samples} "
            "horas evaluadas distintas.",
            icon_name="gauge",
        )
        return

    windows = {"7d": "Últimos 7 días", "30d": "Últimos 30 días", "all": "Todo"}
    available = [w for w in windows if w in set(metrics["window"])]
    window = (
        st.segmented_control(
            "Ventana",
            available,
            default=available[0],
            format_func=lambda w: windows[w],
            key="metrics_window",
        )
        or available[0]
    )

    subset = metrics[metrics["window"] == window]
    overall = subset[subset["horizon_hours"] == 0].set_index("method")

    if not overall.empty:
        kpi_grid(
            [
                {
                    "label": METHOD_LABELS.get(method, method),
                    "value": format_mw(row["mae_mw"]),
                    "unit": "MW",
                    "caption": f"MAE · {int(row['n_hours'])} h evaluadas",
                    "icon_name": "target",
                }
                for method, row in overall.iterrows()
            ]
        )

    by_horizon = subset[subset["horizon_hours"] > 0]
    if not by_horizon.empty:
        section("Error por horizonte", "MAE (MW) de las predicciones evaluadas.")
        fig = go.Figure()
        for method, rows in by_horizon.groupby("method"):
            fig.add_bar(
                x=rows["horizon_hours"],
                y=rows["mae_mw"],
                name=METHOD_LABELS.get(method, method),
                marker_color=METHOD_COLORS.get(method),
            )
        style_figure(fig, y_title="MAE (MW)", x_title="Horizonte (h)")
        st.plotly_chart(fig, config=PLOTLY_CONFIG, width="stretch")

    table = subset.assign(
        method=subset["method"].map(lambda m: METHOD_LABELS.get(m, m)),
        horizon_hours=subset["horizon_hours"].map(
            lambda h: "Todos" if h == 0 else str(h)
        ),
        mape_pct=subset["mape_pct"].map(format_pct),
    ).rename(
        columns={
            "method": "Método",
            "horizon_hours": "Horizonte (h)",
            "n_hours": "Horas",
            "mae_mw": "MAE (MW)",
            "rmse_mw": "RMSE (MW)",
            "mape_pct": "MAPE",
            "bias_mw": "Sesgo (MW)",
        }
    )
    st.dataframe(table.drop(columns=["window", "n"]), hide_index=True, width="stretch")
    st.caption(
        f"Solo se publican grupos con al menos {min_samples} horas evaluadas "
        "distintas. Sesgo = media(previsto − real)."
    )


def render_data_info(publication):
    manifest = publication.manifest
    tiers = manifest.get("tiers", {})
    labels = {
        "predictions": "Predicciones propias",
        "metrics": "Métricas agregadas",
        "observations": "Observaciones originales (ENTSO-E)",
    }

    card(
        "Datos publicados",
        info_list(
            [
                (labels.get(name, name), f"{info['rows']} filas")
                for name, info in tiers.items()
            ]
            + [
                ("Generado", format_local(manifest["generated_at_utc"])),
                ("Versión", manifest.get("app_version", "—")),
                ("Modelos", manifest.get("model_release", "—")),
            ]
        ),
        icon_name="database",
    )

    st.caption(manifest.get("attribution", ""))

    if not manifest.get("observations_licence_confirmed"):
        st.info(
            "Las observaciones originales de ENTSO-E no se publican en esta demo "
            "hasta confirmar su licencia de reutilización."
        )


# ============================================================
# PÁGINA
# ============================================================

SECTIONS = {
    "Predicción": ":material/bolt:",
    "Rendimiento": ":material/monitoring:",
    "Benchmark": ":material/science:",
    "Datos": ":material/info:",
}

source = publication_source()

try:
    publication = load_cached(source)
except PublicationError as error:
    page_header("EnergyPredict AI", "Demo pública de solo lectura")
    empty_state(
        "Datos no disponibles",
        f"No se pudo cargar la publicación: {error}",
        icon_name="alert",
    )
    st.stop()

age = bundle_age_seconds(publication.manifest)
freshness = (
    (f"Datos de hace {format_age(age)}", "ok")
    if age < STALE_AFTER_SECONDS
    else (f"Sin actualizar desde hace {format_age(age)}", "warn")
)

section_name = (
    st.segmented_control(
        "Sección",
        list(SECTIONS),
        default="Predicción",
        format_func=lambda name: f"{SECTIONS[name]} {name}",
        label_visibility="collapsed",
        key="cloud_nav",
    )
    or "Predicción"
)

page_header(
    "EnergyPredict AI",
    "Previsión horaria de la demanda eléctrica en España · demo de solo lectura",
    [freshness, (f"v{__version__}", "neutral")],
)

if section_name == "Predicción":
    render_forecast(publication)
elif section_name == "Rendimiento":
    render_metrics(publication)
elif section_name == "Benchmark":
    render_benchmark()
else:
    render_data_info(publication)

st.caption(publication.manifest.get("attribution", ""))
