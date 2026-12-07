"""Offline fixtures: synthetic demand history and lightweight models.

They allow the forecasting pipeline to be tested without network
access, ENTSO-E credentials or the published model artifacts.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

from energypredict.features.feature_builder import (
    FEATURE_COLUMNS,
    build_features,
)


def make_history(hours=24 * 21, end=None, seed=0):
    """Hourly demand with daily/weekly seasonality and noise (UTC)."""
    if end is None:
        end = pd.Timestamp.now(tz="UTC").floor("h") - pd.Timedelta(hours=2)
    dates = pd.date_range(end=end, periods=hours, freq="h", tz="UTC")
    rng = np.random.default_rng(seed)
    hour = dates.hour.to_numpy()
    dow = dates.dayofweek.to_numpy()
    demand = (
        28_000
        + 4_000 * np.sin(2 * np.pi * (hour - 6) / 24)
        - 2_500 * (dow >= 5)
        + rng.normal(0, 300, len(dates))
    )
    return pd.DataFrame({
        "datetime_utc": dates,
        "demand_mw": demand,
        "contains_interpolation": False,
    })


def make_models(history, n_estimators=5):
    """Small recursive model and six direct models trained on history."""
    features = build_features(history).dropna()
    X = features[FEATURE_COLUMNS]
    y = features["target_next_hour"]

    def fit(seed):
        model = RandomForestRegressor(
            n_estimators=n_estimators,
            max_depth=4,
            random_state=seed,
        )
        return model.fit(X, y)

    recursive = fit(0)
    direct = {h: fit(h) for h in range(1, 7)}
    return recursive, direct, list(FEATURE_COLUMNS)
