"""Build the public data bundle from the worker's SQLite database.

Usage::

    python -m energypredict.publishing.bundle --output-dir public
    python -m energypredict.publishing.bundle --output-dir public \
        --tiers predictions,metrics,observations   # needs licence confirmation

Observations (original ENTSO-E data) are written only when they are requested
explicitly *and* the environment variable
``ENERGYPREDICT_OBSERVATIONS_LICENSE_CONFIRMED`` is ``true``.
"""

import argparse
import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from energypredict import __version__

SCHEMA_VERSION = 1

PREDICTIONS = "predictions"
METRICS = "metrics"
OBSERVATIONS = "observations"

ALL_TIERS = (PREDICTIONS, METRICS, OBSERVATIONS)
DEFAULT_TIERS = (PREDICTIONS, METRICS)

TIER_FILES = {
    PREDICTIONS: "predictions.csv",
    METRICS: "metrics.csv",
    OBSERVATIONS: "observations.csv",
}

MANIFEST_FILE = "manifest.json"

LICENSE_ENV_VAR = "ENERGYPREDICT_OBSERVATIONS_LICENSE_CONFIRMED"

DEFAULT_MIN_SAMPLES = 24
DEFAULT_PREDICTION_DAYS = 30
METRIC_WINDOWS = {"7d": 7, "30d": 30, "all": None}

MODEL_RELEASE = "models-v1.0.0"

ATTRIBUTION = (
    "Demand data: ENTSO-E Transparency Platform (actual total load, Spain). "
    "Forecasts and metrics: EnergyPredict AI. ENTSO-E does not endorse this "
    "project."
)

# Columnas públicas de las predicciones: nunca incluyen la demanda real.
PREDICTION_COLUMNS = [
    "generated_at_utc",
    "generation_hour_utc",
    "last_observation_utc",
    "target_datetime_utc",
    "method",
    "horizon_hours",
    "model_steps",
    "predicted_demand_mw",
    "evaluated",
]

METRIC_COLUMNS = [
    "window",
    "method",
    "horizon_hours",
    "n",
    "n_hours",
    "mae_mw",
    "rmse_mw",
    "mape_pct",
    "bias_mw",
]

OBSERVATION_COLUMNS = ["datetime_utc", "demand_mw", "contains_interpolation"]


class LicenseNotConfirmedError(RuntimeError):
    """Observations were requested without licence confirmation."""


def license_confirmed(environ=None):
    environ = os.environ if environ is None else environ
    return environ.get(LICENSE_ENV_VAR, "").strip().lower() == "true"


def parse_tiers(value):
    tiers = [t.strip() for t in value.split(",") if t.strip()]
    unknown = sorted(set(tiers) - set(ALL_TIERS))
    if unknown:
        raise ValueError(f"Unknown tiers: {', '.join(unknown)}")
    if not tiers:
        raise ValueError("At least one tier is required.")
    return tuple(dict.fromkeys(tiers))


def _read_table(connection, query, params=()):
    return pd.read_sql_query(query, connection, params=params)


def _utc(series):
    return pd.to_datetime(series, utc=True, format="ISO8601")


def build_predictions(connection, now, days=DEFAULT_PREDICTION_DAYS):
    """Own forecasts of the last ``days`` days, without actual values."""

    frame = _read_table(
        connection,
        "SELECT generated_at_utc, generation_hour_utc, last_observation_utc, "
        "target_datetime_utc, method, horizon_hours, model_steps, "
        "predicted_demand_mw, actual_demand_mw IS NOT NULL AS evaluated "
        "FROM predictions",
    )
    if frame.empty:
        return pd.DataFrame(columns=PREDICTION_COLUMNS)

    target = _utc(frame["target_datetime_utc"])
    frame = frame[target >= now - timedelta(days=days)]
    frame = frame.sort_values(["target_datetime_utc", "method", "horizon_hours"])
    frame["evaluated"] = frame["evaluated"].astype(int)
    return frame[PREDICTION_COLUMNS].reset_index(drop=True)


def _aggregate(group):
    actual = group["actual_demand_mw"].to_numpy(dtype=float)
    predicted = group["predicted_demand_mw"].to_numpy(dtype=float)
    errors = predicted - actual
    valid = actual != 0
    return pd.Series(
        {
            "n": len(group),
            "n_hours": group["target_datetime_utc"].nunique(),
            "mae_mw": float(np.mean(np.abs(errors))),
            "rmse_mw": float(np.sqrt(np.mean(np.square(errors)))),
            "mape_pct": (
                float(np.mean(np.abs(errors[valid] / actual[valid])) * 100)
                if valid.any()
                else np.nan
            ),
            "bias_mw": float(np.mean(errors)),
        }
    )


