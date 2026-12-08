"""Naive seasonal baselines for hourly demand forecasting.

A forecast issued at origin ``t`` for ``t + h`` copies the value observed
one season earlier: ``y(t + h - season)``. With ``season >= h`` the value is
always known at the origin, so the baselines never use future data.
"""

import numpy as np

DAILY_SEASON = 24
WEEKLY_SEASON = 168

BASELINE_SEASONS = {
    "persistence_daily": DAILY_SEASON,
    "persistence_weekly": WEEKLY_SEASON,
}


def seasonal_persistence(values, origin_idx, horizon, season):
    """Return ``values[origin + horizon - season]`` for each origin.

    values: 1-D array of a gap-free hourly series (NaN marks missing hours).
    origin_idx: integer positions of the forecast origins.
    """
    if not 1 <= horizon <= season:
        raise ValueError(
            "The horizon must be between 1 and the season length."
        )
    source = np.asarray(origin_idx) + horizon - season
    if source.min(initial=0) < 0:
        raise ValueError("Not enough history for the seasonal baseline.")
    return np.asarray(values, dtype=float)[source]
