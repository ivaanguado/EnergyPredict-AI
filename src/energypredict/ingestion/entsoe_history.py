"""Download long ENTSO-E demand histories month by month (with cache)."""

from pathlib import Path

import pandas as pd

from energypredict.ingestion.entsoe_client import (
    get_entsoe_demand,
    parse_entsoe_demand,
)
from energypredict.processing.entsoe_transform import (
    transform_entsoe_to_hourly,
)

ENTSOE_FORMAT = "%Y%m%d%H%M"


def _to_utc(value):
    ts = pd.Timestamp(value)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def _complete_hours_only(raw):
    """Fallback aggregation: keep hours with every quarter-hour present."""
    data = raw[["datetime_utc", "demand_mw"]].copy()
    data["datetime_utc"] = pd.to_datetime(data["datetime_utc"], utc=True)
    data["hour"] = data["datetime_utc"].dt.floor("h")
    hourly = data.groupby("hour")["demand_mw"].agg(["mean", "count"])
    hourly = hourly[hourly["count"] == 4]
    return pd.DataFrame({
        "datetime_utc": hourly.index,
        "demand_mw": hourly["mean"].to_numpy(),
        "contains_interpolation": False,
    })


def fetch_month(start, end):
    """Hourly demand for [start, end) using the production transform."""
    xml = get_entsoe_demand(
        start_date=start.strftime(ENTSOE_FORMAT),
        end_date=end.strftime(ENTSOE_FORMAT),
    )
    raw = parse_entsoe_demand(xml)
    try:
        hourly = transform_entsoe_to_hourly(raw)
    except ValueError as error:
        # Long gaps are rejected by the production transform. For the
        # benchmark the gap is left empty instead of being interpolated.
        print(f"  {start:%Y-%m}: {error} -> complete hours only")
        hourly = _complete_hours_only(raw)
    return hourly[["datetime_utc", "demand_mw", "contains_interpolation"]]


def fetch_hourly_history(start, end, cache_path=None):
    """Hourly demand for [start, end) in UTC, cached as Parquet."""
    start = _to_utc(start)
    end = _to_utc(end)

    if cache_path is not None and Path(cache_path).exists():
        return pd.read_parquet(cache_path)

    bounds = list(pd.date_range(start, end, freq="MS"))
    if not bounds or bounds[0] != start:
        bounds.insert(0, start)
    if bounds[-1] != end:
        bounds.append(end)

    months = []
    for month_start, month_end in zip(bounds[:-1], bounds[1:]):
        print(f"Downloading {month_start:%Y-%m-%d} -> {month_end:%Y-%m-%d}")
        months.append(fetch_month(month_start, month_end))

    history = (
        pd.concat(months, ignore_index=True)
        .drop_duplicates("datetime_utc", keep="last")
        .sort_values("datetime_utc")
        .reset_index(drop=True)
    )
    history = history[
        (history["datetime_utc"] >= start) & (history["datetime_utc"] < end)
    ].reset_index(drop=True)

    if cache_path is not None:
        Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
        history.to_parquet(cache_path, index=False)

    return history
