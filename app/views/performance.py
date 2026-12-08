import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app.ui.components import empty_state, kpi_grid, section
from app.ui.theme import (
    METHOD_COLORS,
    PLOTLY_CONFIG,
    SPAIN_TZ,
    format_mw,
    format_pct,
    style_figure,
)
from energypredict.evaluation.evaluator import (
    run_evaluation,
)
from energypredict.evaluation.metrics import (
    calculate_metrics,
)
from energypredict.storage.prediction_repository import (
    get_predictions,
)
from predict import get_recent_history

METHOD_LABELS = {
    "recursive": "Recursivo",
    "direct": "Directo",
    "hybrid": "Híbrido",
}

PERIODS = {
    "Últimas 24 horas": 1,
    "Últimos 7 días": 7,
    "Últimos 30 días": 30,
}


def format_metric(value, unit=""):

    if value is None or pd.isna(value):
        return "—"

    return f"{value:.2f} {unit}".strip()


def update_evaluations():

    with st.spinner("Consultando ENTSO-E y evaluando predicciones..."):
        try:
            history = get_recent_history()

            evaluation = run_evaluation(history)

            st.session_state.recent_history = history

            st.success(
                f"Nuevas predicciones evaluadas: {evaluation['predictions_evaluated']}",
                icon=":material/check_circle:",
            )

        except Exception:
            st.error(
                "No se pudieron actualizar las evaluaciones.",
                icon=":material/error:",
            )


def render_filter_bar():

    with st.container(border=True):
        col1, col2, col3, col4 = st.columns(
            [1, 1, 1.2, 1], gap="medium", vertical_alignment="bottom"
        )

        with col1:
            selected_method = st.selectbox(
                "Método",
                ["Todos", "Recursivo", "Directo", "Híbrido"],
                key="performance_method",
            )

        with col2:
            selected_horizon = st.selectbox(
                "Horizonte",
                ["Todos"] + list(range(1, 7)),
                key="performance_horizon",
            )

        with col3:
            selected_period = st.selectbox(
                "Periodo",
                ["Todo el histórico", *PERIODS],
                key="performance_period",
            )

        with col4:
            refresh = st.button(
                "Actualizar evaluaciones",
                type="primary",
                key="update_evaluations",
                width="stretch",
                icon=":material/sync:",
            )

    return selected_method, selected_horizon, selected_period, refresh


def filter_predictions(predictions, selected_method, selected_horizon, selected_period):

    filtered = predictions.copy()

    if selected_method != "Todos":
        filtered = filtered[filtered["method"].map(METHOD_LABELS) == selected_method]

    if selected_horizon != "Todos":
        filtered = filtered[filtered["horizon_hours"] == selected_horizon]

    if selected_period in PERIODS:
        cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(
            days=PERIODS[selected_period]
        )
        filtered = filtered[filtered["generated_at_utc"] >= cutoff]

    return filtered


def load_predictions():

    predictions = get_predictions()

    for column in ["generated_at_utc", "target_datetime_utc"]:
        predictions[column] = pd.to_datetime(
            predictions[column], utc=True, format="mixed"
        )

    return predictions


def render_method_chart(filtered):

    method_results = []

    for method, label in METHOD_LABELS.items():
        result = calculate_metrics(filtered[filtered["method"] == method])

        if result["count"] > 0:
            method_results.append({"method": method, "label": label, **result})

    comparison = pd.DataFrame(method_results)

    if comparison.empty:
        return

    col_chart, col_table = st.columns([1.3, 1], gap="medium")

    with col_chart:
        selected_metric = (
            st.segmented_control(
                "Métrica de comparación",
                ["MAE", "RMSE", "MAPE"],
                default="MAE",
                key="performance_metric",
            )
            or "MAE"
        )

        metric_key = selected_metric.lower()
        unit = "%" if selected_metric == "MAPE" else "MW"

        fig = go.Figure(
            go.Bar(
                x=comparison["label"],
                y=comparison[metric_key],
                marker=dict(
                    color=[METHOD_COLORS[m] for m in comparison["method"]],
                    cornerradius=6,
                ),
                text=comparison[metric_key],
                texttemplate="%{text:,.2f}",
                textposition="outside",
                hovertemplate="%{y:,.2f} " + unit + "<extra>%{x}</extra>",
                width=0.5,
            )
        )

        style_figure(
            fig, height=320, legend=False, y_title=f"{selected_metric} ({unit})"
        )
        fig.update_yaxes(rangemode="tozero")
        fig.update_layout(hovermode="closest")

        st.plotly_chart(
            fig,
            width="stretch",
            config=PLOTLY_CONFIG,
            key="performance_chart",
        )

    with col_table:
        st.dataframe(
            comparison[["label", "count", "mae", "rmse", "mape"]].rename(
                columns={
                    "label": "Método",
                    "count": "Evaluadas",
                    "mae": "MAE (MW)",
                    "rmse": "RMSE (MW)",
                    "mape": "MAPE (%)",
                }
            ),
            width="stretch",
            hide_index=True,
            column_config={
                column: st.column_config.NumberColumn(column, format="%.2f")
                for column in ["MAE (MW)", "RMSE (MW)", "MAPE (%)"]
            },
        )

        st.caption(
            "Un error menor indica mayor precisión. "
            "Los métodos pueden tener diferentes "
            "cantidades de predicciones evaluadas."
        )


