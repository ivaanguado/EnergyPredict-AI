"""Leakage-free rolling-origin benchmark of every forecasting method.

Design
------
* Models are used exactly as published (trained on 2024 data); they are
  never refitted, so any evaluation period after their training window is
  strictly out-of-sample.
* Every hour ``t`` of the test period is a forecast origin. Each method only
  sees demand observed up to ``t`` and forecasts ``t+1 ... t+6``.
* All methods are scored on the same (origin, horizon) pairs: an origin is
  kept only if its 168 h input window is complete and its six targets are
  real (non-interpolated) observations.
* Recursive, direct and hybrid forecasts are vectorised re-implementations
  of the production forecasters; ``tests/test_benchmark.py`` checks that
  they match ``forecast_recursive`` / ``forecast_direct`` / ``forecast_hybrid``.
"""

import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy import stats

from energypredict.evaluation.baselines import (
    BASELINE_SEASONS,
    WEEKLY_SEASON,
    seasonal_persistence,
)
from energypredict.features.feature_builder import FEATURE_COLUMNS
from energypredict.paths import PROJECT_ROOT
from energypredict.prediction.hybrid_forecast import HORIZON_METHODS
from energypredict.training.multihorizon_dataset import (
    get_horizon_features,
)

RECURSIVE_MODEL_PATH = PROJECT_ROOT / "models/random_forest_v1.joblib"
DIRECT_MODELS_DIR = PROJECT_ROOT / "models/direct_final"

MAX_HORIZON = 6
WINDOW = WEEKLY_SEASON
MAX_FILL_HOURS = 2
# Newey-West bandwidths for the Diebold-Mariano test (see significance_table).
DM_HOURLY_LAG = 168
DM_DAILY_LAG = 7
LOCAL_TZ = "Europe/Madrid"

MODEL_METHODS = ["recursive", "direct", "hybrid"]
METHODS = [*MODEL_METHODS, *BASELINE_SEASONS]


# ---------------------------------------------------------------------------
# Data preparation
# ---------------------------------------------------------------------------

def to_utc(value):
    """Timestamp in UTC; naive values are interpreted as UTC."""
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")

def to_regular_series(history, max_fill_hours=MAX_FILL_HOURS):
    """Reindex to a complete hourly UTC grid.

    Runs of up to ``max_fill_hours`` missing hours are linearly interpolated
    and flagged in ``filled`` (they can feed input windows but are never
    scored). Longer gaps stay NaN and invalidate the affected origins.
    """
    data = history.copy()
    data["datetime_utc"] = pd.to_datetime(data["datetime_utc"], utc=True)
    data = data.drop_duplicates("datetime_utc").set_index("datetime_utc")
    grid = pd.date_range(data.index.min(), data.index.max(), freq="h")
    series = data.reindex(grid)
    if "contains_interpolation" not in series:
        series["contains_interpolation"] = False
    series["contains_interpolation"] = (
        series["contains_interpolation"].fillna(False).astype(bool)
    )

    missing = series["demand_mw"].isna()
    run_id = (missing != missing.shift()).cumsum()
    run_length = missing.groupby(run_id).transform("size")
    fill = missing & (run_length <= max_fill_hours)
    interpolated = series["demand_mw"].interpolate(limit_area="inside")
    series["demand_mw"] = series["demand_mw"].where(~fill, interpolated)
    series["filled"] = fill & series["demand_mw"].notna()

    series.index.name = "datetime_utc"
    return series[["demand_mw", "contains_interpolation", "filled"]]


EXCLUSION_REASONS = (
    "window_gap",
    "origin_interpolated",
    "target_invalid",
)


def select_origins(series, test_start, test_end, max_horizon=MAX_HORIZON,
                   return_reasons=False):
    """Positions of valid origins whose targets fall in [test_start, test_end).

    Rejection rules (checked in this order):

    * ``window_gap``: a missing hour in the 168 h input window.
    * ``origin_interpolated``: the origin hour itself was filled at hourly
      level or contains an interpolated quarter-hour. Both interpolations can
      use the following (future) observation; for any earlier hour of the
      window the anchor of the interpolation is at most the origin, so it is
      already known when the forecast is issued.
    * ``target_invalid``: a target is missing, interpolated or filled.
    """
    times = series.index
    values = series["demand_mw"].to_numpy(dtype=float)
    filled = (
        series["filled"].to_numpy() if "filled" in series
        else np.zeros(len(series), dtype=bool)
    )
    valid_target = (
        ~np.isnan(values)
        & ~series["contains_interpolation"].to_numpy()
        & ~filled
    )
    missing = np.isnan(values).astype(int)
    missing_cum = np.concatenate([[0], np.cumsum(missing)])

    test_start = to_utc(test_start)
    test_end = to_utc(test_end)

    interpolated = series["contains_interpolation"].to_numpy()
    reasons = dict.fromkeys(EXCLUSION_REASONS, 0)

    origins = []
    for i in range(WINDOW - 1, len(times) - max_horizon):
        if times[i + 1] < test_start or times[i + max_horizon] >= test_end:
            continue
        if missing_cum[i + 1] - missing_cum[i + 1 - WINDOW]:
            reasons["window_gap"] += 1
        elif filled[i] or interpolated[i]:
            reasons["origin_interpolated"] += 1
        elif not valid_target[i + 1:i + max_horizon + 1].all():
            reasons["target_invalid"] += 1
        else:
            origins.append(i)
    origins = np.asarray(origins, dtype=int)
    return (origins, reasons) if return_reasons else origins


