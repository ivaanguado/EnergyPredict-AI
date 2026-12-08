# CLAUDE.md — EnergyPredict AI

Portfolio project: hourly electricity demand forecasting for Spain (ENTSO-E data, Random Forest, SQLite, Streamlit, Power BI, Docker). Stable release **v1.0.0** (tags `v1.0.0`, `models-v1.0.0`); **v1.1.0** prepared (see `CHANGELOG.md`; version source: `src/energypredict/__init__.py`, read dynamically by `pyproject.toml` and the dashboard). Evolve the existing code; never rewrite from scratch.

## Working rules
- No code changes, commits, pushes, releases or deployments without the owner's explicit approval.
- Keep forecasting behaviour stable (models and logic unchanged since v1.0.0); propose changes before applying them.
- Code, identifiers and docs in English; existing code comments/messages are in Spanish (keep consistency within a file).
- Owner works on Windows (CMD/PowerShell). Infrastructure budget so far: 0 €.

## Data and models
- Source: ENTSO-E Transparency Platform API, ActualTotalLoad, Spain, PT15M → aggregated to hourly. Token in `.env` (`ENTSOE_API_TOKEN`, see `.env.example`).
- REE / ESIOS were abandoned (403s, granularity limits, incomplete data). That code now lives in `legacy/ree_esios/` (unused).
- Timestamps are UTC internally; UI converts to Europe/Madrid. Interpolated points are flagged and excluded from evaluation.
- Models (not in git, ~195 MB, from Release `models-v1.0.0`): `models/random_forest_v1.joblib` (recursive) and `models/direct_final/random_forest_h{1..6}.joblib` (direct). Trained on 2024 data.
- Strategies: recursive, direct, hybrid (`HORIZON_METHODS` in `prediction/hybrid_forecast.py`: h2 recursive, rest direct). Max horizon 6 h, adjusted to data freshness.

## Layout
- `predict.py` — core forecasting entry (history fetch, horizon limits, predictions); imported by app and tests.
- `app/dashboard.py` — Streamlit entry point (adds `src/` and root to `sys.path`, hence Ruff E402 ignore): state, data sync, top navigation (`segmented_control` key `nav`), header. Views in `app/views/` (`prediction`, `comparison`, `performance`, `benchmark`, `service`; `auto_update` = sidebar fragment that reruns the app when the worker stores new data). Design system in `app/ui/` (`theme.py` palette/formatting/Plotly style, `components.py` HTML cards/pills) + `app/styles/main.css` + `.streamlit/config.toml`. `st.html` strips inline `<svg>`: icons are CSS masks. UI text in Spanish.
- `src/energypredict/` — `ingestion`, `processing`, `features`, `training`, `prediction`, `evaluation`, `storage` (SQLite repositories), `automation` (worker service, filelock, heartbeat), `exporting` (Power BI CSVs).
- `scripts/` — offline ENTSO-E experiments (`process_entsoe.py`, `compare_forecasts.py`, `validate_october.py`). `notebooks/` — EDA, features, training.
- `evaluation/benchmark.py` + `benchmark_report.py` + `baselines.py` — leakage-free rolling-origin benchmark (vectorised copies of the production forecasters; fidelity and no-leakage enforced by `tests/test_benchmark.py`). Output: `reports/` (the dashboard Benchmark view reads `reports/benchmark_*.csv`; only those CSVs go into the Docker image via `.dockerignore` exceptions, not the HTML). 2025 results: hybrid MAE 806 MW, +43.2% skill vs weekly persistence, 67.8% origin coverage (gaps ≤2 h filled as inputs only; origin hour must not be interpolated). DM: Bartlett 168 h on time grid + daily-means check, Bonferroni. Report embeds plotly.js (offline, ~5 MB).
- Cloud demo (prepared, inactive; `docs/cloud-deployment.md`): `.github/workflows/cloud-worker.yml` (hourly `service --once`, gated by repo variables `CLOUD_WORKER_ENABLED`/`PUBLICATION_ENABLED`/`ENTSOE_LICENSE_CONFIRMED`; GPG-encrypted SQLite in orphan branch `worker-state` via `scripts/cloud/state.sh`; secrets only in the steps that need them, `persist-credentials: false`, actions pinned to SHAs; policy and recovery in `tests/test_cloud_deployment.py`; bundle in `published-data` via `scripts/cloud/push_snapshot.sh`), `energypredict.publishing` (`bundle`: tiers predictions/metrics/observations, observations licence-gated, metrics need >=24 distinct hours; `remote`: HTTPS/local reader with SHA-256 checks) and `cloud/streamlit_app.py` (read-only: no models/DB/token; deps `cloud/requirements.txt`; its tests skip in Docker).
- `ingestion/entsoe_history.py` — monthly ENTSO-E download with Parquet cache.
- SQLite in `data/database/`; Power BI exports in `data/exports/`; reports in `powerbi/`.
- `pyproject.toml` (package `energypredict`, `pip install -e . --no-deps`); `requirements.txt` = full dev env (pinned); `requirements-prod.txt` = runtime pins (Docker, CI).
- Runtime root: `energypredict/paths.py` (`ENERGYPREDICT_HOME` > source checkout/Docker > cwd for regular installs). Use `PROJECT_ROOT` from there; never hardcode `parents[n]`.

