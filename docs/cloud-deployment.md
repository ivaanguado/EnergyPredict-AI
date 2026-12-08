# Cloud deployment (Streamlit Community Cloud + GitHub Actions)

Zero-cost public demo with no servers to maintain:

```text
GitHub Actions (hourly)                       Streamlit Community Cloud
cloud-worker.yml                              cloud/streamlit_app.py (read-only)
  ├─ restore encrypted state  ◄─ worker-state branch (state.db.gpg)
  ├─ service --once  ◄─ ENTSO-E (token: Actions secret)
  ├─ save encrypted state     ─► worker-state branch
  └─ build public bundle      ─► published-data branch ──HTTPS──► dashboard
```

> **Status (2026-12-08): prepared, not active. Waiting for Red Eléctrica.**
> ENTSO-E referred the re-use request to the primary data owner, and the owner
> has asked Red Eléctrica for authorisation. Until it answers, the worker,
> the publication of real data and the Streamlit app stay disabled: no
> repository variables or secrets are set and `cloud-worker.yml` is not on
> `main`.

## Components

| Piece | File | Notes |
|---|---|---|
| Scheduled worker | `.github/workflows/cloud-worker.yml` | Hourly (`17 * * * *`) and manual. Runs `energypredict.automation.service --once` with the existing models and forecasting logic. |
| Models | release `models-v1.0.0` | Downloaded with `gh release download`, SHA-256 checked, cached by `actions/cache`. |
| Worker state | `worker-state` branch, `scripts/cloud/state.sh` | The SQLite database encrypted with `gpg --symmetric` (AES-256). One orphan commit, force-pushed each run, so history does not grow. |
| Public bundle | `published-data` branch | `manifest.json` + CSV tiers, one orphan commit. Built by `energypredict.publishing.bundle`. |
| Dashboard | `cloud/streamlit_app.py`, `cloud/requirements.txt` | Read-only: no models, no database, no ENTSO-E calls, no token. Reads the bundle with `energypredict.publishing.remote` and checks every file's SHA-256. |
| Snapshot push | `scripts/cloud/push_snapshot.sh`, `scripts/cloud/lib.sh` | Only pushes allowlisted files to `worker-state` or `published-data`. |

The local dashboard (`app/dashboard.py`) and Docker deployment are unchanged.

## Publication tiers

| Tier | File | Content | Published by default |
|---|---|---|---|
| `predictions` | `predictions.csv` | EnergyPredict's own forecasts (last 30 days): timestamps, method, horizon, predicted MW, an `evaluated` flag. **No actual demand.** | Yes |
| `metrics` | `metrics.csv` | MAE, RMSE, MAPE and bias (mean predicted − actual) per window (7 d, 30 d, all), method and horizon (`0` = all). Rounded. Groups with fewer than 24 distinct evaluated hours are omitted, so a single actual value cannot be read from MAE or bias. | Yes |
| `observations` | `observations.csv` | Original ENTSO-E actual total load stored by the worker. | **No.** It needs the tier to be requested **and** `ENTSOE_LICENSE_CONFIRMED=true` |