def coverage_summary(history, test_start, test_end,
                     max_fill_hours=MAX_FILL_HOURS, max_horizon=MAX_HORIZON):
    """Valid origins vs candidate origins, overall and per month (UTC)."""
    test_start, test_end = to_utc(test_start), to_utc(test_end)
    series = to_regular_series(history, max_fill_hours=max_fill_hours)
    origins, reasons = select_origins(
        series, test_start, test_end, return_reasons=True
    )
    candidates = pd.date_range(
        test_start - pd.Timedelta(hours=1),
        test_end - pd.Timedelta(hours=max_horizon + 1),
        freq="h",
    )

    def month(times):
        first_target = pd.DatetimeIndex(times) + pd.Timedelta(hours=1)
        return first_target.tz_localize(None).to_period("M").astype(str)

    monthly = pd.DataFrame({
        "candidates": pd.Series(month(candidates)).value_counts(),
        "valid": pd.Series(month(series.index[origins])).value_counts(),
    }).fillna(0).astype(int).sort_index()
    monthly["coverage"] = monthly["valid"] / monthly["candidates"]
    monthly.index.name = "month"
    return {
        "max_fill_hours": max_fill_hours,
        "candidates": len(candidates),
        "valid": len(origins),
        "coverage": len(origins) / len(candidates),
        "reasons": reasons,
        "filled_hours": int(series["filled"].sum()),
        "monthly": monthly.reset_index(),
    }


# ---------------------------------------------------------------------------
# Vectorised forecasters (equivalent to the production implementations)
# ---------------------------------------------------------------------------

def window_features(windows, target_times):
    """FEATURE_COLUMNS for the hour after each 168 h window.

    Mirrors ``build_features``: lags and rolling statistics come from the
    window; calendar features use the target hour in Europe/Madrid.
    """
    local = pd.DatetimeIndex(target_times).tz_convert(LOCAL_TZ)
    last_24 = windows[:, -24:]
    features = pd.DataFrame({
        "hour": local.hour,
        "day_of_week": local.day_of_week,
        "month": local.month,
        "is_weekend": (local.day_of_week >= 5).astype(int),
        "lag_1": windows[:, -1],
        "lag_2": windows[:, -2],
        "lag_24": windows[:, -24],
        "lag_168": windows[:, -168],
        "rolling_mean_24": last_24.mean(axis=1),
        "rolling_std_24": last_24.std(axis=1, ddof=1),
        "rolling_mean_168": windows.mean(axis=1),
    })
    return features[FEATURE_COLUMNS]


def build_windows(values, origins):
    offsets = np.arange(-WINDOW + 1, 1)
    return np.asarray(values, dtype=float)[origins[:, None] + offsets]


def forecast_recursive_batch(model, feature_columns, values, times, origins,
                             steps=MAX_HORIZON):
    windows = build_windows(values, origins)
    extended = np.concatenate(
        [windows, np.full((len(origins), steps), np.nan)], axis=1
    )
    predictions = np.empty((len(origins), steps))
    for step in range(steps):
        current = extended[:, step:step + WINDOW]
        target_times = times[origins + step + 1]
        X = window_features(current, target_times)[feature_columns]
        predictions[:, step] = model.predict(X)
        extended[:, WINDOW + step] = predictions[:, step]
    return predictions


def forecast_direct_batch(models, feature_columns, values, times, origins,
                          steps=MAX_HORIZON):
    windows = build_windows(values, origins)
    base = window_features(windows, times[origins + 1])
    base["origin_datetime_utc"] = times[origins]
    predictions = np.empty((len(origins), steps))
    for horizon in range(1, steps + 1):
        X = get_horizon_features(base, horizon, feature_columns)
        predictions[:, horizon - 1] = models[horizon].predict(X)
    return predictions


def combine_hybrid(recursive, direct, steps=MAX_HORIZON):
    hybrid = np.empty_like(direct)
    for horizon in range(1, steps + 1):
        source = direct if HORIZON_METHODS[horizon] == "direct" else recursive
        hybrid[:, horizon - 1] = source[:, horizon - 1]
    return hybrid