## Commands
```cmd
:: Tests (unittest). Default suite is offline (synthetic fixtures in tests/synthetic.py).
set PYTHONPATH=src;.
python -m unittest discover -s tests -v
:: Live ENTSO-E + published models (opt-in)
set ENERGYPREDICT_LIVE_TESTS=1

:: Lint (also in CI; ruff pinned in requirements.txt)
ruff check .
ruff format --check app

:: Out-of-sample benchmark (downloads ENTSO-E data, no training)
python -m energypredict.evaluation.benchmark --start 2025-01-01 --end 2026-01-01

:: Dashboard / worker / one-off cycle
streamlit run app/dashboard.py
python -m energypredict.automation.service --interval 300
python -m energypredict.automation.service --once

:: Docker (services: initialize -> dashboard on 127.0.0.1:8501 + worker; volume energypredict-data; ./models mounted read-only)
docker compose up -d --build
docker compose exec dashboard python -m unittest discover -s tests -v
```
Python 3.14.2 (local `.venv`, Docker `python:3.14.2-slim`). CI: `.github/workflows/ci.yml` (Ruff + offline tests + Docker build).

Windows + antivirus HTTPS inspection (e.g. Norton): ENTSO-E calls fail with an SSL error logged only as `RuntimeError`. Fix is venv-local (`.venv\ssl\energypredict-ca-bundle.pem` + `energypredict_local_ca.pth` setting `REQUESTS_CA_BUNDLE`); never put it in `.env` (compose passes `.env` to containers) and never disable verification. Regenerate after recreating `.venv` or upgrading certifi: `docs/local-tls-certificate.md`. Docker hits the same issue (pip at build, ENTSO-E at runtime): git-ignored `compose.override.yaml` (copy of `compose.override.example.yaml`, auto-loaded by Compose) passes that bundle as the optional `local_ca` build secret (`PIP_CERT`, not stored in the image) and mounts it with `REQUESTS_CA_BUNDLE`. `docker compose -f compose.yaml` skips it. The pip layer cache ignores the secret, so use `--no-cache` to re-test.

## Deployment status
Local Docker validated (Windows, Linux AMD64). Public deployment deferred: Oracle Cloud lacked capacity; Vercel failed on the Python entry point (also unsuitable: no long-running worker). Approved free architecture: Streamlit Community Cloud + GitHub Actions (implemented on `feature/cloud-deployment`, not merged or active). 2026-12-08: ENTSO-E referred the licence request to the data provider, and the owner asked Red Eléctrica. Keep deployment and real-data publication disabled until it answers (`docs/cloud-deployment.md`). 24/7 operation needs a long-running worker plus persistent storage.
