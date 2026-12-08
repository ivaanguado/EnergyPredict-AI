"""Cloud worker: workflow security policy and encrypted state recovery."""

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "cloud-worker.yml"
SCRIPTS = ROOT / "scripts" / "cloud"
KEY = "k" * 16 + "synthetic-test-key-0123456789"


def split_steps(text):
    """Map step name (or action) -> step text, for the single job."""

    steps = {}
    for chunk in re.split(r"\n(?=      - )", text.split("    steps:\n", 1)[1]):
        match = re.search(r"(?:name|uses): ([^\n#]+)", chunk)
        steps[match.group(1).strip()] = chunk
    return steps


@unittest.skipUnless(WORKFLOW.exists(), "workflow not available")
class TestWorkflowPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")
        cls.steps = split_steps(cls.text)

    def test_disabled_by_default_and_least_privilege(self):
        self.assertIn("\npermissions:\n  contents: read\n", self.text)
        self.assertIn("    if: vars.CLOUD_WORKER_ENABLED == 'true'\n", self.text)
        self.assertEqual(self.text.count("contents: write"), 1)
        self.assertNotIn("pull_request", self.text)
        self.assertIn("persist-credentials: false", self.text)

    def test_single_concurrent_run(self):
        self.assertRegex(
            self.text,
            r"\nconcurrency:\n  group: cloud-worker\n  cancel-in-progress: false\n",
        )

    def test_actions_pinned_to_commit(self):
        uses = re.findall(r"uses: (\S+)", self.text)
        self.assertTrue(uses)
        for action in uses:
            self.assertRegex(action, r"@[0-9a-f]{40}$", action)

    def test_secrets_only_where_needed(self):
        expected = {
            "secrets.ENTSOE_API_TOKEN": {"Check secrets", "Run one worker cycle"},
            "secrets.STATE_ENCRYPTION_KEY": {
                "Check secrets",
                "Restore encrypted state",
                "Save encrypted state",
            },
            "github.token": {
                "Download and verify models",
                "Restore encrypted state",
                "Save encrypted state",
                "Push public bundle",
            },
        }
        for reference, allowed in expected.items():
            used = {name for name, body in self.steps.items() if reference in body}
            self.assertEqual(used, allowed, reference)

        # Ningún paso con token de escritura o clave ejecuta código Python.
        for name in expected["github.token"] | {"Restore encrypted state"}:
            self.assertNotIn("python -m", self.steps[name], name)

    def test_publication_gates(self):
        build = self.steps["Build public bundle"]
        self.assertIn("vars.PUBLICATION_ENABLED == 'true'", build)
        self.assertIn("vars.ENTSOE_LICENSE_CONFIRMED == 'true'", build)
        self.assertIn("'predictions,metrics'", build)
        self.assertIn("ENTSOE_LICENSE_CONFIRMED", self.steps["Push public bundle"])


def find_bash():
    """Git Bash on Windows (not the WSL launcher), /bin/bash elsewhere."""

    if os.name == "nt":
        git = shutil.which("git")
        if not git:
            return None
        candidate = Path(git).resolve().parents[1] / "bin" / "bash.exe"
        return str(candidate) if candidate.exists() else None
    return shutil.which("bash")


BASH = find_bash()
TOOLS = BASH and shutil.which("git") and (shutil.which("gpg") or os.name == "nt")


