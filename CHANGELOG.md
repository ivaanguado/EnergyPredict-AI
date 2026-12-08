# Changelog

All notable changes to EnergyPredict AI are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Cloud deployment prepared, inactive until enabled by repository variables:
  hourly GitHub Actions worker (`cloud-worker.yml`) with SHA-256-checked models
  and GPG-encrypted SQLite state, and a read-only Streamlit Community Cloud
  dashboard (`cloud/streamlit_app.py`) without models, database or token.
- `energypredict.publishing`: public bundle with separate tiers (own
  predictions without actual values, aggregated metrics with a minimum of 24
  distinct hours per group, and licence-gated ENTSO-E observations), a
  manifest with checksums and attribution, and a verified remote reader.
- Hardened cloud worker: encrypted state handled by `scripts/cloud/state.sh`
  (integrity checks; failures never overwrite state), file allowlist for the
  pushed branches, secrets limited to the steps that need them, actions pinned
  to SHAs, a single concurrent run; enforced by `tests/test_cloud_deployment.py`.
- `docs/cloud-deployment.md`: architecture, secrets, ENTSO-E licence status,
  activation checklist and operation.

## [1.1.0] - 2026-12-08

Models, forecasting logic and data pipeline are unchanged from v1.0.0; the
published models (`models-v1.0.0`) remain valid.

### Added

- Leakage-free rolling-origin benchmark (`energypredict.evaluation.benchmark`,
  console script `energypredict-benchmark`) against daily and weekly
  persistence, with Diebold-Mariano tests, coverage and gap-filling
  sensitivity. Results in `reports/` (2025: hybrid MAE 806 MW, +43.2% skill vs
  weekly persistence, 18/18 model-horizon pairs significant).
- Dashboard **Benchmark** view built from `reports/benchmark_*.csv`.
- Dashboard **Service** view: worker state, heartbeat, last cycle results,
  stored ENTSO-E history and Power BI exports (auto-refresh every 15 s).
- Real-data availability indicators (ENTSO-E delay, loaded and interpolated
  hours) and service status in the header and sidebar.
- Offline test suite with synthetic fixtures; live ENTSO-E tests are opt-in via
  `ENERGYPREDICT_LIVE_TESTS=1`.
- GitHub Actions CI: Ruff, offline tests and Docker image build.
- `pyproject.toml` packaging (`pip install -e . --no-deps`) with a single
  version source (`energypredict.__version__`).
- `docs/local-tls-certificate.md`: how to trust an antivirus HTTPS-inspection
  root inside the virtual environment, keeping SSL verification enabled.
- Optional `local_ca` Docker build secret (pip trusts a local CA bundle while
  installing; not stored in the image) and `compose.override.example.yaml`, a
  git-ignored local override that supplies the bundle at build and run time
  behind antivirus HTTPS inspection. Builds without it are unchanged.
- Power BI report v1.1 as a Power BI Project (`powerbi/EnergyPredict_AI_v1.1/`,
  PBIR + TMDL): six pages (Predicción, Comparativa, Rendimiento, Benchmark,
  Demanda, Servicio) with the dashboard's visual identity, a new Benchmark page
  fed by `reports/benchmark_*.csv` and a portable `ProjectRoot` parameter
  (`docs/powerbi-project.md`). The v1.0 PBIX is kept unchanged.
- `scripts/powerbi/`: PBIP generator, Power BI Desktop helper built on
  Microsoft's Power BI Modeling MCP server, and page capture for visual checks.

### Changed

- Complete dashboard redesign: dark SaaS-style design system (`app/ui/`), KPI
  cards, restyled interactive charts, top navigation, forecasting controls in
  the main panel and a responsive layout for desktop and mobile.
- Prediction logic moved from `app/dashboard.py` to `app/views/prediction.py`;
  behaviour is unchanged.
- Docker image now includes the aggregate benchmark CSVs (not the HTML report).
- Runtime paths resolved through `energypredict.paths`
  (`ENERGYPREDICT_HOME`, source checkout/Docker, working directory).
- Abandoned REE/ESIOS code moved to `legacy/ree_esios/`; offline experiments
  to `scripts/`.
- Code base formatted and linted with Ruff (import order, whitespace, unused
  imports); no functional changes.

### Fixed

- Dashboard footer showed a hard-coded "Versión 2.1"; it now reads the package
  version.
- Pending predictions displayed `None` in the performance history table.

## [1.0.0] - 2026-12-05

First stable release: ENTSO-E ingestion, recursive/direct/hybrid Random Forest
forecasting (1-6 h), SQLite storage, autonomous worker, Streamlit dashboard,
Power BI exports and Docker Compose deployment. Models published as
`models-v1.0.0`.

[1.1.0]: https://github.com/ivaanguado/EnergyPredict-AI/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/ivaanguado/EnergyPredict-AI/releases/tag/v1.0.0
