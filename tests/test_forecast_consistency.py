import os
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

import predict
from predict import (
    get_recent_history,
    get_horizon_limits,
    predict_next_hour,
)
from synthetic import make_history, make_models


METHODS = [
    "recursive",
    "direct",
    "hybrid",
]

RUN_LIVE = os.getenv("ENERGYPREDICT_LIVE_TESTS") == "1"
MODELS_AVAILABLE = (
    predict.RECURSIVE_MODEL_PATH.exists()
    and predict.DIRECT_MODELS_DIR.exists()
)


class ForecastConsistencyChecks:
    """A forecast for +h must match step h of a longer forecast."""

    history = None
    generation_hour = None

    def check_method(self, method):
        limits = get_horizon_limits(self.history, method)
        max_horizon = limits["max_horizon"]

        if max_horizon < 2:
            self.skipTest("Horizontes insuficientes para comparar.")

        full_forecast = predict_next_hour(
            method=method,
            horizon=max_horizon,
            return_data=True,
            history=self.history,
        )["forecast"]

        for horizon in range(1, max_horizon):
            with self.subTest(method=method, horizon=horizon):
                if (
                    pd.Timestamp.now(tz="UTC").floor("h")
                    != self.generation_hour
                ):
                    self.skipTest("La hora ha cambiado durante la prueba.")

                individual = predict_next_hour(
                    method=method,
                    horizon=horizon,
                    return_data=True,
                    history=self.history,
                )
                target = individual["target_hour"]
                self.assertEqual(
                    target,
                    self.generation_hour + pd.Timedelta(hours=horizon),
                )

                full_prediction = full_forecast.loc[
                    full_forecast["datetime_utc"] == target,
                    "predicted_demand_mw",
                ]
                self.assertEqual(len(full_prediction), 1)

                individual_prediction = (
                    individual["forecast"].iloc[-1]["predicted_demand_mw"]
                )
                self.assertTrue(
                    np.isclose(
                        full_prediction.iloc[0],
                        individual_prediction,
                        rtol=0,
                        atol=1e-6,
                    ),
                    msg=f"Predicciones diferentes: {method}, horizonte {horizon}",
                )

    def test_recursive(self):
        self.check_method("recursive")

    def test_direct(self):
        self.check_method("direct")

    def test_hybrid(self):
        self.check_method("hybrid")


class TestForecastConsistencyOffline(
    ForecastConsistencyChecks,
    unittest.TestCase,
):
    """Synthetic history and lightweight models: no network required."""

    @classmethod
    def setUpClass(cls):
        cls.generation_hour = pd.Timestamp.now(tz="UTC").floor("h")
        cls.history = make_history(
            end=cls.generation_hour - pd.Timedelta(hours=2)
        )
        recursive, direct, columns = make_models(cls.history)

        cls._patches = [
            patch.object(
                predict,
                "load_recursive_model",
                return_value=(recursive, columns),
            ),
            patch.object(
                predict,
                "load_direct_models",
                return_value=(direct, columns),
            ),
            patch("builtins.print"),
        ]
        for p in cls._patches:
            p.start()

    @classmethod
    def tearDownClass(cls):
        for p in cls._patches:
            p.stop()

    def test_rejects_horizon_beyond_data_delay(self):
        stale = self.history.iloc[:-10]
        with self.assertRaises(ValueError):
            predict_next_hour(
                method="direct",
                horizon=1,
                return_data=True,
                history=stale,
            )


@unittest.skipUnless(
    RUN_LIVE and MODELS_AVAILABLE,
    "Live test: set ENERGYPREDICT_LIVE_TESTS=1 (needs network, "
    "ENTSOE_API_TOKEN and the published models).",
)
class TestForecastConsistencyLive(
    ForecastConsistencyChecks,
    unittest.TestCase,
):
    """Real ENTSO-E data and published models."""

    @classmethod
    def setUpClass(cls):
        cls.history = get_recent_history()
        cls.generation_hour = pd.Timestamp.now(tz="UTC").floor("h")


if __name__ == "__main__":
    unittest.main(verbosity=2)
