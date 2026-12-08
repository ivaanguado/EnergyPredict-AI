# Power BI tooling

Reusable tools behind `powerbi/EnergyPredict_AI_v1.1/` (see `docs/powerbi-project.md`
for opening and configuring the report). Windows only; Power BI Desktop and, for
`pbi_desktop.py`, Node.js 18+ are required. Run from the repository root with
`PYTHONPATH=src;.`.

| Script | Purpose |
|---|---|
| `build_pbip.py` | Regenerates the PBIP (theme, pages, visuals, extra tables and measures) from the v1.0 PBIX and its exported TMDL model. The PBIX is only read. |
| `pbi_desktop.py` | Talks to the model open in Power BI Desktop through Microsoft's Power BI Modeling MCP server: `port`, `export-tmdl`, `refresh [--project-root]`, `dax`, `tools`. Session only; nothing is saved to disk. |
| `capture_pages.ps1` | Clicks through the report pages and saves one PNG per page (`-Crop` keeps only the canvas, as in `docs/images/powerbi_*.png`). |

## Regenerating the report

```cmd
:: 1. Open the v1.0 report and export its model
start "" "powerbi\EnergyPredict_AI.pbix"
python scripts\powerbi\pbi_desktop.py export-tmdl %TEMP%\energypredict_tmdl

:: 2. Close Power BI Desktop and rebuild the project (the output folder is recreated)
python scripts\powerbi\build_pbip.py --tmdl %TEMP%\energypredict_tmdl

:: 3. Open the PBIP, load data for this session and check the numbers
start "" "powerbi\EnergyPredict_AI_v1.1\EnergyPredict_AI.pbip"
python scripts\powerbi\pbi_desktop.py refresh --project-root .
python scripts\powerbi\pbi_desktop.py dax "EVALUATE ROW(\"MAE\", [MAE], \"Benchmark\", [Benchmark MAE hibrido])"

:: 4. Visual check (Power BI must stay in the foreground; do not use the PC meanwhile)
powershell -ExecutionPolicy Bypass -File scripts\powerbi\capture_pages.ps1 -OutDir %TEMP%\energypredict_pages
```

`capture_pages.ps1` aborts if Power BI Desktop loses the foreground, so it never captures
other windows. Still, review every image before publishing it. The default tab positions
match a maximised window with the Filters, Visualizations and Data panes expanded; pass
`-TabX`/`-TabY` if your layout differs.