`manifest.json` records the version, model release, row counts, SHA-256 per
file, licence flag, worker status and the attribution text ("ENTSO-E
Transparency Platform", no endorsement). The dashboard ignores observations
whose manifest does not confirm the licence, and switching the tier off
deletes the old file on the next publication.

The metrics thresholds are licence hygiene, not formal anonymisation: the
underlying data is public on the Transparency Platform anyway.

## ENTSO-E / Red Eléctrica licence (blocking)

The Transparency Platform Terms of Use (clause 5, version approved on
8 November 2018) allow re-use for any purpose provided that:

- the ENTSO-E Transparency Platform is cited as the source;
- no ENTSO-E endorsement is implied;
- the rights of the primary data owner (Red Eléctrica for Spain) are not
  prejudiced. Data on ENTSO-E's "list of data available for free re-use"
  (CC BY 4.0) needs no prior agreement.

Whether actual total load (Regulation 543/2013, article 6.1.A) is on that list
has **not** been verified: the official page was not reachable and a secondary
source says it is not.

| Date | Event |
|---|---|
| 2026-12-08 | ENTSO-E answered the request: authorisation must come from the original data provider. |
| 2026-12-08 | Authorisation requested from Red Eléctrica (primary owner of the Spanish data). **Pending.** |

Until there is a written answer from Red Eléctrica:

- do not merge `feature/cloud-deployment`, set the repository variables or
  secrets, or create the Streamlit app;
- do not publish real data in any tier. The tests and checks use synthetic
  data only.

When the answer arrives, record it here with its date and scope. Then decide
what to do: if it authorises observations, enable `ENTSOE_LICENSE_CONFIRMED`.
If it only covers derived output, publish `predictions,metrics`. If it is
refused, keep the demo local, or publish only the benchmark (already in the
repository).

## Secrets and variables (Settings → Secrets and variables → Actions)

| Name | Type | Value |
|---|---|---|
| `ENTSOE_API_TOKEN` | Secret | ENTSO-E API token. Never in the repository or in Streamlit. |
| `STATE_ENCRYPTION_KEY` | Secret | Random passphrase of at least 32 characters. Generate it with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep an offline copy: if it is lost, the state cannot be decrypted, and deleting the `worker-state` branch starts from an empty database. |
| `CLOUD_WORKER_ENABLED` | Variable | `true` to run the hourly cycle. |
| `PUBLICATION_ENABLED` | Variable | `true` to publish the bundle (scheduled runs, or manual runs with *publish* ticked). |
| `PUBLICATION_TIERS` | Variable | Optional, default `predictions,metrics`. |
| `ENTSOE_LICENSE_CONFIRMED` | Variable | `true` only after the licence check above. Required for `observations`. |

Secrets are passed only to the steps that need them. GitHub masks them in
logs, and the job checks that they exist before it does any work.

## Security

| Area | Measure |
|---|---|
| Credentials | `ENTSOE_API_TOKEN` and `STATE_ENCRYPTION_KEY` are Actions secrets, passed only to the steps that need them. The write token (`github.token`) goes only to the push and state steps, via environment-based git config (`lib.sh`): `actions/checkout` runs with `persist-credentials: false`, so third-party Python packages never see it. The dashboard needs no secret except the public bundle URL. The ENTSO-E client never logs the request URL (which carries the token), and GitHub masks secrets in logs. |
| Encryption | `gpg --symmetric --cipher-algo AES256` with S2K SHA-512 and 65M iterations, under a temporary `GNUPGHOME`. The key goes through a file descriptor, never through arguments, and must be at least 32 characters. Each save is decrypted again and compared before it is pushed. |
| Permissions | Workflow default `contents: read`; only the job gets `contents: write`. No `pull_request` triggers. Schedules don't run in forks, and forks don't receive the secrets or variables. Actions are pinned to commit SHAs. |
| Public vs private | `worker-state` holds only `state.db.gpg`. `published-data` accepts only `manifest.json`, `predictions.csv` and `metrics.csv`; `observations.csv` needs the licence flag (allowlist in `push_snapshot.sh`, gate in `bundle.py`, filter in the dashboard). Worker logs contain counts and timestamps, never demand values. |
| Recovery | `state.sh restore` treats only "branch absent" as a first run. An unreachable remote, a wrong key, a corrupt file or a failed `PRAGMA integrity_check` stop the job without touching the database. `state.sh save` refuses a corrupt database, and a failed cycle skips the save step, so the last good state is kept. |
| Concurrency | `concurrency: cloud-worker` with `cancel-in-progress: false`: one cycle at a time, and a scheduled or manual run waits for the current one. Inside the runner, the service keeps its own file lock. |

All of this is enforced by `tests/test_cloud_deployment.py`: the workflow
policy, and recovery from every failure case against a local Git remote with
real `gpg`. Residual risks:

- dependencies are version-pinned but not hash-pinned;
- anyone who holds the encryption key can read the state;
- whether bot pushes count toward the 60-day schedule rule is undocumented.

## Activation checklist (after licence confirmation)

1. Merge `feature/cloud-deployment` into `main` (schedules only run from the
   default branch). The repository must stay **public** for free Actions
   minutes: an hourly ~3 min job uses ~2,200 min/month, above the 2,000
   included for private repositories.
2. Add the two secrets, then set `CLOUD_WORKER_ENABLED=true`.
3. Run *Actions → Cloud worker → Run workflow* once without *publish*. Check
   that it succeeds and that `worker-state` contains only `state.db.gpg`.
4. Set `PUBLICATION_ENABLED=true` (and `PUBLICATION_TIERS`). Run it again with
   *publish* ticked. Check `published-data`: `manifest.json`,
   `predictions.csv`, `metrics.csv`, and no `observations.csv` unless confirmed.
5. On [share.streamlit.io](https://share.streamlit.io) create an app from this
   repository: branch `main`, main file `cloud/streamlit_app.py`. Under
   *Advanced settings* choose the newest Python offered (3.12 or later) and add
   this secret:

   ```toml
   ENERGYPREDICT_PUBLICATION_URL = "https://raw.githubusercontent.com/<owner>/EnergyPredict-AI/published-data"
   ```

   Streamlit installs `cloud/requirements.txt` (next to the entry point) and
   uses `.streamlit/config.toml` for the theme.
6. Open the app URL and check freshness, the four sections and the
   attribution footer.

Try it locally first:

```cmd
set PYTHONPATH=src;.
python -m energypredict.publishing.bundle --output-dir %TEMP%\ep-public
set ENERGYPREDICT_PUBLICATION_URL=%TEMP%\ep-public
streamlit run cloud/streamlit_app.py
```

## Operation

- **Pause:** set `CLOUD_WORKER_ENABLED` or `PUBLICATION_ENABLED` to `false`
  (or disable the workflow). The dashboard keeps showing the last bundle and
  flags it as stale after 3 h.
- **Withdraw published data:** set `PUBLICATION_ENABLED=false` and delete the
  `published-data` branch. Raw URLs may stay cached for a few minutes.
- **Rotate the encryption key:** run `scripts/cloud/state.sh restore` with the
  old key, then `state.sh save` with the new one, and update the secret. Or
  delete `worker-state` to start over.
- **Failures:** see *Security → Recovery*. Re-run the workflow once the cause
  is fixed. ENTSO-E history is fetched again on each cycle.

## Limits

- GitHub cron is best effort: runs can be delayed by minutes, or skipped under
  load.
- GitHub disables schedules in public repositories after 60 days without
  repository activity. Whether bot pushes count is not documented. Re-enable
  the workflow if that happens (a commit also resets the timer).
- Streamlit Community Cloud sleeps after 12 h without visits (the first visit
  then takes a few seconds), and memory is between 690 MB and 2.7 GB (limits
  may change). The read-only app loads no models, so it stays well below that.
- `raw.githubusercontent.com` caches files for about 5 minutes. The dashboard
  caches the bundle for 10 minutes.
