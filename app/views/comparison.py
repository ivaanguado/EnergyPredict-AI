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
from energypredict.storage.prediction_repository import (
    save_prediction,
)
from predict import (
    get_horizon_limits,
    predict_next_hour,
)

COMPARISON_METHODS = {
    "recursive": "Recursivo",
    "direct": "Directo",
    "hybrid": "Híbrido",
}

METHOD_LINE_STYLES = {
    "recursive": "solid",
    "direct": "solid",
    "hybrid": "dash",
}


def get_comparison_max_horizon(history):
    """Calcula el horizonte común de los tres métodos."""

    return min(
        get_horizon_limits(history, method)["max_horizon"]
        for method in COMPARISON_METHODS
    )


def generate_comparison(history, horizon):
    """Ejecuta los tres métodos con los mismos datos."""

    max_horizon = get_comparison_max_horizon(history)

    if not 1 <= horizon <= max_horizon:
        raise ValueError(f"El horizonte común máximo es de {max_horizon} horas.")

    results = {}

    for method in COMPARISON_METHODS:
        results[method] = predict_next_hour(
            method=method,
            horizon=horizon,
            return_data=True,
            history=history,
        )

    # Comprobar que todos los métodos predicen
    # exactamente las mismas horas.
    reference = results["recursive"]["forecast"]["datetime_utc"].reset_index(drop=True)

    for method, result in results.items():
        dates = result["forecast"]["datetime_utc"].reset_index(drop=True)

        if not dates.equals(reference):
            raise ValueError(
                "Los métodos no comparten las mismas "
                "horas de predicción. Inténtalo de nuevo."
            )

    return results


def build_comparison_table(results):
    """Construye una tabla conjunta de predicciones."""

    table = None

    for method, label in COMPARISON_METHODS.items():
        forecast = results[method]["forecast"][
            ["datetime_utc", "predicted_demand_mw"]
        ].copy()

        forecast = forecast.rename(
            columns={
                "predicted_demand_mw": label,
            }
        )

        if table is None:
            table = forecast
        else:
            table = table.merge(
                forecast,
                on="datetime_utc",
                how="inner",
                validate="one_to_one",
            )

    columns = list(COMPARISON_METHODS.values())

    table["Diferencia máxima (MW)"] = table[columns].max(axis=1) - table[columns].min(
        axis=1
    )

    return table


