import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app.ui.components import (
    empty_state,
    kpi_grid,
    section,
)
from app.ui.theme import (
    COLORS,
    PLOTLY_CONFIG,
    SPAIN_TZ,
    format_mw,
    format_pct,
    style_figure,
)
from energypredict.storage.prediction_repository import (
    save_prediction,
)
from predict import (
    get_horizon_limits,
    predict_next_hour,
)

METHOD_MAP = {
    "Recursivo": "recursive",
    "Directo": "direct",
    "Híbrido": "hybrid",
}

METHOD_LABELS = {value: key for key, value in METHOD_MAP.items()}

HISTORY_PERIODS = {
    "24 horas": 24,
    "48 horas": 48,
    "7 días": 168,
}


def render_controls(recent_history):
    """Panel de configuración: método, horizonte y periodo."""

    with st.container(border=True):
        col_method, col_horizon, col_period, col_action = st.columns(
            [1.1, 1.6, 1, 1],
            gap="medium",
            vertical_alignment="bottom",
        )

        with col_method:
            method = st.selectbox(
                "Método de predicción",
                list(METHOD_MAP),
            )

        max_horizon = 0
        delay_hours = None

        if recent_history is not None and not recent_history.empty:
            limits = get_horizon_limits(
                recent_history,
                METHOD_MAP[method],
            )

            max_horizon = limits["max_horizon"]
            delay_hours = limits["delay_hours"]

        with col_horizon:
            if max_horizon > 1:
                horizon = st.slider(
                    "Horizonte de predicción",
                    min_value=1,
                    max_value=max_horizon,
                    value=min(3, max_horizon),
                    format="%d h",
                )

            elif max_horizon == 1:
                horizon = 1
                st.info("Horizonte disponible: 1 hora.")

            else:
                horizon = None
                st.warning("No hay un horizonte válido disponible para este método.")

        with col_period:
            history_period = st.selectbox(
                "Periodo histórico",
                list(HISTORY_PERIODS),
                index=0,
            )

        with col_action:
            generate = st.button(
                "Generar predicción",
                type="primary",
                width="stretch",
                disabled=(max_horizon <= 0),
                icon=":material/bolt:",
            )

        details = []

        if delay_hours is not None:
            details.append(f"Retraso de ENTSO-E: {delay_hours} h")
            details.append(f"Horizonte máximo disponible: {max_horizon} h")

        details.append("Horizonte contado desde la hora actual redondeada hacia abajo.")

        st.caption(" · ".join(details))

    return method, horizon, HISTORY_PERIODS[history_period], generate


def run_prediction(method, horizon):

    with st.spinner("Ejecutando el modelo con los datos disponibles..."):
        try:
            new_result = predict_next_hour(
                method=METHOD_MAP[method],
                horizon=horizon,
                return_data=True,
                history=st.session_state.recent_history,
            )

            st.session_state.prediction_result = new_result

            try:
                save_prediction(
                    result=new_result,
                    horizon=horizon,
                )
            except Exception:
                st.warning(
                    "La predicción se ha generado, pero no "
                    "se ha podido guardar en la base de datos."
                )

            st.session_state.last_update = pd.Timestamp.now(tz=SPAIN_TZ)

            st.session_state.executed_horizon = horizon
            st.session_state.prediction_error = False

        except Exception:
            st.session_state.prediction_error = True


def show_staleness(result, method, horizon):
    """Avisa si la predicción mostrada ya no corresponde a la configuración."""

    settings_changed = (
        result["method"] != METHOD_MAP[method]
        or st.session_state.executed_horizon != horizon
    )

    current_history = st.session_state.recent_history

    history_changed = (
        current_history is not None
        and not current_history.empty
        and current_history["datetime_utc"].max() > result["last_observation"]
    )

    current_hour = pd.Timestamp.now(tz="UTC").floor("h")

    expected_target = (
        current_hour + pd.Timedelta(hours=horizon) if horizon is not None else None
    )

    target_changed = result["target_hour"] != expected_target

    if settings_changed:
        st.info(
            "Has cambiado la configuración. "
            "Pulsa «Generar predicción» para actualizar "
            "los resultados mostrados.",
            icon=":material/tune:",
        )

    elif history_changed or target_changed:
        st.info(
            "La predicción mostrada está desactualizada. "
            "Pulsa «Generar predicción» para obtener "
            "una nueva estimación.",
            icon=":material/update:",
        )


