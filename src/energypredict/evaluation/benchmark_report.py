"""Self-contained HTML report for the out-of-sample benchmark."""

import html
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

from energypredict.evaluation.benchmark import (
    DM_DAILY_LAG,
    DM_HOURLY_LAG,
    LOCAL_TZ,
    METHODS,
    MODEL_METHODS,
    add_skill,
    coverage_summary,
    significance_table,
    summarize,
)
from energypredict.prediction.hybrid_forecast import HORIZON_METHODS

LABELS = {
    "recursive": "Recursive RF",
    "direct": "Direct RF",
    "hybrid": "Hybrid RF",
    "persistence_daily": "Daily persistence",
    "persistence_weekly": "Weekly persistence",
}
# Categorical slots 1-3 (validated: CVD-safe, contrast relieved by legends
# and tables). Baselines are neutral grey with a dash pattern as secondary
# encoding, so they recede behind the models.
STYLE = {
    "recursive": dict(color="#257de0", dash="solid", symbol="circle"),
    "direct": dict(color="#f47230", dash="solid", symbol="square"),
    "hybrid": dict(color="#00b894", dash="solid", symbol="diamond"),
    "persistence_daily": dict(color="#8a8a8a", dash="dot", symbol="x"),
    "persistence_weekly": dict(color="#5c5c5c", dash="dash", symbol="cross"),
}
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"


def _layout(fig, title, y_title, x_title=None, height=380):
    fig.update_layout(
        title=dict(text=title, x=0, font=dict(size=16, color=TEXT)),
        template="plotly_white",
        height=height,
        margin=dict(l=60, r=20, t=60, b=50),
        font=dict(family="Inter, Segoe UI, sans-serif", color=TEXT_2, size=12),
        legend=dict(orientation="h", y=-0.2, x=0),
        hovermode="x unified",
        hoverlabel=dict(bgcolor="white"),
    )
    fig.update_xaxes(title=x_title, gridcolor=GRID, linecolor=GRID)
    fig.update_yaxes(title=y_title, gridcolor=GRID, zerolinecolor="#bdbdbd")
    return fig


def _line_chart(table, x, y, title, y_title, x_title, methods=METHODS,
                y_format=",.0f", suffix=" MW"):
    fig = go.Figure()
    for method in methods:
        data = table[table["method"] == method].sort_values(x)
        style = STYLE[method]
        fig.add_trace(go.Scatter(
            x=data[x], y=data[y], name=LABELS[method], mode="lines+markers",
            line=dict(color=style["color"], dash=style["dash"], width=2),
            marker=dict(symbol=style["symbol"], size=8,
                        line=dict(color="white", width=2)),
            hovertemplate=f"%{{y:{y_format}}}{suffix}",
        ))
    return _layout(fig, title, y_title, x_title)


def _figure_html(fig):
    return fig.to_html(
        full_html=False,
        include_plotlyjs=False,
        config={"displaylogo": False, "responsive": True},
    )


