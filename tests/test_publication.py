"""Public bundle: tier separation, licence gate, aggregation and remote reader."""

import ast
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from energypredict.evaluation.metrics import calculate_metrics
from energypredict.publishing import bundle
from energypredict.publishing.remote import PublicationError, load_publication
from energypredict.storage import database

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


def iso(value):
    return value.isoformat()


class PublicationTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db_path = root / "db" / "energypredict.db"
        self.out = root / "public"

        for name, value in {
            "DATABASE_DIR": self.db_path.parent,
            "DATABASE_PATH": self.db_path,
        }.items():
            patcher = patch.object(database, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        database.initialize_database()
        self._populate()

    def _populate(self):
        rng = np.random.default_rng(0)
        rows, history = [], []
        # 30 horas evaluadas para recursive/direct h1 y h3, más 6 sin evaluar.
        for i in range(36):
            target = NOW - timedelta(hours=40 - i)
            actual = 25000 + 1000 * np.sin(i / 4)
            history.append((iso(target), actual, int(i == 5), iso(NOW)))
            for method in ("recursive", "direct"):
                for horizon in (1, 3):
                    predicted = actual + rng.normal(0, 300)
                    rows.append(
                        (
                            iso(target - timedelta(hours=horizon)),
                            iso(target - timedelta(hours=horizon + 1)),
                            iso(target),
                            method,
                            horizon,
                            horizon,
                            predicted,
                            actual if i < 30 else None,
                            iso(target - timedelta(hours=horizon)),
                        )
                    )
        # Una única hora predicha muchas veces (hybrid h2): no debe publicarse.
        lone = NOW - timedelta(hours=20)
        for k in range(30):
            rows.append(
                (
                    iso(lone),
                    iso(lone),
                    iso(lone),
                    "hybrid",
                    2,
                    2,
                    24000.0 + k,
                    25000.0,
                    iso(lone),
                )
            )

        with closing(sqlite3.connect(self.db_path)) as connection, connection:
            connection.executemany(
                "INSERT INTO predictions (generated_at_utc, last_observation_utc, "
                "target_datetime_utc, method, horizon_hours, model_steps, "
                "predicted_demand_mw, actual_demand_mw, generation_hour_utc) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            connection.executemany(
                "INSERT INTO recent_history VALUES (?, ?, ?, ?)", history
            )

    def write(self, tiers=bundle.DEFAULT_TIERS, **kwargs):
        return bundle.write_bundle(self.db_path, self.out, tiers, now=NOW, **kwargs)


class TestBundle(PublicationTestCase):
    def test_default_tiers_exclude_actual_values_and_observations(self):
        manifest = self.write()

        self.assertEqual(
            sorted(p.name for p in self.out.iterdir()),
            ["manifest.json", "metrics.csv", "predictions.csv"],
        )
        predictions = pd.read_csv(self.out / "predictions.csv")
        self.assertEqual(list(predictions.columns), bundle.PREDICTION_COLUMNS)
        self.assertNotIn("actual_demand_mw", predictions.columns)
        self.assertFalse(manifest["observations_licence_confirmed"])
        self.assertNotIn("observations", manifest["tiers"])
        self.assertIn("ENTSO-E", manifest["attribution"])

    def test_observations_require_licence_confirmation(self):
        with self.assertRaises(bundle.LicenseNotConfirmedError):
            self.write(bundle.ALL_TIERS)
        self.assertFalse(self.out.exists())

        manifest = self.write(bundle.ALL_TIERS, licence_confirmed=True)
        observations = pd.read_csv(self.out / "observations.csv")
        self.assertEqual(len(observations), 36)
        self.assertEqual(manifest["tiers"]["observations"]["rows"], 36)

    def test_stale_observations_are_removed(self):
        self.write(bundle.ALL_TIERS, licence_confirmed=True)
        self.write()
        self.assertFalse((self.out / "observations.csv").exists())

    def test_licence_flag_parsing(self):
        self.assertTrue(bundle.license_confirmed({bundle.LICENSE_ENV_VAR: "TRUE"}))
        self.assertFalse(bundle.license_confirmed({bundle.LICENSE_ENV_VAR: "1"}))
        self.assertFalse(bundle.license_confirmed({}))
        with self.assertRaises(ValueError):
            bundle.parse_tiers("predictions,raw")

    def test_metrics_match_evaluator_and_suppress_small_groups(self):
        self.write()
        metrics = pd.read_csv(self.out / "metrics.csv")

        self.assertGreater(len(metrics), 0)
        self.assertTrue((metrics["n_hours"] >= bundle.DEFAULT_MIN_SAMPLES).all())
        # 30 predicciones de una sola hora: suprimidas pese a n=30.
        self.assertNotIn("hybrid", set(metrics["method"]))

        with closing(sqlite3.connect(self.db_path)) as connection:
            raw = pd.read_sql_query(
                "SELECT * FROM predictions WHERE method='recursive' "
                "AND horizon_hours=1",
                connection,
            )
        expected = calculate_metrics(raw)
        row = metrics[
            (metrics["window"] == "all")
            & (metrics["method"] == "recursive")
            & (metrics["horizon_hours"] == 1)
        ].iloc[0]
        self.assertEqual(row["n"], expected["count"])
        self.assertAlmostEqual(row["mae_mw"], expected["mae"], delta=0.05)
        self.assertAlmostEqual(row["rmse_mw"], expected["rmse"], delta=0.05)
        self.assertAlmostEqual(row["mape_pct"], expected["mape"], delta=0.005)

        evaluated = raw.dropna(subset=["actual_demand_mw"])
        bias = (evaluated["predicted_demand_mw"] - evaluated["actual_demand_mw"]).mean()
        self.assertAlmostEqual(row["bias_mw"], bias, delta=0.05)


class TestRemote(PublicationTestCase):
    def test_roundtrip_from_local_directory(self):
        self.write()
        publication = load_publication(self.out)

        self.assertIsNone(publication.observations)
        self.assertEqual(len(publication.predictions), 36 * 4 + 30)
        self.assertEqual(
            str(publication.predictions["target_datetime_utc"].dt.tz), "UTC"
        )

    def test_checksum_mismatch_is_rejected(self):
        self.write()
        with open(self.out / "predictions.csv", "a", encoding="utf-8") as handle:
            handle.write("tampered\n")
        with self.assertRaises(PublicationError):
            load_publication(self.out)

    def test_observations_ignored_without_licence_flag(self):
        self.write(bundle.ALL_TIERS, licence_confirmed=True)
        manifest_path = self.out / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["observations_licence_confirmed"] = False
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        self.assertIsNone(load_publication(self.out).observations)

    def test_invalid_sources(self):
        with self.assertRaises(PublicationError):
            load_publication("http://example.com/bundle")
        with self.assertRaises(PublicationError):
            load_publication("")
        self.write()
        manifest_path = self.out / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["schema_version"] = 99
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaises(PublicationError):
            load_publication(self.out)


FORBIDDEN_IMPORTS = (
    "predict",
    "joblib",
    "sklearn",
    "energypredict.storage",
    "energypredict.ingestion",
    "energypredict.prediction",
    "energypredict.automation",
)


def imported_modules(path):
    """Module-level imports (lazy imports inside CLI functions are allowed)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


@unittest.skipUnless(
    (ROOT / "cloud" / "streamlit_app.py").exists(),
    "cloud/ is not part of the Docker image",
)
class TestCloudDashboard(PublicationTestCase):
    def test_read_only_dependencies(self):
        for relative in (
            "cloud/streamlit_app.py",
            "src/energypredict/publishing/remote.py",
            "src/energypredict/publishing/bundle.py",
            "app/views/benchmark.py",
        ):
            for module in imported_modules(ROOT / relative):
                self.assertFalse(
                    any(
                        module == name or module.startswith(name + ".")
                        for name in FORBIDDEN_IMPORTS
                    ),
                    f"{relative} imports {module}",
                )

    def run_app(self, source):
        from streamlit.testing.v1 import AppTest

        env = {"ENERGYPREDICT_PUBLICATION_URL": str(source)}
        with patch.dict(os.environ, env):
            app = AppTest.from_file(str(ROOT / "cloud" / "streamlit_app.py"))
            app.run(timeout=60)
        return app

    def test_app_renders_published_bundle(self):
        self.write()
        app = self.run_app(self.out)
        self.assertFalse(app.exception, app.exception)
        self.assertEqual(len(app.dataframe), 1)

        env = {"ENERGYPREDICT_PUBLICATION_URL": str(self.out)}
        with patch.dict(os.environ, env):
            for section in ("Rendimiento", "Benchmark", "Datos"):
                app.button_group(key="cloud_nav").set_value(section).run(timeout=60)
                self.assertFalse(app.exception, f"{section}: {app.exception}")
            # Sin licencia confirmada se avisa de que no hay observaciones.
            self.assertEqual(len(app.info), 1)

    def test_app_handles_missing_bundle(self):
        app = self.run_app(self.out / "missing")
        self.assertFalse(app.exception, app.exception)
        self.assertEqual(len(app.dataframe), 0)


if __name__ == "__main__":
    unittest.main()