@unittest.skipUnless(TOOLS, "bash, git and gpg are required")
class TestStateRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.remote = base / "remote.git"
        self.work = base / "work"
        self.git("init", "-q", "--bare", str(self.remote), cwd=base)
        self.git("init", "-q", str(self.work), cwd=base)
        self.git("remote", "add", "origin", str(self.remote))
        self.db = self.work / "data" / "energypredict.db"
        self.make_database(self.db)

    def git(self, *args, cwd=None):
        return subprocess.run(
            ["git", *args],
            cwd=cwd or self.work,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def make_database(self, path, value=25000.0):
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.executescript(
                "CREATE TABLE predictions (id INTEGER PRIMARY KEY, v REAL);"
                "CREATE TABLE recent_history (datetime_utc TEXT, demand_mw REAL);"
                "CREATE TABLE service_status (id INTEGER PRIMARY KEY);"
            )
            connection.execute("INSERT INTO recent_history VALUES ('t', ?)", (value,))

    def run_script(self, *args, key=KEY, env=None):
        environment = {
            **os.environ,
            "STATE_ENCRYPTION_KEY": key,
            "PYTHON": sys.executable.replace("\\", "/"),
        }
        environment.pop("GITHUB_TOKEN", None)
        environment.update(env or {})
        return subprocess.run(
            [BASH, *args],
            cwd=self.work,
            env=environment,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def state(self, command, database="data/energypredict.db", **kwargs):
        return self.run_script(
            str(SCRIPTS / "state.sh").replace("\\", "/"), command, database, **kwargs
        )

    def push(self, branch, directory, **kwargs):
        return self.run_script(
            str(SCRIPTS / "push_snapshot.sh").replace("\\", "/"),
            branch,
            str(directory).replace("\\", "/"),
            "test",
            **kwargs,
        )

    def remote_git(self, *args):
        return self.git(f"--git-dir={self.remote}", *args)

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_first_run_save_and_restore(self):
        restored = self.work / "restored.db"
        result = self.state("restore", "restored.db")
        self.assert_ok(result)
        self.assertIn("first run", result.stdout)
        self.assertFalse(restored.exists())

        self.assert_ok(self.state("save"))
        self.assert_ok(self.state("save"))
        self.assertEqual(self.remote_git("rev-list", "--count", "worker-state"), "1")
        self.assertEqual(
            self.remote_git("ls-tree", "--name-only", "worker-state"), "state.db.gpg"
        )
        blob = subprocess.run(
            ["git", f"--git-dir={self.remote}", "show", "worker-state:state.db.gpg"],
            capture_output=True,
            check=True,
        ).stdout
        self.assertNotIn(b"SQLite format 3", blob)

        self.assert_ok(self.state("restore", "restored.db"))
        self.assertEqual(restored.read_bytes(), self.db.read_bytes())

    def test_failures_never_overwrite_local_or_remote_state(self):
        self.assert_ok(self.state("save"))
        good_commit = self.remote_git("rev-parse", "worker-state")
        target = self.work / "target.db"
        target.write_bytes(b"sentinel")

        # Clave incorrecta, clave corta.
        self.assertNotEqual(
            self.state("restore", "target.db", key="x" * 40).returncode, 0
        )
        self.assertNotEqual(self.state("save", key="short").returncode, 0)
        self.assertEqual(target.read_bytes(), b"sentinel")

        # Base de datos local corrupta: no se guarda.
        self.db.write_bytes(b"not a database")
        self.assertNotEqual(self.state("save").returncode, 0)
        self.assertEqual(self.remote_git("rev-parse", "worker-state"), good_commit)

        # Fichero remoto corrupto: la restauración falla sin escribir.
        corrupt = self.work / "corrupt"
        corrupt.mkdir()
        (corrupt / "state.db.gpg").write_bytes(b"garbage")
        self.assert_ok(self.push("worker-state", corrupt))
        self.assertNotEqual(self.state("restore", "target.db").returncode, 0)
        self.assertEqual(target.read_bytes(), b"sentinel")

        # Remoto inaccesible: falla en lugar de arrancar vacío.
        self.git("remote", "set-url", "origin", str(self.work / "missing.git"))
        result = self.state("restore", "target.db")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not starting empty", result.stderr)
        self.assertEqual(target.read_bytes(), b"sentinel")

    def test_push_allowlist(self):
        public = self.work / "public"
        public.mkdir()
        (public / "manifest.json").write_text("{}", encoding="utf-8")
        (public / "predictions.csv").write_text("a\n", encoding="utf-8")
        self.assert_ok(self.push("published-data", public))

        (public / "observations.csv").write_text("a\n", encoding="utf-8")
        self.assertNotEqual(self.push("published-data", public).returncode, 0)
        licence = {"ENERGYPREDICT_OBSERVATIONS_LICENSE_CONFIRMED": "true"}
        self.assert_ok(self.push("published-data", public, env=licence))

        (public / "energypredict.db").write_bytes(b"private")
        self.assertNotEqual(
            self.push("published-data", public, env=licence).returncode, 0
        )
        self.assertNotEqual(self.push("main", public).returncode, 0)
        self.assertNotEqual(self.push("worker-state", public).returncode, 0)
        self.assertNotIn(
            "energypredict.db",
            self.remote_git("ls-tree", "--name-only", "published-data"),
        )


if __name__ == "__main__":
    unittest.main()
