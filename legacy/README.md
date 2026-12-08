# Legacy code

Not used by the application, the worker, Docker or the tests. Kept for traceability of the project's history.

## `ree_esios/`

The first ingestion attempt, based on the Red Eléctrica de España (REE) and ESIOS APIs. It was abandoned because of 403 errors, time-granularity restrictions and incomplete data, and was replaced by the ENTSO-E Transparency Platform (`src/energypredict/ingestion/entsoe_client.py`).

| File | Former location |
|---|---|
| `ree_client.py`, `esios_client.py` | `src/energypredict/ingestion/` |
| `transform.py`, `validation.py`, `storage.py`, `historical_transform.py` | `src/energypredict/processing/` |
| `run_ingestion.py`, `historical_ingestion.py`, `inspect_*.py` | repository root |

The scripts import their sibling modules directly. Run them from the repository root, for example `python legacy/ree_esios/inspect_api.py` (`ESIOS_TOKEN` is required for the ESIOS scripts).
