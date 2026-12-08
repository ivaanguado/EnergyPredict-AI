import unittest

import numpy as np
import pandas as pd
from synthetic import make_history, make_models

from energypredict.evaluation.baselines import seasonal_persistence
from energypredict.evaluation.benchmark import (
    METHODS,
    combine_hybrid,
    coverage_summary,
    diebold_mariano,
    forecast_direct_batch,
    forecast_recursive_batch,
    newey_west_variance,
    run_benchmark,
    select_origins,
    summarize,
    to_regular_series,
)
from energypredict.prediction.direct_forecast import forecast_direct
from energypredict.prediction.hybrid_forecast import forecast_hybrid
from energypredict.prediction.recursive_forecast import forecast_recursive

END = pd.Timestamp("2025-03-31 23:00", tz="UTC")


class TestBenchmark(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.history = make_history(hours=24 * 28, end=END)
        recursive, direct, columns = make_models(cls.history)
        cls.models = {
            "recursive": recursive,
            "direct": direct,
            "feature_columns": columns,
            "training_target_end_utc": None,
        }
        cls.series = to_regular_series(cls.history)
        cls.values = cls.series["demand_mw"].to_numpy()
        cls.times = cls.series.index
        cls.test_start = END - pd.Timedelta(days=7)
        cls.test_end = END + pd.Timedelta(hours=1)

    def test_vectorised_forecasts_match_production(self):
        origins = select_origins(self.series, self.test_start, self.test_end)
        sample = origins[[0, len(origins) // 2, -1]]
        columns = self.models["feature_columns"]

        recursive = forecast_recursive_batch(
            self.models["recursive"], columns, self.values, self.times, sample
        )
        direct = forecast_direct_batch(
            self.models["direct"], columns, self.values, self.times, sample
        )
        hybrid = combine_hybrid(recursive, direct)

        for row, origin in enumerate(sample):
            history = self.history.iloc[: origin + 1]
            expected = {
                "recursive": forecast_recursive(
                    self.models["recursive"], columns, history, steps=6
                ),
                "direct": forecast_direct(
                    self.models["direct"], columns, history, max_horizon=6
                ),
                "hybrid": forecast_hybrid(
                    self.models["recursive"], self.models["direct"],
                    columns, history, steps=6,
                ),
            }
            batch = {"recursive": recursive, "direct": direct,
                     "hybrid": hybrid}
            for method, frame in expected.items():
                with self.subTest(method=method, origin=int(origin)):
                    np.testing.assert_allclose(
                        batch[method][row],
                        frame["predicted_demand_mw"].to_numpy(),
                        rtol=0, atol=1e-6,
                    )

    def test_no_future_leakage(self):
        """Changing data after the origin must not change any forecast."""
        origins = select_origins(self.series, self.test_start, self.test_end)
        origin = origins[len(origins) // 2]
        columns = self.models["feature_columns"]

        tampered = self.values.copy()
        tampered[origin + 1:] *= 3

        for batch_fn, model in (
            (forecast_recursive_batch, self.models["recursive"]),
            (forecast_direct_batch, self.models["direct"]),
        ):
            original = batch_fn(model, columns, self.values, self.times,
                                np.array([origin]))
            changed = batch_fn(model, columns, tampered, self.times,
                               np.array([origin]))
            np.testing.assert_array_equal(original, changed)

        for season in (24, 168):
            for horizon in range(1, 7):
                np.testing.assert_array_equal(
                    seasonal_persistence(self.values, [origin], horizon, season),
                    seasonal_persistence(tampered, [origin], horizon, season),
                )

    def test_seasonal_persistence(self):
        values = np.arange(400, dtype=float)
        self.assertEqual(seasonal_persistence(values, [200], 1, 24)[0], 177)
        self.assertEqual(seasonal_persistence(values, [200], 6, 168)[0], 38)
        with self.assertRaises(ValueError):
            seasonal_persistence(values, [200], 25, 24)

    def test_origin_selection_skips_gaps_and_interpolation(self):
        history = self.history.copy()
        short_gap = END - pd.Timedelta(days=2)
        long_gap = pd.date_range(END - pd.Timedelta(days=4), periods=3,
                                 freq="h")
        interp_time = END - pd.Timedelta(days=5)
        history = history[
            ~history["datetime_utc"].isin([short_gap, *long_gap])
        ]
        history.loc[history["datetime_utc"] == interp_time,
                    "contains_interpolation"] = True

        series = to_regular_series(history)
        self.assertTrue(series.loc[short_gap, "filled"])
        self.assertTrue(series.loc[long_gap, "demand_mw"].isna().all())

        origins = select_origins(series, self.test_start, self.test_end)
        times = series.index
        self.assertGreater(len(origins), 0)

        for origin in origins:
            window = times[origin - 167: origin + 1]
            targets = times[origin + 1: origin + 7]
            # Filled hours may feed the window, but never as the origin
            # hour (its interpolation uses the following hour).
            self.assertNotEqual(times[origin], short_gap)
            self.assertFalse(window.isin(long_gap).any())
            for excluded in (short_gap, interp_time, *long_gap):
                self.assertNotIn(excluded, targets)
            self.assertGreaterEqual(targets[0], self.test_start)

    def test_all_methods_share_the_same_samples(self):
        results = run_benchmark(
            self.history, self.test_start, self.test_end, self.models
        )
        keys = results.groupby("method")[
            ["origin_datetime_utc", "horizon"]
        ].apply(lambda g: frozenset(map(tuple, g.to_numpy())))
        self.assertEqual(set(keys.index), set(METHODS))
        self.assertEqual(len(set(keys)), 1)

        table = summarize(results)
        self.assertTrue((table["n"] == table["n"].iloc[0]).all())
        self.assertTrue((table["mae_mw"] > 0).all())

    def _gappy_history(self):
        """Short gaps (1 h, 2 h), a long gap (5 h) and interpolated hours."""
        history = self.history.copy()
        times = history["datetime_utc"]
        drop = [END - pd.Timedelta(hours=h) for h in (30, 70, 71)]
        drop += list(pd.date_range(END - pd.Timedelta(days=13), periods=5,
                                   freq="h"))
        history = history[~times.isin(drop)].copy()
        for h in (12, 50, 100):
            history.loc[history["datetime_utc"]
                        == END - pd.Timedelta(hours=h),
                        "contains_interpolation"] = True
        return history

    def test_inputs_match_data_known_at_origin(self):
        """Every window equals the one rebuilt from data truncated at t."""
        history = self._gappy_history()
        series = to_regular_series(history)
        self.assertGreater(series["filled"].sum(), 0)
        origins = select_origins(series, self.test_start, self.test_end)
        self.assertGreater(len(origins), 0)
        values = series["demand_mw"].to_numpy()

        for origin in origins:
            origin_time = series.index[origin]
            truncated = to_regular_series(
                history[history["datetime_utc"] <= origin_time]
            )
            self.assertEqual(truncated.index[-1], origin_time)
            np.testing.assert_array_equal(
                values[origin - 167: origin + 1],
                truncated["demand_mw"].to_numpy()[-168:],
            )

    def test_origin_hour_with_interpolation_is_rejected(self):
        history = self._gappy_history()
        series = to_regular_series(history)
        origins, reasons = select_origins(
            series, self.test_start, self.test_end, return_reasons=True
        )
        flagged = series["contains_interpolation"] | series["filled"]
        self.assertFalse(flagged.to_numpy()[origins].any())
        self.assertGreater(reasons["origin_interpolated"], 0)

    def test_coverage_accounts_for_every_candidate(self):
        history = self._gappy_history()
        for fill in (0, 2):
            cov = coverage_summary(history, self.test_start, self.test_end,
                                   max_fill_hours=fill)
            self.assertEqual(
                cov["valid"] + sum(cov["reasons"].values()),
                cov["candidates"],
            )
            self.assertEqual(cov["monthly"]["valid"].sum(), cov["valid"])
        strict = coverage_summary(history, self.test_start, self.test_end,
                                  max_fill_hours=0)
        filled = coverage_summary(history, self.test_start, self.test_end,
                                  max_fill_hours=2)
        self.assertGreater(filled["valid"], strict["valid"])

    def test_diebold_mariano(self):
        rng = np.random.default_rng(1)
        index = pd.date_range("2025-01-01", periods=2000, freq="h")
        diff = pd.Series(rng.normal(-0.5, 1, 2000), index=index)
        stat, p_value = diebold_mariano(diff, lag=24)
        self.assertLess(stat, 0)
        self.assertLess(p_value, 0.01)

        # Gaps must not shift lags: removing observations keeps the grid.
        gappy = diff.drop(index[::7])
        stat_gappy, _ = diebold_mariano(gappy, lag=24)
        self.assertLess(stat_gappy, 0)

    def test_newey_west_matches_plain_variance_without_lags(self):
        x = np.array([1.0, -2.0, 0.5, 0.5])
        self.assertAlmostEqual(newey_west_variance(x, 0), x @ x / 4)
        self.assertGreaterEqual(newey_west_variance(x, 3), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