# ---------------------------------------------------------------------------
# Benchmark
# ---------------------------------------------------------------------------

def load_models(recursive_path=RECURSIVE_MODEL_PATH,
                direct_dir=DIRECT_MODELS_DIR):
    recursive = joblib.load(recursive_path)
    direct = {
        h: joblib.load(Path(direct_dir) / f"random_forest_h{h}.joblib")
        for h in range(1, MAX_HORIZON + 1)
    }
    columns = recursive["feature_columns"]
    if any(a["feature_columns"] != columns for a in direct.values()):
        raise ValueError("Recursive and direct feature columns differ.")
    training_end = max(
        (a.get("training_target_end_utc") for a in direct.values()
         if a.get("training_target_end_utc") is not None),
        default=None,
    )
    return {
        "recursive": recursive["model"],
        "direct": {h: a["model"] for h, a in direct.items()},
        "feature_columns": columns,
        "training_target_end_utc": training_end,
    }


def run_benchmark(history, test_start, test_end, models,
                  max_fill_hours=MAX_FILL_HOURS):
    """Long DataFrame with one row per (origin, horizon, method)."""
    series = to_regular_series(history, max_fill_hours=max_fill_hours)
    values = series["demand_mw"].to_numpy(dtype=float)
    times = series.index
    origins = select_origins(series, test_start, test_end)
    if len(origins) == 0:
        raise ValueError("No valid forecast origins in the test period.")

    columns = models["feature_columns"]
    recursive = forecast_recursive_batch(
        models["recursive"], columns, values, times, origins
    )
    direct = forecast_direct_batch(
        models["direct"], columns, values, times, origins
    )
    forecasts = {
        "recursive": recursive,
        "direct": direct,
        "hybrid": combine_hybrid(recursive, direct),
    }
    for name, season in BASELINE_SEASONS.items():
        forecasts[name] = np.column_stack([
            seasonal_persistence(values, origins, h, season)
            for h in range(1, MAX_HORIZON + 1)
        ])

    frames = []
    for horizon in range(1, MAX_HORIZON + 1):
        target_idx = origins + horizon
        base = pd.DataFrame({
            "origin_datetime_utc": times[origins],
            "target_datetime_utc": times[target_idx],
            "horizon": horizon,
            "actual_mw": values[target_idx],
        })
        for method in METHODS:
            frame = base.copy()
            frame["method"] = method
            frame["predicted_mw"] = forecasts[method][:, horizon - 1]
            frames.append(frame)

    results = pd.concat(frames, ignore_index=True)
    results["error_mw"] = results["predicted_mw"] - results["actual_mw"]
    return results


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def summarize(results, by=("method",)):
    by = list(by)
    grouped = results.assign(
        abs_error=results["error_mw"].abs(),
        sq_error=results["error_mw"] ** 2,
        ape=(results["error_mw"] / results["actual_mw"]).abs() * 100,
    ).groupby(by, sort=False)
    table = pd.DataFrame({
        "n": grouped.size(),
        "mae_mw": grouped["abs_error"].mean(),
        "rmse_mw": np.sqrt(grouped["sq_error"].mean()),
        "mape_pct": grouped["ape"].mean(),
        "bias_mw": grouped["error_mw"].mean(),
    }).reset_index()
    return table


def add_skill(table, reference="persistence_weekly", keys=()):
    """Skill score 1 - MAE / MAE_reference (positive = better)."""
    keys = list(keys)
    ref = table[table["method"] == reference][[*keys, "mae_mw"]]
    ref = ref.rename(columns={"mae_mw": "_ref"})
    merged = table.merge(ref, on=keys, how="left") if keys else (
        table.assign(_ref=ref["_ref"].iloc[0])
    )
    merged[f"skill_vs_{reference}"] = 1 - merged["mae_mw"] / merged["_ref"]
    return merged.drop(columns="_ref")


def newey_west_variance(centered, lag, n_obs=None):
    """Long-run variance with a Bartlett kernel (always non-negative).

    ``centered`` is the demeaned series on a regular time grid with zeros in
    the missing slots, so autocovariances only use pairs of observations that
    are truly ``k`` periods apart.
    """
    centered = np.asarray(centered, dtype=float)
    n_obs = len(centered) if n_obs is None else n_obs
    variance = centered @ centered / n_obs
    for k in range(1, min(lag, len(centered) - 1) + 1):
        weight = 1 - k / (lag + 1)
        variance += 2 * weight * (centered[k:] @ centered[:-k]) / n_obs
    return variance


