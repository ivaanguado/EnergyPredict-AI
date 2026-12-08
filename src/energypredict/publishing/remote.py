"""Read a published data bundle (HTTPS URL or local directory).

Used by the read-only cloud dashboard: no database, no models, no ENTSO-E
token. Every file is checked against the SHA-256 in ``manifest.json``.
"""

import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import requests

from energypredict.publishing.bundle import (
    MANIFEST_FILE,
    METRICS,
    OBSERVATIONS,
    PREDICTIONS,
    SCHEMA_VERSION,
)

MAX_FILE_BYTES = 20 * 1024 * 1024
TIMEOUT_SECONDS = 20

DATE_COLUMNS = {
    PREDICTIONS: [
        "generated_at_utc",
        "generation_hour_utc",
        "last_observation_utc",
        "target_datetime_utc",
    ],
    METRICS: [],
    OBSERVATIONS: ["datetime_utc"],
}


class PublicationError(RuntimeError):
    """The bundle is missing, malformed or fails verification."""


@dataclass(frozen=True)
class Publication:
    manifest: dict
    predictions: pd.DataFrame | None
    metrics: pd.DataFrame | None
    observations: pd.DataFrame | None


def _is_url(source):
    return urlparse(str(source)).scheme in {"http", "https"}


def _read_bytes(source, name):
    if _is_url(source):
        if urlparse(source).scheme != "https":
            raise PublicationError("Only HTTPS sources are allowed.")
        url = source.rstrip("/") + "/" + name
        try:
            response = requests.get(url, timeout=TIMEOUT_SECONDS)
        except requests.RequestException as error:
            raise PublicationError(f"Cannot download {name}.") from error
        if response.status_code != 200:
            raise PublicationError(f"{name}: HTTP {response.status_code}.")
        content = response.content
    else:
        path = Path(source) / name
        if not path.is_file():
            raise PublicationError(f"{name} not found.")
        content = path.read_bytes()

    if len(content) > MAX_FILE_BYTES:
        raise PublicationError(f"{name} exceeds {MAX_FILE_BYTES} bytes.")
    return content


def load_publication(source):
    """Download, verify and parse the bundle at ``source``."""

    if not source:
        raise PublicationError("No publication source configured.")

    try:
        manifest = json.loads(_read_bytes(source, MANIFEST_FILE))
    except json.JSONDecodeError as error:
        raise PublicationError("manifest.json is not valid JSON.") from error

    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise PublicationError(
            f"Unsupported schema version {manifest.get('schema_version')!r}."
        )

    frames = {}
    for tier, info in manifest.get("tiers", {}).items():
        if tier not in DATE_COLUMNS:
            continue
        # Las observaciones solo se aceptan si su licencia consta confirmada.
        if tier == OBSERVATIONS and not manifest.get("observations_licence_confirmed"):
            continue

        content = _read_bytes(source, info["file"])
        if hashlib.sha256(content).hexdigest() != info.get("sha256"):
            raise PublicationError(f"{info['file']}: checksum mismatch.")

        frame = pd.read_csv(io.BytesIO(content))
        for column in DATE_COLUMNS[tier]:
            if column in frame:
                frame[column] = pd.to_datetime(
                    frame[column], utc=True, format="ISO8601"
                )
        frames[tier] = frame

    return Publication(
        manifest=manifest,
        predictions=frames.get(PREDICTIONS),
        metrics=frames.get(METRICS),
        observations=frames.get(OBSERVATIONS),
    )
