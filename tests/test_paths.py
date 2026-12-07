import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from energypredict.paths import HOME_ENV_VAR, resolve_project_root


class TestProjectRoot(unittest.TestCase):

    def test_environment_variable_has_priority(self):
        with tempfile.TemporaryDirectory() as home:
            root = resolve_project_root(
                package_dir=Path(home) / "src" / "energypredict",
                environ={HOME_ENV_VAR: home},
            )
            self.assertEqual(root, Path(home).resolve())

    def test_source_checkout(self):
        repo = Path("/repo")
        root = resolve_project_root(
            package_dir=repo / "src" / "energypredict", environ={}
        )
        self.assertEqual(root, repo)

    def test_regular_installation_uses_working_directory(self):
        with tempfile.TemporaryDirectory() as workdir:
            with patch("energypredict.paths.Path.cwd",
                       return_value=Path(workdir)):
                root = resolve_project_root(
                    package_dir=Path("/venv/lib/site-packages/energypredict"),
                    environ={},
                )
            self.assertEqual(root, Path(workdir).resolve())


if __name__ == "__main__":
    unittest.main(verbosity=2)