def _table_html(frame, formats, labels=None):
    labels = labels or {}
    head = "".join(
        f"<th>{html.escape(labels.get(c, c))}</th>" for c in frame.columns
    )
    rows = []
    for _, row in frame.iterrows():
        cells = []
        for column in frame.columns:
            value = row[column]
            fmt = formats.get(column)
            text = fmt(value) if fmt else str(value)
            cells.append(f"<td>{html.escape(text)}</td>")
        rows.append(f"<tr>{''.join(cells)}</tr>")
    return (
        f"<table><thead><tr>{head}</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _p(value):
    return "<1e-6" if value < 1e-6 else f"{value:.2g}"


def _skill(sensitivity, variant):
    return sensitivity.loc[
        sensitivity["variant"] == variant, "hybrid_skill"
    ].iloc[0]


def _same_ranking(sensitivity):
    orders = {
        tuple(sorted(METHODS, key=lambda m: row[m]))
        for _, row in sensitivity.iterrows()
        if row["variant"] != "Origins added by filling"
    }
    return len(orders) == 1


def _pct(value):
    return f"{value * 100:+.1f}%"


def _mw(value):
    return f"{value:,.0f}"


def build_conclusions(overall, by_horizon, dm, mean_demand):
    """Data-driven conclusions (no hand-written numbers)."""
    notes = []
    ranked = overall.sort_values("mae_mw")
    best = ranked.iloc[0]
    notes.append(
        f"<b>{LABELS[best['method']]}</b> has the lowest overall MAE "
        f"({_mw(best['mae_mw'])} MW, MAPE {best['mape_pct']:.2f}%)."
    )

    for method in MODEL_METHODS:
        row = overall[overall["method"] == method].iloc[0]
        horizons = by_horizon[by_horizon["method"] == method]
        beats_weekly = int(
            (horizons["skill_vs_persistence_weekly"] > 0).sum()
        )
        beats_daily = int((horizons["skill_vs_persistence_daily"] > 0).sum())
        notes.append(
            f"{LABELS[method]}: skill {_pct(row['skill_vs_persistence_weekly'])} "
            f"vs weekly and {_pct(row['skill_vs_persistence_daily'])} vs daily "
            f"persistence; beats weekly persistence at {beats_weekly}/6 and "
            f"daily persistence at {beats_daily}/6 horizons."
        )

    significant = int(dm["significant"].sum())
    notes.append(
        f"Diebold-Mariano vs weekly persistence: {significant}/{len(dm)} "
        f"model-horizon pairs are significantly better in both the hourly "
        f"(HAC {DM_HOURLY_LAG} h) and daily-mean (HAC {DM_DAILY_LAG} d) "
        f"versions, after Bonferroni correction "
        f"(p &lt; {dm.attrs['bonferroni_threshold']:.4f}); largest p-value "
        f"{dm['p_max'].max():.1e}."
    )

    pivot = by_horizon.pivot(index="horizon", columns="method", values="mae_mw")
    winners = np.where(pivot["recursive"] < pivot["direct"], "recursive",
                       "direct")
    mismatched = [
        int(h) for h, w in zip(pivot.index, winners) if HORIZON_METHODS[h] != w
    ]
    winner_text = ", ".join(
        f"+{int(h)}h {w}" for h, w in zip(pivot.index, winners)
    )
    if mismatched:
        gaps = ", ".join(
            f"+{h}h ({abs(pivot.loc[h, 'recursive'] - pivot.loc[h, 'direct']):,.0f} MW)"
            for h in mismatched
        )
        notes.append(
            f"Per-horizon winner between recursive and direct: {winner_text}. "
            f"The hybrid mapping disagrees at {gaps} MAE difference; "
            f"re-selecting it requires a new hold-out period to stay "
            f"leakage-free."
        )
    else:
        notes.append(
            f"Per-horizon winner between recursive and direct: {winner_text}. "
            f"The hybrid mapping is consistent with this period."
        )

    growth = pivot.loc[6, best["method"]] / pivot.loc[1, best["method"]]
    notes.append(
        f"{LABELS[best['method']]} error grows {growth:.1f}x from +1h to +6h."
    )

    bias = overall.set_index("method").loc[MODEL_METHODS, "bias_mw"]
    bias_pct = bias / mean_demand * 100
    bias_text = ", ".join(
        f"{LABELS[m]} {b:+,.0f} MW ({p:+.2f}%)"
        for m, b, p in zip(MODEL_METHODS, bias, bias_pct)
    )
    if (bias_pct.abs() > 0.5).all() and len(set(np.sign(bias))) == 1:
        notes.append(
            f"Systematic bias in every model ({bias_text}): possible drift "
            f"between the 2024 training data and the test period."
        )
    else:
        notes.append(
            f"Mean bias stays small relative to mean demand ({bias_text})."
        )
    return notes


def _sensitivity_table(results, strict_results):
    """MAE by method: with filling, without filling, and added origins only."""
    added = ~results["origin_datetime_utc"].isin(
        strict_results["origin_datetime_utc"].unique()
    )
    variants = {
        "With gap filling": results,
        "Without gap filling": strict_results,
        "Origins added by filling": results[added],
    }
    rows = []
    for name, frame in variants.items():
        if frame.empty:
            continue
        table = add_skill(summarize(frame))
        row = {"variant": name,
               "origins": frame["origin_datetime_utc"].nunique()}
        for _, r in table.iterrows():
            row[r["method"]] = r["mae_mw"]
        row["hybrid_skill"] = table.loc[
            table["method"] == "hybrid", "skill_vs_persistence_weekly"
        ].iloc[0]
        rows.append(row)
    return pd.DataFrame(rows)


def write_report(results, history, test_start, test_end, training_end,
                 output_dir, strict_results=None, max_fill_hours=None):
    output_dir = Path(output_dir)
    results = results.copy()
    local_target = results["target_datetime_utc"].dt.tz_convert(LOCAL_TZ)
    # Months in UTC keep the period to exactly twelve buckets.
    results["month"] = (
        results["target_datetime_utc"].dt.tz_localize(None)
        .dt.to_period("M").astype(str)
    )
    results["hour_local"] = local_target.dt.hour

    overall = add_skill(summarize(results))
    overall = add_skill(overall, reference="persistence_daily")
    by_horizon = add_skill(summarize(results, ["method", "horizon"]),
                           keys=["horizon"])
    by_horizon = add_skill(by_horizon, reference="persistence_daily",
                           keys=["horizon"])
    by_month = summarize(results, ["method", "month"])
    by_hour = summarize(results, ["method", "hour_local"])
    dm = significance_table(results)

    overall.to_csv(output_dir / "benchmark_overall.csv", index=False)
    by_horizon.to_csv(output_dir / "benchmark_by_horizon.csv", index=False)
    dm.to_csv(output_dir / "benchmark_significance.csv", index=False)

    strict_results = results if strict_results is None else strict_results
    coverage = {
        "With gap filling": coverage_summary(
            history, test_start, test_end, max_fill_hours=max_fill_hours
        ),
        "Without gap filling": coverage_summary(
            history, test_start, test_end, max_fill_hours=0
        ),
    }
    sensitivity = _sensitivity_table(results, strict_results)
    sensitivity.to_csv(output_dir / "benchmark_sensitivity.csv", index=False)
    coverage_rows = []
    for name, cov in coverage.items():
        coverage_rows.append({
            "variant": name,
            "candidates": cov["candidates"],
            "valid": cov["valid"],
            "coverage": cov["coverage"],
            **cov["reasons"],
        })
    coverage_view = pd.DataFrame(coverage_rows)
    coverage_view.to_csv(output_dir / "benchmark_coverage.csv", index=False)
    monthly_cov = pd.concat(
        [c["monthly"].assign(variant=n) for n, c in coverage.items()]
    )

    # Data quality of the test period
    period = history[
        (history["datetime_utc"] >= test_start)
        & (history["datetime_utc"] < test_end)
    ]
    expected_hours = int((test_end - test_start) / pd.Timedelta(hours=1))
    origins = results["origin_datetime_utc"].nunique()
    n_interp = int(period["contains_interpolation"].sum())

    # Charts
    fig_horizon = _line_chart(
        by_horizon, "horizon", "mae_mw", "MAE by forecast horizon",
        "MAE (MW)", "Horizon (hours after last observation)",
    )
    fig_horizon.update_xaxes(dtick=1)

    fig_skill = go.Figure()
    for method in MODEL_METHODS:
        data = by_horizon[by_horizon["method"] == method]
        fig_skill.add_trace(go.Bar(
            x=data["horizon"], y=data["skill_vs_persistence_weekly"] * 100,
            name=LABELS[method], marker_color=STYLE[method]["color"],
            marker_line=dict(color="white", width=2),
            hovertemplate="%{y:+.1f}%",
        ))
    _layout(fig_skill, "Skill vs weekly persistence (1 - MAE / MAE baseline)",
            "Skill (%)", "Horizon (hours)")
    fig_skill.update_layout(barmode="group", bargap=0.25)
    fig_skill.update_xaxes(dtick=1)

    fig_month = _line_chart(
        by_month, "month", "mae_mw", "MAE by month (all horizons)",
        "MAE (MW)", "Month (UTC)",
    )
    fig_hour = _line_chart(
        by_hour, "hour_local", "mae_mw", "MAE by hour of day (all horizons)",
        "MAE (MW)", "Target hour (Europe/Madrid)",
    )
    fig_hour.update_xaxes(dtick=2)

    last_week_start = results["target_datetime_utc"].max() - pd.Timedelta(days=7)
    week = results[
        (results["horizon"] == 6)
        & (results["target_datetime_utc"] > last_week_start)
    ]
    fig_week = go.Figure()
    actual = week[week["method"] == METHODS[0]]
    fig_week.add_trace(go.Scatter(
        x=actual["target_datetime_utc"].dt.tz_convert(LOCAL_TZ),
        y=actual["actual_mw"], name="Actual demand",
        line=dict(color=TEXT, width=2), hovertemplate="%{y:,.0f} MW",
    ))
    for method in [*MODEL_METHODS, "persistence_weekly"]:
        data = week[week["method"] == method]
        style = STYLE[method]
        fig_week.add_trace(go.Scatter(
            x=data["target_datetime_utc"].dt.tz_convert(LOCAL_TZ),
            y=data["predicted_mw"], name=LABELS[method],
            line=dict(color=style["color"], dash=style["dash"], width=2),
            hovertemplate="%{y:,.0f} MW",
        ))
    _layout(fig_week, "Last week of the period: actual vs +6 h forecasts",
            "Demand (MW)", None, height=420)

    mean_demand = results.loc[
        results["method"] == METHODS[0], "actual_mw"
    ].mean()
    conclusions = build_conclusions(overall, by_horizon, dm, mean_demand)
    filled = coverage["With gap filling"]
    strict_cov = coverage["Without gap filling"]
    strict_hybrid = sensitivity.loc[
        sensitivity["variant"] == "Without gap filling", "hybrid"
    ].iloc[0]
    full_hybrid = sensitivity.loc[
        sensitivity["variant"] == "With gap filling", "hybrid"
    ].iloc[0]
    conclusions.append(
        f"Coverage: {filled['coverage']:.0%} of candidate origins with gap "
        f"filling vs {strict_cov['coverage']:.0%} without. Hybrid MAE "
        f"{_mw(full_hybrid)} MW vs {_mw(strict_hybrid)} MW, skill vs weekly "
        f"persistence {_pct(_skill(sensitivity, 'With gap filling'))} vs "
        f"{_pct(_skill(sensitivity, 'Without gap filling'))}; the ranking of "
        f"methods is "
        + ("unchanged" if _same_ranking(sensitivity) else "different")
        + ". Absolute MAE depends on which months each variant covers; "
        "relative skill is the robust comparison."
    )

    fig_cov = go.Figure()
    for name, style in (
        ("With gap filling", dict(color="#3d3d3d", dash="solid", symbol="circle")),
        ("Without gap filling", dict(color="#8a8a8a", dash="dash", symbol="x")),
    ):
        data = monthly_cov[monthly_cov["variant"] == name]
        fig_cov.add_trace(go.Scatter(
            x=data["month"], y=data["coverage"] * 100, name=name,
            mode="lines+markers",
            line=dict(color=style["color"], dash=style["dash"], width=2),
            marker=dict(symbol=style["symbol"], size=8,
                        line=dict(color="white", width=2)),
            hovertemplate="%{y:.0f}%",
        ))
    _layout(fig_cov, "Valid forecast origins by month", "Coverage (%)",
            "Month of first target (UTC)")
    fig_cov.update_yaxes(range=[0, 105])
    best = overall.sort_values("mae_mw").iloc[0]
    best_model = overall[overall["method"].isin(MODEL_METHODS)].sort_values(
        "mae_mw").iloc[0]

    overall_view = overall.assign(method=overall["method"].map(LABELS))[
        ["method", "n", "mae_mw", "rmse_mw", "mape_pct", "bias_mw",
         "skill_vs_persistence_weekly", "skill_vs_persistence_daily"]
    ].sort_values("mae_mw")
    horizon_view = by_horizon.assign(method=by_horizon["method"].map(LABELS))[
        ["horizon", "method", "mae_mw", "rmse_mw", "mape_pct", "bias_mw",
         "skill_vs_persistence_weekly"]
    ].sort_values(["horizon", "mae_mw"])
    dm_view = dm.assign(
        method=dm["method"].map(LABELS),
        significant=dm["significant"].map({True: "yes", False: "no"}),
    )[["horizon", "method", "dm_hourly", "p_hourly", "dm_daily", "p_daily",
       "significant"]]
    sensitivity_view = sensitivity.rename(columns=LABELS)
    coverage_table = coverage_view.rename(columns={
        "window_gap": "Gap in 168 h window",
        "origin_interpolated": "Origin hour interpolated",
        "target_invalid": "Invalid target",
    })
    labels = {
        "method": "Method", "n": "Forecasts", "mae_mw": "MAE (MW)",
        "rmse_mw": "RMSE (MW)", "mape_pct": "MAPE", "bias_mw": "Bias (MW)",
        "skill_vs_persistence_weekly": "Skill vs weekly",
        "skill_vs_persistence_daily": "Skill vs daily",
        "horizon": "Horizon (h)", "dm_hourly": "DM hourly",
        "p_hourly": "p (hourly)", "dm_daily": "DM daily",
        "p_daily": "p (daily)", "significant": "Significant",
        "variant": "Variant", "origins": "Origins",
        "hybrid_skill": "Hybrid skill vs weekly",
        "candidates": "Candidate origins", "valid": "Valid origins",
        "coverage": "Coverage",
    }
    formats = {
        "n": lambda v: f"{int(v):,}", "mae_mw": _mw, "rmse_mw": _mw,
        "mape_pct": lambda v: f"{v:.2f}%", "bias_mw": lambda v: f"{v:+,.0f}",
        "skill_vs_persistence_weekly": _pct, "skill_vs_persistence_daily": _pct,
        "dm_hourly": lambda v: f"{v:+.2f}", "dm_daily": lambda v: f"{v:+.2f}",
        "p_hourly": _p, "p_daily": _p,
        "hybrid_skill": _pct, "origins": lambda v: f"{int(v):,}",
        "candidates": lambda v: f"{int(v):,}", "valid": lambda v: f"{int(v):,}",
        "coverage": lambda v: f"{v:.1%}",
        "Gap in 168 h window": lambda v: f"{int(v):,}",
        "Origin hour interpolated": lambda v: f"{int(v):,}",
        "Invalid target": lambda v: f"{int(v):,}",
        **{LABELS[m]: _mw for m in METHODS},
    }

    training_text = (
        f"{training_end:%Y-%m-%d %H:%M} UTC (direct models)"
        if training_end is not None else "2024 (see model metadata)"
    )
    tiles = [
        ("Best method", LABELS[best["method"]]),
        ("Best model MAE", f"{_mw(best_model['mae_mw'])} MW"),
        ("Best model skill vs weekly",
         _pct(best_model["skill_vs_persistence_weekly"])),
        ("Forecast origins", f"{origins:,}"),
    ]
    tiles_html = "".join(
        f'<div class="tile"><div class="tile-label">{html.escape(k)}</div>'
        f'<div class="tile-value">{html.escape(v)}</div></div>'
        for k, v in tiles
    )
    conclusions_html = "".join(f"<li>{c}</li>" for c in conclusions)
    period_text = (
        f"{test_start:%Y-%m-%d} → {(test_end - pd.Timedelta(hours=1)):%Y-%m-%d}"
    )

    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EnergyPredict AI — Out-of-sample model benchmark</title>
<script>{get_plotlyjs()}</script>
<style>
  body {{ margin: 0; background: #f6f7f9; color: {TEXT};
         font: 15px/1.55 Inter, "Segoe UI", system-ui, sans-serif; }}
  main {{ max-width: 1100px; margin: 0 auto; padding: 32px 24px 64px; }}
  h1 {{ font-size: 28px; margin: 0 0 4px; }}
  h2 {{ font-size: 20px; margin: 40px 0 12px; }}
  .sub {{ color: {TEXT_2}; margin: 0 0 24px; }}
  .tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 12px; }}
  .tile, .card {{ background: #fff; border: 1px solid #e3e5e8; border-radius: 10px; }}
  .tile {{ padding: 16px; }}
  .tile-label {{ color: {TEXT_2}; font-size: 13px; }}
  .tile-value {{ font-size: 24px; font-weight: 600; margin-top: 4px; }}
  .card {{ padding: 12px 16px; margin: 12px 0; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px;
           font-variant-numeric: tabular-nums; }}
  th, td {{ text-align: right; padding: 7px 10px; border-bottom: 1px solid #eceef1; }}
  th:first-child, td:first-child {{ text-align: left; }}
  th {{ color: {TEXT_2}; font-weight: 600; }}
  details summary {{ cursor: pointer; color: {TEXT_2}; margin: 8px 0; }}
  ul {{ padding-left: 20px; }} li {{ margin: 6px 0; }}
  code {{ background: #eef0f3; padding: 1px 5px; border-radius: 4px; }}
</style>
</head>
<body>
<main>
<h1>EnergyPredict AI — Out-of-sample model benchmark</h1>
<p class="sub">Spain hourly electricity demand (ENTSO-E ActualTotalLoad) ·
test targets {period_text} (UTC) · horizons +1 h to +6 h ·
generated {pd.Timestamp.now(tz="UTC"):%Y-%m-%d %H:%M} UTC</p>

<div class="tiles">{tiles_html}</div>

<h2>Conclusions</h2>
<div class="card"><ul>{conclusions_html}</ul></div>

<h2>Overall metrics</h2>
<div class="card">{_table_html(overall_view, formats, labels)}</div>

<h2>Accuracy by horizon</h2>
<div class="card">{_figure_html(fig_horizon)}</div>
<div class="card">{_figure_html(fig_skill)}</div>
<details><summary>Table: metrics by horizon</summary>
<div class="card">{_table_html(horizon_view, formats, labels)}</div></details>

<h2>Statistical significance</h2>
<div class="card">
<p>Diebold-Mariano test of each model against weekly persistence on absolute
errors; negative statistic = model better. Hourly origins overlap and the loss
differential keeps a daily cycle, so the long-run variance uses a Bartlett
kernel with a one-week bandwidth ({DM_HOURLY_LAG} h) on the real time grid
(gaps are not collapsed). As a robustness check the test is repeated on daily
means of the differential with a {DM_DAILY_LAG}-day bandwidth. p-values use a
Student t (n − 1). "Significant" requires both p-values below the Bonferroni
threshold {dm.attrs['bonferroni_threshold']:.4f} (0.05 / {len(dm)} tests).</p>
{_table_html(dm_view, formats, labels)}</div>

<h2>Coverage and gap-filling sensitivity</h2>
<div class="card">
<p>ENTSO-E 2025 data has scattered missing hours. Without filling, a single
missing hour invalidates every origin whose 168 h window contains it. Gaps of
up to {max_fill_hours} h are therefore interpolated as model inputs only
({filled['filled_hours']:,} hours); they are never scored. The table compares
both variants: by construction, origins valid without filling get identical
forecasts in both variants.</p>
{_table_html(coverage_table, formats, labels)}
</div>
<div class="card">{_table_html(sensitivity_view, formats, labels)}</div>
<div class="card">{_figure_html(fig_cov)}</div>

<h2>Seasonality of errors</h2>
<div class="card">{_figure_html(fig_month)}</div>
<div class="card">{_figure_html(fig_hour)}</div>

<h2>Example</h2>
<div class="card">{_figure_html(fig_week)}</div>

<h2>Methodology</h2>
<div class="card"><ul>
<li><b>No refitting, no leakage.</b> The published v1.0.0 models are used as
they are. Training data ends in 2024 (latest training target:
{training_text}); every test target is later. The hybrid horizon mapping was
selected on a different period (November 2026).</li>
<li><b>Rolling origin.</b> Every hour of the test period is a forecast origin.
Each forecast only uses demand observed up to its origin (168 h window);
the recursive model feeds back its own predictions, as in production.</li>
<li><b>Same conditions.</b> All five methods are scored on the identical set
of (origin, horizon) pairs. Gaps of up to {max_fill_hours} h are linearly
interpolated <i>only as model inputs</i> and never scored.</li>
<li><b>Interpolation never looks ahead.</b> Linear interpolation of a gap uses
the next real observation, and ENTSO-E quarter-hour interpolation of the last
quarter of hour <i>t</i> uses the first quarter of <i>t+1</i>. An origin is
therefore rejected when its own hour is filled or contains an interpolated
quarter-hour; for any earlier hour the interpolation anchor is at most the
origin. <code>tests/test_benchmark.py</code> verifies this by recomputing every
input window from data truncated at its origin.</li>
<li><b>Baselines.</b> Daily persistence: ŷ(t+h) = y(t+h−24). Weekly
persistence: ŷ(t+h) = y(t+h−168).</li>
<li><b>Fidelity.</b> The vectorised forecasters are checked against the
production functions in <code>tests/test_benchmark.py</code>, including a
test that perturbs future data and asserts the forecasts do not change.</li>
<li><b>Horizon definition.</b> Horizon = hours after the last available
observation. In production ENTSO-E publishes with a delay, so a forecast for
“+1 h from now” may need several model steps.</li>
<li><b>Data.</b> {len(period):,} of {expected_hours:,} hourly observations
available in the test period, {n_interp:,} with interpolated quarter-hours;
{filled['valid']:,} of {filled['candidates']:,} candidate origins are valid
({filled['coverage']:.1%}).</li>
</ul></div>

<h2>Limitations</h2>
<div class="card"><ul>
<li>One test period and one training run: results describe these models, not
Random Forests in general.</li>
<li>Models trained on 2024 are evaluated on a later period without
retraining; periodic retraining is expected to reduce drift.</li>
<li>No weather or holiday features: errors on public holidays and during
unusual weather are not modelled explicitly.</li>
</ul></div>
</main>
</body>
</html>
"""
    path = output_dir / "model_benchmark.html"
    path.write_text(document, encoding="utf-8")
    return path
