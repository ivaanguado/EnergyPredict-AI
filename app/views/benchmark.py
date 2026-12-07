"""Resultados del benchmark fuera de muestra (reports/benchmark_*.csv)."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from app.ui.components import empty_state, kpi_grid, section
from app.ui.theme import (
    METHOD_COLORS,
    METHOD_LABELS,
    PLOTLY_CONFIG,
    format_local,
    format_mw,
    format_pct,
    style_figure,
)
from energypredict.paths import PROJECT_ROOT

REPORTS_DIR = PROJECT_ROOT / "reports"

REPORT_FILES = {
    "overall": "benchmark_overall.csv",
    "by_horizon": "benchmark_by_horizon.csv",
    "significance": "benchmark_significance.csv",
    "coverage": "benchmark_coverage.csv",
    "sensitivity": "benchmark_sensitivity.csv",
}

MODELS = ["recursive", "direct", "hybrid"]
BASELINES = ["persistence_daily", "persistence_weekly"]


@st.cache_data(show_spinner=False)
def _read_reports(signature):
    """Lee los CSV; la firma (mtimes) invalida la caché si cambian."""

    return {
        name: pd.read_csv(REPORTS_DIR / filename)
        for name, filename in REPORT_FILES.items()
        if (REPORTS_DIR / filename).exists()
    }


def load_reports():

    signature = tuple(
        (REPORTS_DIR / filename).stat().st_mtime
        if (REPORTS_DIR / filename).exists()
        else None
        for filename in REPORT_FILES.values()
    )

    return _read_reports(signature), signature


def render_overall_chart(overall):

    data = overall.sort_values("mae_mw", ascending=True)

    fig = go.Figure(
        go.Bar(
            y=[METHOD_LABELS.get(m, m) for m in data["method"]],
            x=data["mae_mw"],
            orientation="h",
            marker=dict(
                color=[METHOD_COLORS.get(m, "#5d677a") for m in data["method"]],
                cornerradius=5,
            ),
            text=[f"{format_mw(v)} MW" for v in data["mae_mw"]],
            textposition="outside",
            hovertemplate="MAE %{x:,.1f} MW<extra>%{y}</extra>",
            width=0.6,
        )
    )

    style_figure(fig, height=300, legend=False, x_title="MAE (MW)")
    fig.update_layout(hovermode="closest")
    fig.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)")
    fig.update_xaxes(
        showgrid=True, gridcolor="#1c2433", range=[0, data["mae_mw"].max() * 1.32]
    )

    st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG, key="bench_overall")


def render_horizon_chart(by_horizon, metric, label):

    fig = go.Figure()

    for method in MODELS + BASELINES:
        subset = by_horizon[by_horizon["method"] == method].sort_values("horizon")

        if subset.empty:
            continue

        is_baseline = method in BASELINES

        fig.add_trace(
            go.Scatter(
                x=subset["horizon"],
                y=subset[metric],
                name=METHOD_LABELS.get(method, method),
                mode="lines+markers",
                line=dict(
                    color=METHOD_COLORS.get(method),
                    width=1.6 if is_baseline else 2.4,
                    dash="dot"
                    if is_baseline
                    else ("dash" if method == "hybrid" else "solid"),
                ),
                marker=dict(size=5 if is_baseline else 7),
                hovertemplate="%{y:,.1f}<extra>"
                + METHOD_LABELS.get(method, method)
                + "</extra>",
            )
        )

    style_figure(fig, height=300, y_title=label, x_title="Horizonte (h)")
    fig.update_xaxes(dtick=1, ticksuffix=" h")
    fig.update_yaxes(rangemode="tozero")

    st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG, key=f"bench_h_{metric}")


def render_benchmark():

    reports, signature = load_reports()

    if "overall" not in reports or "by_horizon" not in reports:
        empty_state(
            "Benchmark no disponible",
            "No se encuentran los resultados en reports/. Genéralos con "
            "python -m energypredict.evaluation.benchmark "
            "(descarga datos de ENTSO-E, no reentrena).",
            icon_name="target",
        )
        return

    overall = reports["overall"].set_index("method")
    by_horizon = reports["by_horizon"]

    models = overall.loc[overall.index.intersection(MODELS)]
    best = models["mae_mw"].idxmin()
    best_row = overall.loc[best]
    weekly = (
        overall.loc["persistence_weekly"]
        if "persistence_weekly" in overall.index
        else None
    )

    generated = max(m for m in signature if m is not None)

    cards = [
        dict(
            label=f"MAE · {METHOD_LABELS[best]}",
            value=format_mw(best_row["mae_mw"]),
            unit="MW",
            caption="Mejor modelo · error absoluto medio",
            variant="ok",
            icon_name="target",
        ),
        dict(
            label="Skill vs. persistencia semanal",
            value=format_pct(
                best_row["skill_vs_persistence_weekly"] * 100, 1, signed=True
            ),
            caption=(
                f"Persistencia semanal: {format_mw(weekly['mae_mw'])} MW"
                if weekly is not None
                else "Referencia no disponible"
            ),
            variant="violet",
            icon_name="trend",
        ),
        dict(
            label=f"MAPE · {METHOD_LABELS[best]}",
            value=format_pct(best_row["mape_pct"], 2),
            caption=f"RMSE {format_mw(best_row['rmse_mw'])} MW",
            variant="info",
            icon_name="gauge",
        ),
    ]

    coverage = reports.get("coverage")

    if coverage is not None and not coverage.empty:
        main = coverage.iloc[0]
        cards.append(
            dict(
                label="Cobertura de orígenes",
                value=format_pct(main["coverage"] * 100, 1),
                caption=(
                    f"{format_mw(main['valid'])} de "
                    f"{format_mw(main['candidates'])} orígenes válidos"
                ),
                variant="warn",
                icon_name="layers",
            )
        )

    kpi_grid(cards)

    st.caption(
        "Evaluación rolling-origin fuera de muestra, sin fuga de información "
        "ni reentrenamiento, frente a persistencias diaria y semanal. "
        "Resultados generados el "
        f"{format_local(pd.Timestamp(generated, unit='s'), '%d/%m/%Y')} · "
        f"{format_mw(best_row['n'])} predicciones por método."
    )

    col1, col2 = st.columns([1, 1.25], gap="medium")

    with col1:
        section("Error global por método", "MAE en todos los horizontes.")
        render_overall_chart(reports["overall"])

    with col2:
        section("Error por horizonte", "Los modelos frente a las referencias ingenuas.")
        metric = (
            st.segmented_control(
                "Métrica",
                ["MAE", "RMSE", "Skill"],
                default="MAE",
                key="bench_metric",
                label_visibility="collapsed",
            )
            or "MAE"
        )

        metric_map = {
            "MAE": ("mae_mw", "MAE (MW)"),
            "RMSE": ("rmse_mw", "RMSE (MW)"),
            "Skill": ("skill_vs_persistence_weekly", "Skill vs. persistencia semanal"),
        }

        render_horizon_chart(by_horizon, *metric_map[metric])

    section("Métricas globales")

    table = reports["overall"].copy()
    table["method"] = table["method"].map(METHOD_LABELS).fillna(table["method"])
    table["skill_vs_persistence_weekly"] *= 100
    table["skill_vs_persistence_daily"] *= 100

    st.dataframe(
        table.rename(
            columns={
                "method": "Método",
                "n": "Predicciones",
                "mae_mw": "MAE (MW)",
                "rmse_mw": "RMSE (MW)",
                "mape_pct": "MAPE (%)",
                "bias_mw": "Sesgo (MW)",
                "skill_vs_persistence_weekly": "Skill semanal (%)",
                "skill_vs_persistence_daily": "Skill diaria (%)",
            }
        ),
        width="stretch",
        hide_index=True,
        column_config={
            column: st.column_config.NumberColumn(column, format="%.2f")
            for column in [
                "MAE (MW)",
                "RMSE (MW)",
                "MAPE (%)",
                "Sesgo (MW)",
                "Skill semanal (%)",
                "Skill diaria (%)",
            ]
        },
    )

    significance = reports.get("significance")

    if significance is not None and not significance.empty:
        n_sig = int(significance["significant"].sum())

        with st.expander(
            f"Significación estadística (Diebold-Mariano) · "
            f"{n_sig} de {len(significance)} contrastes significativos",
            icon=":material/functions:",
        ):
            sig = significance.copy()
            sig["method"] = sig["method"].map(METHOD_LABELS).fillna(sig["method"])
            sig["reference"] = (
                sig["reference"].map(METHOD_LABELS).fillna(sig["reference"])
            )

            st.dataframe(
                sig[
                    [
                        "horizon",
                        "method",
                        "reference",
                        "dm_hourly",
                        "dm_daily",
                        "p_max",
                        "significant",
                    ]
                ].rename(
                    columns={
                        "horizon": "Horizonte (h)",
                        "method": "Método",
                        "reference": "Referencia",
                        "dm_hourly": "DM horario",
                        "dm_daily": "DM diario",
                        "p_max": "p (máx.)",
                        "significant": "Significativo",
                    }
                ),
                width="stretch",
                hide_index=True,
                column_config={
                    "DM horario": st.column_config.NumberColumn(format="%.2f"),
                    "DM diario": st.column_config.NumberColumn(format="%.2f"),
                    "p (máx.)": st.column_config.NumberColumn(format="%.2e"),
                },
            )

            st.caption(
                "DM negativo: el modelo tiene menor error que la referencia. "
                "Varianza HAC (Bartlett, 168 h) y comprobación con medias "
                "diarias; p corregido por Bonferroni."
            )

    extra = [reports.get("coverage"), reports.get("sensitivity")]

    if any(frame is not None for frame in extra):
        with st.expander(
            "Cobertura y sensibilidad al relleno de huecos", icon=":material/tune:"
        ):
            if reports.get("coverage") is not None:
                st.dataframe(reports["coverage"], width="stretch", hide_index=True)
            if reports.get("sensitivity") is not None:
                st.dataframe(reports["sensitivity"], width="stretch", hide_index=True)
            st.caption(
                "Los huecos de hasta 2 h se rellenan solo como entradas; "
                "la hora de origen nunca puede estar interpolada."
            )

    st.html(
        '<div class="ep-footnote">Informe completo con gráficos: '
        "reports/model_benchmark.html</div>"
    )
