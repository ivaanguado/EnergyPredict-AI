"""Location of the project's runtime files (.env, data/, models/, reports/).

Resolution order:

1. ``ENERGYPREDICT_HOME`` environment variable, if set.
2. Source checkout, editable install or Docker image (``<root>/src/energypredict``):
   the directory that contains ``src/``.
3. Regular installation (site-packages): the current working directory.
"""

import os
from pathlib import Path

HOME_ENV_VAR = "ENERGYPREDICT_HOME"


def resolve_project_root(package_dir=None, environ=None):
    environ = os.environ if environ is None else environ
    override = environ.get(HOME_ENV_VAR)
    if override:
        return Path(override).expanduser().resolve()

    package_dir = Path(package_dir or Path(__file__).resolve().parent)
    if package_dir.parent.name == "src":
        return package_dir.parent.parent

    return Path.cwd().resolve()


PROJECT_ROOT = resolve_project_root()