def render_comparison(history):
    """Renderiza la interfaz de comparación de modelos."""

    if history is None or history.empty:
        empty_state(
            "Sin datos de ENTSO-E",
            "No hay datos disponibles de ENTSO-E. Actualiza los datos "
            "desde el panel lateral.",
            icon_name="alert",
        )
        return

    max_horizon = get_comparison_max_horizon(history)

    if max_horizon == 0:
        st.warning(
            "El retraso de ENTSO-E impide realizar "
            "una comparación entre los tres métodos.",
            icon=":material/schedule:",
        )
        return

    for key in (
        "comparison_results",
        "comparison_horizon",
        "comparison_history_snapshot",
        "comparison_generated_at",
    ):
        if key not in st.session_state:
            st.session_state[key] = None

    # CONFIGURACIÓN

    delay_hours = get_horizon_limits(history, "direct")["delay_hours"]

    with st.container(border=True):
        col1, col2 = st.columns([3, 1], gap="medium", vertical_alignment="bottom")

        with col1:
            if max_horizon > 1:
                horizon = st.slider(
                    "Horizonte de comparación",
                    min_value=1,
                    max_value=max_horizon,
                    value=min(3, max_horizon),
                    format="%d h",
                    key="comparison_horizon_slider",
                )
            else:
                horizon = 1
                st.info("Horizonte disponible: 1 hora.")

        with col2:
            compare = st.button(
                "Comparar modelos",
                type="primary",
                width="stretch",
                key="compare_models_button",
                icon=":material/compare_arrows:",
            )

        st.caption(
            f"Retraso de ENTSO-E: {delay_hours} h · "
            f"Horizonte común máximo: {max_horizon} h · "
            "Los tres métodos usan exactamente los mismos datos de entrada."
        )

    # EJECUCIÓN

    if compare:
        with st.spinner("Ejecutando los tres métodos de predicción..."):
            try:
                reference_hour = pd.Timestamp.now(tz="UTC").floor("h")

                st.session_state.comparison_results = generate_comparison(
                    history, horizon
                )

                st.session_state.comparison_horizon = horizon
                generated_at = pd.Timestamp.now(tz="UTC")

                try:
                    for result in st.session_state.comparison_results.values():
                        save_prediction(
                            result=result,
                            horizon=horizon,
                            generated_at=generated_at,
                        )
                except Exception:
                    st.warning(
                        "No se han podido guardar todas las "
                        "predicciones de la comparativa."
                    )
                st.session_state.comparison_history_snapshot = history.copy(deep=True)
                st.session_state.comparison_generated_at = reference_hour

            except Exception:
                st.session_state.comparison_results = None

                st.error(
                    "No se pudo completar la comparación. "
                    "Actualiza los datos e inténtalo de nuevo.",
                    icon=":material/error:",
                )

    results = st.session_state.comparison_results

    if results is None:
        empty_state(
            "Compara los tres métodos",
            "Selecciona un horizonte y pulsa «Comparar modelos» para "
            "ejecutar los métodos recursivo, directo e híbrido sobre "
            "el mismo histórico.",
            icon_name="layers",
        )
        return

    # COMPROBAR VIGENCIA DE LOS RESULTADOS

    snapshot = st.session_state.comparison_history_snapshot

    settings_changed = st.session_state.comparison_horizon != horizon

    data_changed = snapshot is None or not history.equals(snapshot)

    time_changed = st.session_state.comparison_generated_at != pd.Timestamp.now(
        tz="UTC"
    ).floor("h")

    if settings_changed or data_changed or time_changed:
        st.warning(
            "Los resultados mostrados corresponden a una "
            "comparación anterior. Pulsa «Comparar modelos» "
            "para actualizarlos.",
            icon=":material/update:",
        )

    # RESULTADOS

    table = build_comparison_table(results)

    final_row = table.iloc[-1]

    target_date = pd.Timestamp(final_row["datetime_utc"]).tz_convert(SPAIN_TZ)

    model_columns = list(COMPARISON_METHODS.values())

    max_difference = final_row[model_columns].max() - final_row[model_columns].min()

    average_prediction = final_row[model_columns].mean()

    percentage_difference = (
        max_difference / average_prediction * 100 if average_prediction != 0 else 0
    )

    section(
        f"Predicción a las {target_date:%H:%M}",
        f"Horizonte ejecutado: {st.session_state.comparison_horizon} h · "
        f"Hora objetivo: {target_date:%d/%m/%Y %H:%M}",
    )

    variants = {"recursive": "info", "direct": "ok", "hybrid": "violet"}

    kpi_grid(
        [
            dict(
                label=label,
                value=format_mw(final_row[label]),
                unit="MW",
                caption=f"Demanda prevista a las {target_date:%H:%M}",
                variant=variants[method],
                icon_name="cpu",
            )
            for method, label in COMPARISON_METHODS.items()
        ]
        + [
            dict(
                label="Diferencia máxima",
                value=format_mw(max_difference, 2),
                unit="MW",
                caption=f"{format_pct(percentage_difference, 2)} sobre la media "
                f"({format_mw(average_prediction, 2)} MW)",
                variant="warn",
                icon_name="gauge",
            )
        ],
        min_width=190,
    )

    # GRÁFICA COMPARATIVA

    section("Evolución comparada de las predicciones")

    table["datetime_spain"] = pd.to_datetime(
        table["datetime_utc"], utc=True
    ).dt.tz_convert(SPAIN_TZ)

    fig = go.Figure()

    for method, label in COMPARISON_METHODS.items():
        fig.add_trace(
            go.Scatter(
                x=table["datetime_spain"],
                y=table[label],
                name=label,
                mode="lines+markers",
                line=dict(
                    color=METHOD_COLORS[method],
                    width=2.4,
                    dash=METHOD_LINE_STYLES[method],
                ),
                marker=dict(size=7),
                hovertemplate="%{y:,.2f} MW<extra>" + label + "</extra>",
            )
        )

    style_figure(fig, height=400, y_title="Demanda (MW)", x_title="Hora local · España")
    fig.update_xaxes(tickformat="%H:%M")

    st.plotly_chart(
        fig,
        width="stretch",
        config=PLOTLY_CONFIG,
        key="comparison_chart",
    )

    if table["Directo"].equals(table["Híbrido"]):
        st.caption(
            "El híbrido coincide con el directo: con el retraso actual "
            "solo intervienen pasos que el híbrido resuelve con modelos directos."
        )

    # TABLA COMPARATIVA

    section("Comparativa por hora")

    display_table = table[
        ["datetime_spain", *model_columns, "Diferencia máxima (MW)"]
    ].copy()

    display_table["datetime_spain"] = display_table["datetime_spain"].dt.strftime(
        "%d/%m/%Y %H:%M"
    )

    display_table = display_table.rename(
        columns={"datetime_spain": "Fecha y hora (España)"}
    )

    st.dataframe(
        display_table,
        width="stretch",
        hide_index=True,
        column_config={
            column: st.column_config.NumberColumn(column, format="%.2f MW")
            for column in [*model_columns, "Diferencia máxima (MW)"]
        },
    )

    st.caption(
        "Fuente: ENTSO-E · Random Forest · "
        "Comparación sobre los mismos datos históricos."
    )