def build_cards(result):

    if result is None:
        return [
            dict(
                label="Demanda observada",
                value="—",
                unit="MW",
                caption="Esperando datos de ENTSO-E",
                variant="info",
                icon_name="activity",
            ),
            dict(
                label="Demanda prevista",
                value="—",
                unit="MW",
                caption="Sin predicción generada",
                variant="neutral",
                icon_name="trend",
            ),
            dict(
                label="Motor de predicción",
                value="—",
                caption="Random Forest · Machine Learning",
                variant="violet",
                icon_name="cpu",
            ),
            dict(
                label="Hora objetivo",
                value="—",
                caption="Pendiente de cálculo",
                variant="neutral",
                icon_name="clock",
            ),
        ]

    history = result["history"].sort_values("datetime_utc")
    forecast = result["forecast"].sort_values("datetime_utc")

    actual_demand = history.iloc[-1]["demand_mw"]
    predicted_demand = forecast.iloc[-1]["predicted_demand_mw"]

    last_observation = pd.Timestamp(result["last_observation"]).tz_convert(SPAIN_TZ)

    target_date = pd.Timestamp(forecast.iloc[-1]["datetime_utc"]).tz_convert(SPAIN_TZ)

    if actual_demand > 0:
        variation = (predicted_demand - actual_demand) / actual_demand * 100

        arrow = "↗" if variation > 0 else "↘" if variation < 0 else "→"

        prediction_caption = (
            f"{arrow} {format_pct(variation, 2, signed=True)} vs. último registro"
        )

        variant = "ok"

    else:
        prediction_caption = "Variación no disponible"
        variant = "neutral"

    return [
        dict(
            label="Demanda observada",
            value=format_mw(actual_demand),
            unit="MW",
            caption=f"Último registro · {last_observation:%d/%m %H:%M}",
            variant="info",
            icon_name="activity",
        ),
        dict(
            label="Demanda prevista",
            value=format_mw(predicted_demand),
            unit="MW",
            caption=prediction_caption,
            variant=variant,
            icon_name="trend",
        ),
        dict(
            label="Motor de predicción",
            value=METHOD_LABELS.get(result["method"], result["method"]),
            caption="Random Forest · Machine Learning",
            variant="violet",
            icon_name="cpu",
        ),
        dict(
            label="Hora objetivo",
            value=f"{target_date:%H:%M}",
            caption=(
                f"{target_date:%d/%m} · {result['steps']} pasos desde el último dato"
            ),
            variant="neutral",
            icon_name="clock",
        ),
    ]