def build_metrics(connection, now, min_samples=DEFAULT_MIN_SAMPLES):
    """Aggregated error metrics per window, method and horizon.

    Groups covering fewer than ``min_samples`` distinct target hours are
    omitted: with very few hours (one, in the limit, even if it was predicted
    several times) MAE and bias would reveal the individual actual values.
    ``horizon_hours`` 0 means all horizons. ``bias_mw`` is
    mean(predicted - actual), rounded to 0.1 MW.
    """

    if min_samples < 2:
        raise ValueError("min_samples must be at least 2.")

    frame = _read_table(
        connection,
        "SELECT target_datetime_utc, method, horizon_hours, "
        "predicted_demand_mw, actual_demand_mw FROM predictions "
        "WHERE actual_demand_mw IS NOT NULL",
    )
    if frame.empty:
        return pd.DataFrame(columns=METRIC_COLUMNS)

    target = _utc(frame["target_datetime_utc"])
    rows = []
    for window, days in METRIC_WINDOWS.items():
        subset = frame if days is None else frame[target >= now - timedelta(days=days)]
        if subset.empty:
            continue

        by_horizon = subset.groupby(["method", "horizon_hours"]).apply(
            _aggregate, include_groups=False
        )
        overall = subset.groupby("method").apply(_aggregate, include_groups=False)
        overall["horizon_hours"] = 0
        overall = overall.reset_index().set_index(["method", "horizon_hours"])

        combined = pd.concat([by_horizon, overall]).reset_index()
        combined.insert(0, "window", window)
        rows.append(combined)

    if not rows:
        return pd.DataFrame(columns=METRIC_COLUMNS)

    metrics = pd.concat(rows, ignore_index=True)
    for column in ("n", "n_hours", "horizon_hours"):
        metrics[column] = metrics[column].astype(int)
    metrics = metrics[metrics["n_hours"] >= min_samples].copy()
    metrics[["mae_mw", "rmse_mw", "bias_mw"]] = metrics[
        ["mae_mw", "rmse_mw", "bias_mw"]
    ].round(1)
    metrics["mape_pct"] = metrics["mape_pct"].round(2)
    return metrics[METRIC_COLUMNS].reset_index(drop=True)


def build_observations(connection):
    """Original ENTSO-E data stored by the worker (licence-gated tier)."""

    return _read_table(
        connection,
        "SELECT datetime_utc, demand_mw, contains_interpolation "
        "FROM recent_history ORDER BY datetime_utc",
    )[OBSERVATION_COLUMNS]


def read_service_summary(connection):
    try:
        row = connection.execute(
            "SELECT status, last_success_utc, cycle_count FROM service_status "
            "WHERE id = 1"
        ).fetchone()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    return {"status": row[0], "last_success_utc": row[1], "cycle_count": row[2]}


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_bundle(
    database_path,
    output_dir,
    tiers=DEFAULT_TIERS,
    *,
    licence_confirmed=False,
    min_samples=DEFAULT_MIN_SAMPLES,
    prediction_days=DEFAULT_PREDICTION_DAYS,
    now=None,
):
    """Write the selected tiers and ``manifest.json``; return the manifest."""

    tiers = tuple(dict.fromkeys(tiers))
    if OBSERVATIONS in tiers and not licence_confirmed:
        raise LicenseNotConfirmedError(
            "Observations are original ENTSO-E data: confirm the licence "
            f"({LICENSE_ENV_VAR}=true) before publishing them."
        )

    database_path = Path(database_path)
    if not database_path.exists():
        raise FileNotFoundError(database_path)

    now = now or datetime.now(UTC)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Elimina ficheros de niveles no seleccionados (p. ej. observaciones antiguas).
    for name in [*TIER_FILES.values(), MANIFEST_FILE]:
        (output_dir / name).unlink(missing_ok=True)

    builders = {
        PREDICTIONS: lambda c: build_predictions(c, now, prediction_days),
        METRICS: lambda c: build_metrics(c, now, min_samples),
        OBSERVATIONS: build_observations,
    }

    files = {}
    connection = sqlite3.connect(f"file:{database_path}?mode=ro", uri=True)
    try:
        for tier in tiers:
            frame = builders[tier](connection)
            path = output_dir / TIER_FILES[tier]
            frame.to_csv(path, index=False, lineterminator="\n")
            files[tier] = {
                "file": path.name,
                "rows": int(len(frame)),
                "sha256": _sha256(path),
            }
        service = read_service_summary(connection)
    finally:
        connection.close()

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": now.isoformat(),
        "app_version": __version__,
        "model_release": MODEL_RELEASE,
        "tiers": files,
        "observations_licence_confirmed": bool(licence_confirmed),
        "metrics_min_samples": min_samples,
        "prediction_days": prediction_days,
        "service": service,
        "attribution": ATTRIBUTION,
    }
    (output_dir / MANIFEST_FILE).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main(argv=None):
    from energypredict.storage.database import DATABASE_PATH

    parser = argparse.ArgumentParser(
        description="Build the public data bundle for the cloud dashboard."
    )
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--database", default=str(DATABASE_PATH))
    parser.add_argument(
        "--tiers",
        default=",".join(DEFAULT_TIERS),
        help=f"Comma-separated subset of {', '.join(ALL_TIERS)}.",
    )
    parser.add_argument("--min-samples", type=int, default=DEFAULT_MIN_SAMPLES)
    parser.add_argument("--prediction-days", type=int, default=DEFAULT_PREDICTION_DAYS)
    args = parser.parse_args(argv)

    manifest = write_bundle(
        args.database,
        args.output_dir,
        parse_tiers(args.tiers),
        licence_confirmed=license_confirmed(),
        min_samples=args.min_samples,
        prediction_days=args.prediction_days,
    )
    summary = ", ".join(f"{k}={v['rows']}" for k, v in manifest["tiers"].items())
    print(f"Bundle written to {args.output_dir}: {summary}")


if __name__ == "__main__":
    main()