def render_history_table(filtered):

    table = filtered.copy()

    # SQLite devuelve None en las pendientes: columna numérica para mostrar vacío.
    table["actual_demand_mw"] = pd.to_numeric(
        table["actual_demand_mw"], errors="coerce"
    )

    table["Estado"] = table["actual_demand_mw"].apply(
        lambda value: "Pendiente" if pd.isna(value) else "Evaluada"
    )

    table["Error absoluto (MW)"] = (
        table["actual_demand_mw"] - table["predicted_demand_mw"]
    ).abs()

    table["Error porcentual (%)"] = (
        table["Error absoluto (MW)"]
        / table["actual_demand_mw"].where(table["actual_demand_mw"] != 0)
    ) * 100

    table["method"] = table["method"].map(METHOD_LABELS)

    for column in ["generated_at_utc", "target_datetime_utc"]:
        table[column] = (
            table[column].dt.tz_convert(SPAIN_TZ).dt.strftime("%d/%m/%Y %H:%M")
        )

    table = table.rename(
        columns={
            "generated_at_utc": "Generada",
            "target_datetime_utc": "Hora objetivo",
            "method": "Método",
            "horizon_hours": "Horizonte (h)",
            "predicted_demand_mw": "Predicción (MW)",
            "actual_demand_mw": "Demanda real (MW)",
        }
    )

    table = table[
        [
            "Generada",
            "Hora objetivo",
            "Método",
            "Horizonte (h)",
            "Predicción (MW)",
            "Demanda real (MW)",
            "Error absoluto (MW)",
            "Error porcentual (%)",
            "Estado",
        ]
    ]

    st.dataframe(
        table,
        width="stretch",
        hide_index=True,
        column_config={
            column: st.column_config.NumberColumn(column, format="%.2f")
            for column in [
                "Predicción (MW)",
                "Demanda real (MW)",
                "Error absoluto (MW)",
                "Error porcentual (%)",
            ]
        },
    )

    st.caption("Fuente: SQLite · ENTSO-E · Zona horaria: Europe/Madrid")


def render_performance():

    predictions = get_predictions()

    if predictions.empty:
        if st.button(
            "Actualizar evaluaciones",
            type="primary",
            key="update_evaluations_empty",
            icon=":material/sync:",
        ):
            update_evaluations()

        empty_state(
            "Todavía no hay predicciones registradas",
            "Las predicciones del servicio autónomo y las generadas "
            "manualmente aparecerán aquí y se evaluarán frente a la "
            "demanda real publicada por ENTSO-E.",
            icon_name="database",
        )
        return

    *selection, refresh = render_filter_bar()

    if refresh:
        update_evaluations()

    predictions = load_predictions()

    filtered = filter_predictions(predictions, *selection)

    total = len(filtered)
    evaluated = filtered[filtered["actual_demand_mw"].notna()]
    evaluated_count = len(evaluated)
    pending_count = total - evaluated_count
    share = evaluated_count / total * 100 if total else 0

    metrics = calculate_metrics(filtered)

    kpi_grid(
        [
            dict(
                label="Predicciones registradas",
                value=format_mw(total),
                caption=f"{format_mw(pending_count)} pendientes de evaluar",
                variant="info",
                icon_name="database",
            ),
            dict(
                label="Evaluadas",
                value=format_mw(evaluated_count),
                caption=f"{format_pct(share)} del total filtrado",
                variant="ok" if evaluated_count else "neutral",
                icon_name="check",
            ),
            dict(
                label="MAE",
                value=format_metric(metrics["mae"]),
                unit="MW"
                if metrics["mae"] is not None and not pd.isna(metrics["mae"])
                else "",
                caption="Error absoluto medio",
                variant="violet",
                icon_name="target",
            ),
            dict(
                label="RMSE",
                value=format_metric(metrics["rmse"]),
                unit="MW"
                if metrics["rmse"] is not None and not pd.isna(metrics["rmse"])
                else "",
                caption="Penaliza errores grandes",
                variant="violet",
                icon_name="gauge",
            ),
            dict(
                label="MAPE",
                value=format_metric(metrics["mape"]),
                unit="%"
                if metrics["mape"] is not None and not pd.isna(metrics["mape"])
                else "",
                caption="Error porcentual medio",
                variant="violet",
                icon_name="activity",
            ),
        ],
        min_width=180,
    )

    if total > 0:
        st.progress(
            evaluated_count / total,
            text=f"{share:.1f} % de las predicciones evaluadas".replace(".", ","),
        )

    section(
        "Precisión por método",
        "Errores frente a la demanda real publicada por ENTSO-E.",
    )

    if evaluated.empty:
        st.info(
            "Todavía no hay predicciones evaluadas "
            "para los filtros seleccionados. Se evalúan cuando ENTSO-E "
            "publica la demanda real de la hora objetivo.",
            icon=":material/hourglass_empty:",
        )
    else:
        render_method_chart(filtered)

    section("Histórico de predicciones")

    render_history_table(filtered)