def diebold_mariano(loss_diff, lag, freq="h"):
    """Diebold-Mariano test on a time-indexed loss differential.

    loss_diff: Series indexed by timestamp (gaps allowed), e.g.
    ``|e_model| - |e_reference|``. Returns (statistic, two-sided p-value);
    a negative statistic means the model has the lower loss. The p-value uses
    a Student t with n - 1 degrees of freedom (Harvey et al., 1997).
    """
    d = loss_diff.dropna().sort_index()
    n = len(d)
    if n < 3:
        raise ValueError("Not enough observations for the DM test.")
    grid = pd.date_range(d.index.min(), d.index.max(), freq=freq)
    centered = (d - d.mean()).reindex(grid).fillna(0.0).to_numpy()
    variance = newey_west_variance(centered, lag, n_obs=n)
    statistic = d.mean() / np.sqrt(variance / n)
    p_value = 2 * stats.t.sf(abs(statistic), df=n - 1)
    return float(statistic), float(p_value)


def significance_table(results, reference="persistence_weekly",
                       hourly_lag=DM_HOURLY_LAG, daily_lag=DM_DAILY_LAG,
                       alpha=0.05):
    """DM test of every model against a reference, per horizon.

    Hourly origins overlap and the loss differential keeps a strong daily
    cycle (autocorrelation ~0.4 at lag 24 in the 2025 benchmark), so:

    * ``hourly``: Bartlett bandwidth of one week (168 h), which covers the
      daily and weekly cycles instead of down-weighting them;
    * ``daily``: robustness check on daily means of the differential
      (removes the intraday structure) with a 7-day bandwidth.

    A result counts as significant only if both p-values are below the
    Bonferroni threshold ``alpha / number of tests``.
    """
    rows = []
    for horizon, group in results.groupby("horizon"):
        pivot = group.pivot(
            index="origin_datetime_utc", columns="method", values="error_mw"
        )
        for method in MODEL_METHODS:
            diff = pivot[method].abs() - pivot[reference].abs()
            daily = diff.groupby(diff.index.floor("D")).mean()
            stat_h, p_h = diebold_mariano(diff, hourly_lag, freq="h")
            stat_d, p_d = diebold_mariano(daily, daily_lag, freq="D")
            rows.append({
                "horizon": horizon,
                "method": method,
                "reference": reference,
                "dm_hourly": stat_h,
                "p_hourly": p_h,
                "dm_daily": stat_d,
                "p_daily": p_d,
            })
    table = pd.DataFrame(rows)
    table["p_max"] = table[["p_hourly", "p_daily"]].max(axis=1)
    threshold = alpha / len(table)
    table["significant"] = (
        (table["p_max"] < threshold)
        & (table["dm_hourly"] < 0)
        & (table["dm_daily"] < 0)
    )
    table.attrs["bonferroni_threshold"] = threshold
    return table


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None):
    from energypredict.evaluation.benchmark_report import write_report
    from energypredict.ingestion.entsoe_history import fetch_hourly_history

    parser = argparse.ArgumentParser(
        description="Out-of-sample benchmark of EnergyPredict AI forecasts."
    )
    parser.add_argument("--start", default="2025-01-01",
                        help="First target date (UTC), inclusive.")
    parser.add_argument("--end", default="2026-01-01",
                        help="Last target date (UTC), exclusive.")
    parser.add_argument("--output-dir", default=str(PROJECT_ROOT / "reports"))
    parser.add_argument("--max-fill-hours", type=int, default=MAX_FILL_HOURS,
                        help="Longest gap (hours) filled as model input.")
    args = parser.parse_args(argv)

    test_start = to_utc(args.start)
    test_end = to_utc(args.end)
    # One extra week of history feeds the lag/rolling features of the
    # first origins; those observations are inputs, never targets.
    history_start = test_start - pd.Timedelta(days=8)

    models = load_models()
    training_end = models["training_target_end_utc"]
    if training_end is not None and test_start <= training_end:
        raise ValueError(
            f"Test period starts before the end of training ({training_end})."
        )

    cache = (
        PROJECT_ROOT / "data/processed"
        / f"benchmark_history_{history_start:%Y%m%d}_{test_end:%Y%m%d}.parquet"
    )
    history = fetch_hourly_history(history_start, test_end, cache)

    results = run_benchmark(
        history, test_start, test_end, models, max_fill_hours=args.max_fill_hours
    )
    # Sensitivity: same benchmark without hourly gap filling.
    strict = run_benchmark(
        history, test_start, test_end, models, max_fill_hours=0
    )

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    results.to_parquet(
        PROJECT_ROOT / "data/processed/benchmark_predictions.parquet",
        index=False,
    )
    report = write_report(
        results=results,
        strict_results=strict,
        history=history,
        max_fill_hours=args.max_fill_hours,
        test_start=test_start,
        test_end=test_end,
        training_end=training_end,
        output_dir=output_dir,
    )
    print(f"Report: {report}")


if __name__ == "__main__":
    main()
