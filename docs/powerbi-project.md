# Power BI project (PBIP) — portable setup

The v1.1 report lives in `powerbi/EnergyPredict_AI_v1.1/` as a Power BI Project (PBIP) with
the report in PBIR format and the semantic model in TMDL. Both are plain text, so changes
can be reviewed in git. The original `powerbi/EnergyPredict_AI.pbix` is kept unchanged as the
v1.0 reference.

```
powerbi/EnergyPredict_AI_v1.1/
├── EnergyPredict_AI.pbip                 # open this file in Power BI Desktop
├── EnergyPredict_AI.Report/              # pages and visuals (PBIR) + EnergyPredict theme
├── EnergyPredict_AI.SemanticModel/       # tables, measures, relationships (TMDL)
│   └── definition/expressions.tmdl       # ProjectRoot parameter
└── .gitignore                            # excludes .pbi/cache.abf and .pbi/localSettings.json
```

Requirements: Power BI Desktop (Windows) recent enough to open PBIP/PBIR projects
(validated with 2.160, November 2026).

## Data sources

All tables are imported from local CSV files below the project root:

| Tables | Files | Produced by |
|---|---|---|
| Predictions, Observations, RecentHistory, ServiceStatus | `data/exports/powerbi/*.csv` | the worker (`python -m energypredict.automation.service`) |
| BenchmarkOverall, BenchmarkByHorizon, BenchmarkCoverage, BenchmarkSignificance, BenchmarkSensitivity | `reports/benchmark_*.csv` | `python -m energypredict.evaluation.benchmark` (committed) |

`data/` is not versioned. Run at least one worker cycle (`--once`) before the first refresh
so that the exports exist.

## ProjectRoot parameter

Every source path is built as `ProjectRoot & "\data\exports\powerbi\<file>.csv"` (or
`"\reports\<file>.csv"`). The committed value is a neutral placeholder, `C:\EnergyPredict-AI`,
so the repository carries no user-specific paths.

To point the report at your checkout:

1. Open `EnergyPredict_AI.pbip` in Power BI Desktop.
2. **Home → Transform data → Edit parameters**, set **ProjectRoot** to the absolute path of
   the repository root, without a trailing backslash (e.g. `D:\dev\EnergyPredict-AI`).
3. Apply the changes and click **Refresh**.

Alternatively, clone or link the repository to `C:\EnergyPredict-AI` and no change is needed.

When you save from Desktop, your local path is written to
`EnergyPredict_AI.SemanticModel/definition/expressions.tmdl`. Do not commit that change:
restore it before committing with

```cmd
git checkout -- powerbi/EnergyPredict_AI_v1.1/EnergyPredict_AI.SemanticModel/definition/expressions.tmdl
```

## Privacy and repository hygiene

- No credentials are involved: the sources are local files (no gateway, no tokens, no
  connection strings). The ENTSO-E token stays in `.env` and is used by the worker only.
- No data is versioned: the imported data cache (`.pbi/cache.abf`) and per-user settings
  (`.pbi/localSettings.json`) are git-ignored. The only literal values in the model are the
  static status labels of `EstadoPredicciones` ("Evaluadas", "Pendientes").
- Before committing changes to the project, check that nothing local slipped in:

```powershell
Get-ChildItem powerbi\EnergyPredict_AI_v1.1 -Recurse -File |
  Select-String -Pattern 'Users\\|password|token|secret|Data Source=|Bearer' -List
git status --short --ignored powerbi
```

The first command should print nothing. In the second, `cache.abf` and `localSettings.json`
may appear only as ignored (`!!`).