def render_chart(result, history_hours):

    history = result["history"].sort_values("datetime_utc").tail(history_hours).copy()
    forecast = result["forecast"].sort_values("datetime_utc").copy()

    for frame in (history, forecast):
        frame["datetime_spain"] = pd.to_datetime(
            frame["datetime_utc"], utc=True
        ).dt.tz_convert(SPAIN_TZ)

    last_x = history["datetime_spain"].iloc[-1]
    accent = COLORS["accent"]

    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=history["datetime_spain"],
            y=history["demand_mw"],
            mode="lines",
            name="Demanda observada",
            line=dict(
                color=COLORS["observed"], width=2.4, shape="spline", smoothing=0.4
            ),
            fill="tozeroy",
            fillcolor="rgba(138,180,255,0.06)",
            hovertemplate="%{y:,.0f} MW<extra>Observada</extra>",
        )
    )

    # Conexión entre el último dato y la primera predicción
    fig.add_trace(
        go.Scatter(
            x=[last_x, forecast["datetime_spain"].iloc[0]],
            y=[history["demand_mw"].iloc[-1], forecast["predicted_demand_mw"].iloc[0]],
            mode="lines",
            line=dict(color=accent, width=2.4, dash="dot"),
            showlegend=False,
            hoverinfo="skip",
        )
    )

    fig.add_trace(
        go.Scatter(
            x=forecast["datetime_spain"],
            y=forecast["predicted_demand_mw"],
            mode="lines+markers",
            name="Predicción IA",
            line=dict(color=accent, width=2.4, dash="dot"),
            marker=dict(size=7, color=accent, line=dict(width=2, color=COLORS["bg"])),
            hovertemplate="%{y:,.0f} MW<extra>Predicción</extra>",
        )
    )

    fig.add_vrect(
        x0=last_x,
        x1=forecast["datetime_spain"].iloc[-1],
        fillcolor="rgba(61,220,151,0.05)",
        line_width=0,
        layer="below",
    )

    fig.add_vline(
        x=last_x,
        line=dict(color=COLORS["subtle"], width=1, dash="dot"),
    )

    low = min(history["demand_mw"].min(), forecast["predicted_demand_mw"].min())
    high = max(history["demand_mw"].max(), forecast["predicted_demand_mw"].max())

    style_figure(fig, height=420, y_title="Demanda (MW)", x_title="Hora local · España")

    fig.update_yaxes(range=[low * 0.95, high * 1.05])
    fig.update_xaxes(tickformat="%H:%M" if history_hours == 24 else "%d/%m %H:%M")

    st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)


def render_table(result):

    forecast = result["forecast"].sort_values("datetime_utc").copy()

    table = pd.DataFrame(
        {
            "Fecha y hora (España)": pd.to_datetime(forecast["datetime_utc"], utc=True)
            .dt.tz_convert(SPAIN_TZ)
            .dt.strftime("%d/%m/%Y %H:%M"),
            "Demanda prevista (MW)": forecast["predicted_demand_mw"].to_numpy(),
        }
    )

    if "method" in forecast.columns:
        table["Método"] = (
            forecast["method"].map(METHOD_LABELS).fillna(forecast["method"]).to_numpy()
        )
    else:
        table["Método"] = METHOD_LABELS.get(result["method"], result["method"])

    table["Tipo"] = "Intermedia"
    table.iloc[-1, table.columns.get_loc("Tipo")] = "Objetivo"

    st.dataframe(
        table,
        width="stretch",
        hide_index=True,
        column_config={
            "Demanda prevista (MW)": st.column_config.NumberColumn(
                "Demanda prevista (MW)",
                format="%.2f",
            ),
        },
    )

    last_observation = pd.Timestamp(result["last_observation"]).tz_convert(SPAIN_TZ)
    target_date = pd.Timestamp(forecast.iloc[-1]["datetime_utc"]).tz_convert(SPAIN_TZ)

    st.caption(
        f"Última observación: {last_observation:%d/%m/%Y %H:%M} · "
        f"Objetivo: {target_date:%d/%m/%Y %H:%M} · "
        "Fuente: ENTSO-E · Modelo: Random Forest · Zona horaria: Europe/Madrid"
    )


def render_prediction():

    recent_history = st.session_state.recent_history

    method, horizon, history_hours, generate = render_controls(recent_history)

    if generate:
        run_prediction(method, horizon)

    result = st.session_state.prediction_result

    if st.session_state.prediction_error:
        st.error(
            "No se pudo completar la predicción. "
            "Comprueba la conexión con ENTSO-E o selecciona "
            "un horizonte menor. Si existen resultados anteriores, "
            "se conservarán en pantalla.",
            icon=":material/error:",
        )

    if result is not None:
        show_staleness(result, method, horizon)

    kpi_grid(build_cards(result))

    section(
        "Evolución de la demanda",
        f"Histórico de las últimas {history_hours} horas y proyección del modelo.",
    )

    if result is None:
        empty_state(
            "Tu próxima predicción empieza aquí",
            "Elige un método y un horizonte en el panel superior y pulsa "
            "«Generar predicción» para ejecutar el modelo con los datos "
            "reales de ENTSO-E.",
        )
        return

    render_chart(result, history_hours)

    section(
        "Predicciones por hora",
        "Detalle de las estimaciones generadas por el modelo.",
    )

    render_table(result)
