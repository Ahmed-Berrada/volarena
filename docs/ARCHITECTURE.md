# Architecture and operations

## Design constraints

1. **No server.** The operator's laptop is not a server. Nothing that must run every hour
   depends on it. The live job runs on GitHub Actions, in a public repository, for free.
2. **The repository is the database.** It holds hourly statistics, forecasts, ledger and
   scores as text files. Every change is a commit, so the history is the audit trail.
   There is no database to back up or keep alive.
3. **Backtest and live share code paths.** Both apply `live.information_set` and the same
   `Model.fit` and `Model.predict`. The backtest-to-live gap is therefore not an artefact
   of two implementations.
4. **Idempotence.** Every step can be rerun at any time. A missed or duplicated run never
   issues a second forecast for a window or rescores one.

## Components

| Module | Responsibility | Key invariant |
|---|---|---|
| `windows` | Window alignment, information cutoff, issuance slot | Information = rows ≤ S − 2 h. Issue only in [S − 1 h, S − 5 min) |
| `data.binance` | Archive zips (history) and `data-api.binance.vision` (live) | Only closed bars. ms and µs timestamps both handled |
| `data.hourly` | 1-min closes → hourly `rv`, `rq`, `ret`, `n_bars`, `valid` | Never emits a partial hour |
| `data.store` | Monthly CSV per asset, upsert | A row is only replaced by one with more bars |
| `models` | `fit(hist, h)` → state, `predict(hist, state, h)` → total variance | `hist` is the information set, nothing else |
| `live` | `update`, `issue`, `score` | Idempotent. One forecast per (model, asset, horizon, window) |
| `ledger` | Batches, hash chain, verification | Any edit to any past forecast is detected |
| `scoring` | Realized target, QLIKE, MSE, DM, MCS | A void window is void for every model |
| `site` | Static leaderboard | Ranks on common windows only |

## Schedules

| Workflow | When | What |
|---|---|---|
| `live.yml` | Minutes 20 and 45 of every hour | `volarena run`, `verify`, commit, push, deploy Pages |
| `ci.yml` | Every push and PR | ruff, pytest, `verify`, `verify-timing` |
| `ci.yml` (watchdog) | Daily at 06:07 UTC | Fails if the last batch is more than 3 h old |

GitHub e-mails the owner of a scheduled workflow when it fails. That is the alerting
channel, and it costs nothing.

## Failure modes

| Failure | Effect | Detection | Response |
|---|---|---|---|
| A scheduled run is delayed or dropped | Covered by the second run in the hour. If both are lost, that window has no forecast for any model | Watchdog, gaps in the ledger | Nothing to do. Gaps are paired-out and reported |
| Binance API down or geo-blocked from the runner (HTTP 451/403) | `update` fails, no forecast is issued, scoring and site still run | The workflow fails and e-mails | If it is a geo-block, switch the source (see below) |
| Data arrives late or incomplete | An hour is invalid, so its windows are void | `n_bars` < 54 | Later runs upsert better rows. A window is retried for 3 days |
| A model raises or returns ≤ 0 | That model has no forecast for the window | Logged as a warning | Fix the model and record a protocol amendment |
| Push race | The push fails | The job retries a rebase and push 4 times | Rebasing changes the committer date to a later one, which is conservative |
| The 60-day inactivity rule disables cron | The live job stops | Watchdog (it runs on the same schedule mechanism, so also check by hand weekly) | Re-enable in the Actions tab. The bot's commits are activity, but verify this in S4 |
| A file is tampered with | `verify` fails | CI on push | Investigate. History is in Git |

### Changing the data source

First run `workflow_dispatch` on `live.yml` and read the `update` step. If
`data-api.binance.vision` is blocked from GitHub's US runners, there are two options. Each
one keeps every series on a single venue:

1. **Coinbase Exchange** (`api.exchange.coinbase.com`, US-based). Implement
   `data/coinbase.py` with the same `recent` signature, backfill the history from Coinbase
   too, and record a protocol amendment. BTC-USD and ETH-USD go back to 2015 or 2016, and
   SOL-USD to 2021.
2. **A self-hosted runner** outside the US. This brings the laptop back into the loop, so
   it is rejected.

## Sizes

- Hourly statistics: about 60,000 rows and 3 MB per asset for 2020–2026, then about 30 KB
  per month.
- Forecasts: about 25 records per asset per run that issues. Roughly 5 MB per month.
- Raw archive (not committed): about 0.7 GB per asset for 2020–2026, in `VOLARENA_RAW_DIR`.

## Adding a model

1. Implement `Model` in `src/volarena/models/`. Define `name`, `family`, `version`,
   `horizons`, `fit` and `predict`.
2. Add a test to `tests/test_core.py::test_models_ignore_everything_after_the_information_set`.
   It is parametrised over `baseline_models()`, so add the model there or to its own
   registry.
3. Run the backtest on BT, and on PR if it is a TSFM.
4. Add a row to PROTOCOL.md, section 8 and to PREREGISTRATION.md, section 7: date, model
   ID, checkpoint hash, release date.
5. Register it in `models/__init__.py`. The model is live from its first issued window.
