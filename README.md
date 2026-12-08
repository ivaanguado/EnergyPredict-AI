
# ⚡ EnergyPredict AI

### Intelligent Electricity Demand Forecasting & Analytics Platform

![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![Machine Learning](https://img.shields.io/badge/Machine%20Learning-Random%20Forest-F7931E)
![Pandas](https://img.shields.io/badge/Pandas-Data%20Engineering-150458?logo=pandas)
![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B?logo=streamlit&logoColor=white)
![Power BI](https://img.shields.io/badge/Power%20BI-Analytics-F2C811?logo=powerbi&logoColor=black)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite)
![Status](https://img.shields.io/badge/Status-v1.1.0-brightgreen)

---

## 📌 Project Overview

EnergyPredict AI is an end-to-end machine learning and business intelligence platform designed to forecast and analyze electricity demand in Spain using real-world energy data.

The platform integrates automated data ingestion, time series processing, feature engineering, multi-horizon forecasting, persistent storage, model evaluation and interactive analytics.

Its objective is to demonstrate how artificial intelligence and data engineering can be combined to build a practical energy intelligence system.

### Key capabilities

- Real-world electricity demand ingestion from the ENTSO-E Transparency Platform.
- Automated data validation, transformation and quality monitoring.
- Multi-horizon electricity demand forecasting from 1 to 6 hours ahead.
- Three forecasting strategies based on Random Forest models.
- Automatic prediction storage and evaluation.
- Autonomous background service with fault tolerance.
- Dark, responsive Streamlit dashboard with forecasting, model comparison, production performance, out-of-sample benchmark and service status views.
- Automated CSV exports for Power BI.
- Business intelligence reports for demand analysis and operational monitoring.

---

## 🏗️ System Architecture

```mermaid
flowchart TD
    A["ENTSO-E Transparency Platform"] --> B["API Data Ingestion"]
    B --> C["Data Validation and Processing"]
    C --> D["Hourly Demand History"]
    D --> E["Feature Engineering"]

    E --> F["Recursive Forecasting"]
    E --> G["Direct Forecasting"]
    E --> H["Hybrid Forecasting"]

    F --> I["Prediction Storage"]
    G --> I
    H --> I

    D --> J["Observed Demand"]
    J --> K["Automatic Evaluation"]
    I --> K

    I --> L[("SQLite Database")]
    J --> L
    K --> L
    D --> L

    L --> M["Streamlit Dashboard"]
    L --> N["Automated CSV Export"]
    N --> O["Power BI Analytics"]

    P["Autonomous Python Service"] -.-> B
    P -.-> K
    P -.-> N

    classDef source fill:#193245,stroke:#58A6FF,color:#ffffff
    classDef model fill:#30274A,stroke:#A78BFA,color:#ffffff
    classDef output fill:#253A24,stroke:#B4F75A,color:#ffffff

    class A,B,C,D,E,J source
    class F,G,H model
    class M,N,O output
```

The autonomous service coordinates the ingestion, forecasting, evaluation, storage and export processes independently of the Streamlit interface.

---

## ⚙️ Data Engineering Pipeline

### Data source

The operational data source is the [ENTSO-E Transparency Platform](https://transparency.entsoe.eu/), which provides electricity system data across European countries.

The project focuses on actual electricity demand in Spain.

### Data processing

The ingestion pipeline processes electricity demand observations through several stages:

1. Retrieve XML data from the ENTSO-E API.
2. Parse time series observations and timestamps.
3. Validate timestamps, demand values and duplicate records.
4. Identify missing observations.
5. Apply controlled interpolation to eligible gaps.
6. Discard incomplete final hourly observations.
7. Aggregate quarter-hourly observations into hourly demand.
8. Preserve data quality indicators.
9. Store processed observations in SQLite.

All internal timestamps are handled in UTC. The Streamlit interface converts timestamps to the Europe/Madrid time zone for presentation.

Interpolated observations are identified explicitly and excluded from the actual demand values used for automatic prediction evaluation.

---

## 🧠 Machine Learning

EnergyPredict AI uses Random Forest regression models trained on historical electricity demand data from 2024.

The forecasting pipeline combines temporal features and historical demand information to estimate future electricity demand.

### Forecasting strategies

| Strategy | Description |
|---|---|
| Recursive | Generates sequential forecasts, using previous predictions as inputs for subsequent forecasting steps. |
| Direct | Uses independent models trained for specific forecasting horizons. |
| Hybrid | Combines recursive and direct forecasts according to the forecasting step. |

The platform supports user-facing forecasting horizons of up to six hours.

The available horizon is dynamically adjusted according to the age of the latest ENTSO-E observation and the supported forecasting steps of each method.

### Model evaluation

Predictions are stored and evaluated automatically once the corresponding actual demand becomes available.

The evaluation system calculates:

- Mean Absolute Error (MAE).
- Root Mean Squared Error (RMSE).
- Mean Absolute Percentage Error (MAPE).
- Mean prediction bias.
- Performance by forecasting method.
- Performance by forecasting horizon.

### Preliminary operational results

The following results correspond to an initial operational evaluation containing 21 evaluated predictions.

| Method | Evaluated predictions | MAE (MW) | RMSE (MW) | MAPE |
|---|---:|---:|---:|---:|
| Recursive | 9 | 1,759.01 | 1,988.22 | 5.01% |
| Direct | 6 | 2,558.20 | 2,660.84 | 7.16% |
| Hybrid | 6 | 2,552.05 | 2,655.96 | 7.14% |
| **Overall** | **21** | **2,213.93** | **2,394.27** | **6.23%** |

> These results represent an initial operational snapshot, not a definitive model benchmark. The sample size is limited, and forecasting methods may have different evaluation counts and horizons. A fair comparison requires matched forecasting conditions and a larger evaluation dataset.

Performance metrics continue to evolve as new predictions are generated and evaluated.

### Out-of-sample benchmark (2025)

A rolling-origin backtest compares the three forecasting strategies against two naive baselines under identical conditions:

- **No leakage:** the published models (trained on 2024 data) are not refitted, and every test target belongs to 2025. Each forecast only uses demand observed up to its origin. A test rebuilds every input window from data truncated at the origin and checks that it is identical.
- **Same conditions:** all five methods are scored on the same 5,939 hourly origins × 6 horizons (35,634 forecasts each).
- **Baselines:** daily persistence `ŷ(t+h) = y(t+h−24)` and weekly persistence `ŷ(t+h) = y(t+h−168)`.
- **Gaps:** ENTSO-E 2025 data has scattered missing hours. Gaps of up to 2 h are interpolated as model inputs only: they are never scored, and an origin is rejected if its own hour is interpolated, because that interpolation uses the next observation. Coverage is 67.8% of candidate origins with this filling and 44.6% without it. Without filling, the sample is heavily biased: May, September and October almost disappear. The method ranking is the same in both variants (hybrid skill +43.2% vs +41.9%).
- **Significance:** Diebold-Mariano test with a one-week Newey-West bandwidth on the real time grid, plus a daily-means robustness check, using a Bonferroni correction across the 18 tests.

| Method | MAE (MW) | RMSE (MW) | MAPE | Skill vs weekly persistence |
|---|---:|---:|---:|---:|
| Hybrid | 806 | 1,167 | 2.91% | +43.2% |
| Direct | 817 | 1,178 | 2.95% | +42.5% |
| Recursive | 851 | 1,246 | 3.07% | +40.0% |
| Weekly persistence | 1,419 | 2,005 | 5.15% | — |
| Daily persistence | 1,801 | 2,680 | 6.64% | −26.9% |

All three models beat weekly persistence at every horizon. All 18 model-horizon pairs are significant in both versions of the test (largest p-value 7.3·10⁻⁵, below the 0.0028 Bonferroni threshold). The MAE of the direct and hybrid models grows from about 400 MW at +1 h to about 1,000 MW at +6 h.

The full report is self-contained and works offline. It includes charts, a table for each horizon, coverage and sensitivity analysis, and a methodology section: [`reports/model_benchmark.html`](reports/model_benchmark.html). To regenerate it (requires `ENTSOE_API_TOKEN` and the models; no training):

```cmd
python -m energypredict.evaluation.benchmark --start 2025-01-01 --end 2026-01-01
```

---

## 🖥️ Streamlit Application

The dashboard (v1.1.0) uses a dark, SaaS-style design system (`app/ui/`): KPI cards, interactive Plotly charts, top navigation and a responsive layout for desktop and mobile. Every view shows whether real ENTSO-E data is up to date (publication delay, loaded and interpolated hours) and the state of the autonomous service. The interface is in Spanish; times are shown in Europe/Madrid.

### Electricity Demand Forecasting

- Forecasting method, horizon and history window in a single control panel.
- Horizon limited automatically by the freshness of ENTSO-E data.
- Observed vs. predicted demand chart and detailed hourly results.
- Warnings when the displayed forecast no longer matches the settings or the latest data.

![Streamlit Forecasting Dashboard](docs/images/streamlit_prediction.png)

### Model Comparison

Compare recursive, direct and hybrid forecasting strategies using the same input observations and target horizon, including the maximum spread between methods.

![Streamlit Model Comparison](docs/images/streamlit_comparison.png)

### Model Performance

Monitor registered, evaluated and pending predictions, MAE/RMSE/MAPE, accuracy per method and the full prediction history, with filters by method, horizon and period.

![Streamlit Model Performance](docs/images/streamlit_performance.png)

### Out-of-sample Benchmark

Displays the benchmark results from `reports/benchmark_*.csv`: overall and per-horizon errors against the naive baselines, skill, coverage, Diebold-Mariano significance and gap-filling sensitivity. If the CSV files are missing, the view explains how to regenerate them instead of showing placeholder data.

![Streamlit Benchmark](docs/images/streamlit_benchmark.png)

### Service Status

Live view (refreshed every 15 s) of the worker state, heartbeat, last cycle results, stored ENTSO-E history and the Power BI CSV exports.

---

## 🤖 Autonomous Service

The project includes an independent Python service that continuously manages the operational forecasting pipeline.

By default, the service executes a cycle every five minutes.

### Service responsibilities

- Retrieve updated electricity demand observations.
- Store the latest processed historical data.
- Evaluate previously generated predictions.
- Generate new multi-horizon forecasts.
- Prevent duplicate automatic predictions.
- Persist operational status.
- Export updated datasets for Power BI.

### Reliability mechanisms

- Automatic retries for temporary API failures.
- Request timeouts and controlled error handling.
- Exclusive process locking.
- Heartbeat-based service monitoring.
- Graceful shutdown.
- Persistent operational state in SQLite.
- Export failure isolation.

The autonomous service can operate without an active Streamlit browser session, provided that its Python process remains running.

---

## 📊 Power BI Analytics

EnergyPredict AI includes an interactive Power BI report with six pages that share the visual identity of the web dashboard (dark theme, one colour per forecasting strategy). It is stored as a Power BI Project (PBIP/PBIR + TMDL) in `powerbi/EnergyPredict_AI_v1.1/`, so every page, visual and measure is plain text under version control. The v1.0 report (`powerbi/EnergyPredict_AI.pbix`) is kept unchanged as a reference.

### 1. Predicción

Overview of the live forecasting service.

- Latest observed demand, total and evaluated predictions, MAPE and history quality.
- Hourly observed demand for Spain (ENTSO-E).
- MAPE by forecasting strategy and predictions by origin (automatic / manual).
- Date range filter.

![Predicción](docs/images/powerbi_prediction.png)

### 2. Comparativa

Actual demand against the three forecasting strategies.

- Actual demand vs recursive, direct and hybrid forecasts per target hour.
- MAE by horizon and strategy.
- MAPE matrix by strategy and horizon.
- Horizon and date filters.

![Comparativa](docs/images/powerbi_comparison.png)

### 3. Rendimiento

Accuracy of the evaluated live predictions.

- MAE, RMSE, MAPE, mean bias and number of evaluated predictions.
- MAE by strategy and MAPE by horizon.
- Summary table per strategy, including the maximum absolute error.
- Strategy, horizon and origin filters.

![Rendimiento](docs/images/powerbi_performance.png)

### 4. Benchmark

Leakage-free 2025 out-of-sample evaluation (`reports/benchmark_*.csv`).

- Hybrid MAE, skill vs weekly persistence, hybrid MAPE, origin coverage and evaluated origins.
- Overall MAE by method, including the daily and weekly persistence baselines.
- MAE by horizon.
- Diebold-Mariano tests (Bartlett 168 h, Bonferroni) and gap-filling sensitivity.

![Benchmark](docs/images/powerbi_benchmark.png)

### 5. Demanda

Exploratory analysis of electricity demand patterns.

- Average, maximum, minimum and latest observed demand.
- Average hourly profile and weekday vs weekend comparison.
- Day-of-week × hour-of-day heatmap.

![Demanda](docs/images/powerbi_demand.png)

### 6. Servicio

Operational monitoring of the autonomous forecasting worker.

- Service status, executed cycles, last cycle duration and history quality.
- Real vs interpolated records and evaluated vs pending predictions.
- Last successful execution, update frequency, processed observations, duplicates avoided and last-cycle predictions and evaluations.

![Servicio](docs/images/powerbi_service.png)

The report imports the CSV files exported by the worker (`data/exports/powerbi/`) and the benchmark CSVs (`reports/`). All source paths are relative to a single `ProjectRoot` parameter, so the project is portable and carries no user-specific paths or credentials; see [docs/powerbi-project.md](docs/powerbi-project.md). Report data reflects the latest Power BI refresh.

---

## 🗄️ Data Storage

SQLite provides persistent storage for the operational application.

| Table | Purpose |
|---|---|
| `predictions` | Forecasts, forecasting methods, horizons and evaluation results. |
| `observations` | Accumulated actual electricity demand observations. |
| `recent_history` | Latest processed hourly demand history, including interpolation indicators. |
| `service_status` | Operational state and statistics of the autonomous service. |

The database is initialized automatically by the application.

### Power BI exports

The export pipeline generates four analytical datasets:

```text
data/exports/powerbi/
├── predictions.csv
├── observations.csv
├── recent_history.csv
└── service_status.csv
```

These datasets provide an integration layer between the Python application and Power BI.

---

## 🛠️ Technology Stack

| Area | Technologies |
|---|---|
| Programming | Python |
| Data engineering | Pandas, NumPy, Requests, XML processing |
| Machine learning | Scikit-learn, Random Forest |
| Model persistence | Joblib |
| Data visualization | Plotly, Matplotlib, Seaborn |
| Web application | Streamlit, CSS |
| Database | SQLite |
| Automation | Python, Logging, FileLock |
| Business intelligence | Power BI, Power Query, DAX |
| Testing | Unittest |
| Version control | Git, GitHub |
| External data | ENTSO-E Transparency Platform |
| Containerization | Docker, Docker Compose |

---

## 📁 Repository Structure

```text
EnergyPredict-AI/
│
├── app/
│   ├── dashboard.py              # entry point: state, navigation, header
│   ├── styles/
│   │   └── main.css              # dark theme and responsive layout
│   ├── ui/                       # design system: theme, components
│   └── views/
│       ├── prediction.py
│       ├── comparison.py
│       ├── performance.py
│       ├── benchmark.py
│       ├── service.py
│       └── auto_update.py        # sidebar service monitor (auto-refresh)
│
├── src/
│   └── energypredict/
│       ├── automation/
│       ├── evaluation/
│       ├── exporting/
│       ├── features/
│       ├── ingestion/
│       ├── prediction/
│       ├── processing/
│       ├── storage/
│       └── training/
│
├── powerbi/
│   ├── EnergyPredict_AI_v1.1/        # v1.1 report as PBIP (PBIR + TMDL)
│   ├── EnergyPredict_AI.pbix         # v1.0 report (reference)
│   └── EnergyPredict_Theme.json
│
├── tests/
│   ├── synthetic.py              # offline fixtures (synthetic data, small models)
│   ├── test_benchmark.py
│   ├── test_entsoe_client.py
│   ├── test_forecast_consistency.py
│   └── test_metrics.py
│
├── reports/                      # out-of-sample benchmark (HTML + CSV)
├── scripts/                      # offline ENTSO-E experiments
│   └── powerbi/                  # PBIP generator, Desktop/MCP helper, page capture
├── legacy/                       # abandoned REE / ESIOS ingestion
├── .github/workflows/            # ci.yml, cloud-worker.yml (scheduled demo worker)
├── cloud/                        # read-only Streamlit Community Cloud dashboard
├── docs/
│   ├── images/
│   ├── cloud-deployment.md       # public demo: Actions worker + Streamlit Cloud
│   └── local-tls-certificate.md  # SSL behind antivirus HTTPS inspection (venv + Docker)
│
├── predict.py
├── pyproject.toml
├── requirements.txt
├── requirements-prod.txt
├── CHANGELOG.md
├── .gitignore
└── README.md
```

Runtime databases, exported datasets, environment variables and trained model artifacts are maintained separately from the version-controlled source code.

---

## 🚀 Installation and Configuration

### Prerequisites

- Python 3.14, as used in the development environment.
- Git.
- An ENTSO-E API access token.
- Compatible trained model artifacts.
- Power BI Desktop for the business intelligence reports.

### 1. Clone the repository

```bash
git clone https://github.com/ivaanguado/EnergyPredict-AI.git
cd EnergyPredict-AI
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate the environment on Windows CMD:

```cmd
.venv\Scripts\activate
```

### 3. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Configure API access

Create a `.env` file in the project root:

```env
ENTSOE_API_TOKEN=your_api_token_here
```

Never commit the API token or the `.env` file to version control.

> **SSL errors on Windows?** Antivirus HTTPS inspection (for example Norton Web/Mail Shield) makes every ENTSO-E request fail certificate verification, and the service only logs `Error durante el ciclo: RuntimeError`. See [docs/local-tls-certificate.md](docs/local-tls-certificate.md) to trust the antivirus root inside the project's virtual environment, keeping verification enabled, and to regenerate it after recreating `.venv` or upgrading `certifi`.

### 5. Install the package (recommended)

```cmd
pip install -e . --no-deps
```

This makes `energypredict` importable from anywhere and adds the `energypredict-service` and `energypredict-benchmark` commands. The manual `PYTHONPATH` setup below remains valid.

Runtime files (`.env`, `data/`, `models/`, `reports/`) are resolved from the repository root in a source checkout, editable install or Docker. With a regular (non-editable) installation they are resolved from the current working directory, or from `ENERGYPREDICT_HOME` if that variable is set.

### 5b. Configure the Python source path

On Windows CMD:

```cmd
set PYTHONPATH=src
```

This configuration must be applied in each new terminal session used to run the command-line application.


### 6. Prepare trained models

Pre-trained Random Forest models are available through the official GitHub Releases.

**[Download EnergyPredict AI Models v1.0.0](https://github.com/ivaanguado/EnergyPredict-AI/releases/download/models-v1.0.0/EnergyPredict_Models_v1.zip)**

The archive includes seven trained models and has a compressed size of approximately 60 MiB.

Download and extract the ZIP archive into the repository root, preserving the following directory structure:

```text
models/
├── random_forest_v1.joblib
└── direct_final/
    ├── random_forest_h1.joblib
    ├── random_forest_h2.joblib
    ├── random_forest_h3.joblib
    ├── random_forest_h4.joblib
    ├── random_forest_h5.joblib
    └── random_forest_h6.joblib
```

Alternatively, download and extract the models using Windows CMD:

```cmd
curl.exe -fL "https://github.com/ivaanguado/EnergyPredict-AI/releases/download/models-v1.0.0/EnergyPredict_Models_v1.zip" -o EnergyPredict_Models_v1.zip
python -m zipfile -t EnergyPredict_Models_v1.zip
python -m zipfile -e EnergyPredict_Models_v1.zip .
del EnergyPredict_Models_v1.zip
```

The models were trained using Spanish electricity demand data from 2024.

No additional model training is required to run the forecasting application.

---

## ▶️ Running the Application

### Start the autonomous service

```bash
python -m energypredict.automation.service
```

Execute a single operational cycle:

```bash
python -m energypredict.automation.service --once
```

Execute with a custom interval, expressed in seconds:

```bash
python -m energypredict.automation.service --interval 300
```


### Start the Streamlit dashboard

In a separate terminal, activate the virtual environment and configure the Python source path before launching the application:

```cmd
.venv\Scripts\activate
set PYTHONPATH=src
python -m streamlit run app/dashboard.py
```

Open the application in your browser:

[http://localhost:8501](http://localhost:8501)

### Run command-line predictions

```bash
python predict.py --method recursive
```

```bash
python predict.py --method direct
```

```bash
python predict.py --method hybrid
```

### Generate Power BI datasets manually

```bash
python -m energypredict.exporting.powerbi_exporter
```

### Open the Power BI report

1. Generate the required CSV datasets (run at least one worker cycle).
2. Open `powerbi/EnergyPredict_AI_v1.1/EnergyPredict_AI.pbip` in Power BI Desktop.
3. Set the `ProjectRoot` parameter to your repository path (**Transform data → Edit parameters**); see [docs/powerbi-project.md](docs/powerbi-project.md).
4. Refresh the report.

---


## 🐳 Docker Deployment

EnergyPredict AI supports containerized execution using Docker and Docker Compose.

### Container architecture

- **Initialize:** prepares the SQLite database before starting the application.
- **Dashboard:** runs the interactive Streamlit application.
- **Worker:** executes the autonomous forecasting and evaluation service.
- **Persistent volume:** stores SQLite data and Power BI exports across container restarts and recreations.
- **Read-only model mount:** provides access to the pre-trained Random Forest models.
- **Benchmark results:** the image includes only the aggregate `reports/benchmark_*.csv` files used by the dashboard; the HTML report, data, models and secrets are excluded by `.dockerignore`.

### Prerequisites

- Docker and Docker Compose.
- Pre-trained models extracted into the `models/` directory.
- A configured `.env` file containing the ENTSO-E API token.

### Start the platform

```bash
docker compose up -d --build
```

> **Antivirus HTTPS inspection?** If the build fails at `pip install` with `CERTIFICATE_VERIFY_FAILED` (for example with Norton Web/Mail Shield), copy `compose.override.example.yaml` to `compose.override.yaml`, which is ignored by git. Compose then passes the local CA bundle to pip as an optional build secret and to the containers at runtime, with verification still enabled. See [docs/local-tls-certificate.md](docs/local-tls-certificate.md#4-docker-optional).

Open the dashboard at:

[http://localhost:8501](http://localhost:8501)

### Monitor container status

```bash
docker compose ps -a
```

### Monitor the autonomous service

```bash
docker compose logs -f worker
```

### Run automated tests

```bash
docker compose exec dashboard python -m unittest discover -s tests -v
```

### Stop the platform

```bash
docker compose down
```

The persistent volume preserves the database when containers are removed and recreated.

> Avoid using `docker compose down -v` unless you intentionally want to delete the stored operational data.

### Cross-platform validation

The application has been successfully tested on Windows and Linux (AMD64) using Docker.

The v1.0.0 suite (13 tests) passed in both environments. The v1.1.0 suite has 30 tests (27 offline plus 3 opt-in live ENTSO-E tests); all 30 pass on Windows, the offline suite also passes inside the Docker container (Docker Desktop, WSL 2) and in GitHub Actions on Linux. Container recreation and database persistence have also been validated.

---


## ☁️ Public Cloud Demo (prepared)

A zero-cost public demo is prepared but **not active** while authorisation to re-use the data is pending from Red Eléctrica: an hourly GitHub Actions workflow runs the worker with the published models, keeps the SQLite state encrypted in a `worker-state` branch and publishes a bundle with separate tiers (own predictions, aggregated metrics and, only after the ENTSO-E licence is confirmed, original observations). A read-only Streamlit Community Cloud app (`cloud/streamlit_app.py`) displays it without models, database or API token. Setup, secrets, licence status and activation checklist: [docs/cloud-deployment.md](docs/cloud-deployment.md).

---

## 🧪 Testing and Validation

The project includes automated tests for:

- API request handling.
- Retry mechanisms.
- Temporary server failures.
- Request timeouts.
- API token protection.
- Forecast consistency.
- Evaluation metric calculations.
- Benchmark fidelity: the vectorised forecasters match the production ones.
- Absence of data leakage: perturbing data after a forecast origin leaves the forecast unchanged.

### Running the automated tests

Run the test suite locally:

```bash
python -m unittest discover -s tests -v
```

Alternatively, run the tests inside the Docker environment:

```bash
docker compose exec dashboard python -m unittest discover -s tests -v
```

The default suite is fully offline: it uses synthetic demand data and small models trained on the fly, so it needs no network, API token or published models. GitHub Actions runs Ruff and the offline suite on every push and pull request, and also builds the Docker image.

Live tests against ENTSO-E and the published models are opt-in:

```cmd
set ENERGYPREDICT_LIVE_TESTS=1
python -m unittest discover -s tests -v
```

### Linting

[Ruff](https://docs.astral.sh/ruff/) is configured in `pyproject.toml` and runs in CI:

```cmd
ruff check .
ruff format --check app
```

### End-to-End Integration Validation

The project has also been manually validated through an end-to-end integration test covering data ingestion, prediction generation, SQLite persistence, automated CSV exports and Power BI refresh operations.

### Clean Installation Validation

The project has been successfully rebuilt from a fresh GitHub clone using the published pre-trained model artifacts and Docker Compose.

Validation completed on December 5, 2026:

- Successful repository cloning.
- Successful download and integrity verification of the seven pre-trained models.
- Successful Docker image build without cache.
- Independent SQLite database initialization.
- Successful ENTSO-E API integration.
- Successful recursive, direct and hybrid forecasting.
- Automatic Power BI dataset exports.
- Persistent storage validated across container recreations.
- All 13 automated tests of the v1.0.0 suite passed.

### Validation Results

| Validation | Result |
|---|---|
| Windows development environment | ✅ Passed |
| Windows production environment | ✅ Passed |
| Linux Docker environment (AMD64) | ✅ Passed |
| Clean installation from GitHub | ✅ Passed |
| Automated test suite | ✅ 30/30 passed (v1.1.0, including live ENTSO-E tests); 13/13 in v1.0.0 |
| Database persistence | ✅ Passed |
| Power BI integration | ✅ Passed |

These results demonstrate that EnergyPredict AI can be installed and executed independently of the original development environment, provided that valid ENTSO-E API credentials are available.

---


## ⚠️ Current Limitations

- Forecast availability depends on the freshness of ENTSO-E observations.
- Models are trained on historical electricity demand data and may be affected by changing demand patterns.
- Operational evaluation samples are still limited.
- The current forecasting pipeline does not incorporate external weather forecasts.
- Power BI requires a data refresh to display updated CSV contents.
- Continuous service operation requires an active execution environment.
- Public cloud deployment is prepared (Streamlit Community Cloud + GitHub Actions) but not active: ENTSO-E referred the re-use request to the data provider, and authorisation has been requested from Red Eléctrica (pending); see [docs/cloud-deployment.md](docs/cloud-deployment.md). Local Docker deployment is fully supported.

---

## 🔮 Future Improvements

Potential extensions include:

- Weather-aware electricity demand forecasting.
- Additional machine learning and deep learning models.
- Automated model retraining.
- Model drift detection.
- Prediction uncertainty intervals.
- Cloud deployment and continuous service execution.
- Extended historical backtesting.
- Multi-country electricity demand forecasting.
- Fully reproducible model training pipeline.

---

## 🎯 Project Objectives and Skills

EnergyPredict AI was developed as a portfolio project to demonstrate practical skills across the complete data and machine learning lifecycle.

The project combines:

- Data engineering and ETL pipelines.
- REST API integration.
- Time series analysis.
- Feature engineering.
- Machine learning development.
- Forecasting strategy evaluation.
- Database design.
- Operational automation.
- Interactive application development.
- Business intelligence and analytical reporting.
- Software testing and version control.

---

## 👨‍💻 Author

**Iván Aguado Fraile**

Software Development | Artificial Intelligence | Big Data

[GitHub](https://github.com/ivaanguado)

---

*EnergyPredict AI — From raw electricity data to actionable energy intelligence.*
