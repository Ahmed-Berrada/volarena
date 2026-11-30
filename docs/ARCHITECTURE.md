# Architecture and operations

The rules are in [PROTOCOL.md](PROTOCOL.md); the decisions behind them in
[DECISIONS.md](DECISIONS.md). This page describes how the system runs.

## Design constraints

1. **No server.** The live job runs on GitHub Actions in a public repository. Nothing that
   must run every hour depends on the operator's machine.
2. **Git is the database, split in two.** Code is on `main`. State (hourly statistics,
   forecasts, ledger, timestamp tokens, scores) is on the orphan branch `live`, so the state
   history is an audit trail that code changes never touch. `site/` is never committed.
3. **Backtest and live share code paths.** Both call `live.fit_view` (information set of the
   refit-grid origin) and `live.predict_view` (information set of S). The backtest-to-live gap
   is not an artefact of two implementations.
4. **Idempotence.** Every step can be rerun. A missed or duplicated run never issues a second
   forecast for a window; final scores never change.
5. **Third-party time.** Proof that a forecast preceded its window comes from RFC 3161 TSAs,
   not from Git dates.

## Components

| Module | Responsibility | Key invariant |
|---|---|---|
| `config` | Frozen constants | Changing one is an amendment |
| `windows` | Alignment, information cutoff, issuance slot | Information = rows ≤ S − 2 h. Issue only in [S − 1 h, S − 15 min) |
| `data.binance` | Archive zips (`data.binance.vision`) and live API (`data-api.binance.vision`) | Only closed bars |
| `data.hourly` | 1-min closes → `rv`, `rq`, `ret`, `n_bars`, `valid` | Never emits a partial hour |
| `data.store` | Monthly CSV per asset, upsert | A row is replaced only by a better one, or by the archive |
| `models` | `fit(hist, h)`, `predict(hist, state, h)` → total variance | `hist` is the information set, nothing else |
| `live` | `update`, `reconcile`, `issue`, `score`, `stamp`, `proofs` | One forecast per (model, asset, horizon, window); per-asset and per-model isolation |
| `ledger` | Batches, hash chain, `verify`, `verify_timing`, `late_unpushed` | Any edit to a past forecast or entry is detected |
| `timestamps` | RFC 3161 query, token, `openssl ts -verify` | Only tokens chaining to `docs/tsa/` count |
| `scoring` | Realized target, QLIKE, MSE, DM, MCS | A void window is void for every model |
| `site` | Static leaderboard and `leaderboard.json` | Ranks on common windows only |

## Schedules

| Workflow | When | What |
|---|---|---|
| `live.yml` | `8,23,38 * * * *` and `workflow_dispatch` | Checkout `main` → `code/`, `live` → `state/`; `uv sync --frozen --group tsfm`; `volarena run`; `verify`; commit; `guard-push`; one `git push`; Pages deploy if the run job succeeded |
| `ci.yml` (test) | Every push to `main` and PR | ruff, pytest |
| `ci.yml` (integrity) | Daily 06:07 UTC and on demand | Full checkout of `live`; `verify`, `verify-timing`, `verify-tsa`; watchdog (no batch for 3 h fails) |

`volarena run` = reconcile (runs in the 02 UTC hour only), update, forecast with RFC 3161
stamps, score with proof check, site. A failed step marks the run failed but does not stop
the other steps. GitHub e-mails the owner when a scheduled workflow fails; a healthchecks.io
ping is sent after each good run if `HEALTHCHECK_URL` is configured.

## Failure modes

| Failure | Effect | Detection | Response |
|---|---|---|---|
| A scheduled run is delayed or dropped | Covered by the other two runs of the hour; if all fail, no model has a forecast for that window | Watchdog, ledger gaps | None. Gaps are paired out and reported |
| Binance unreachable (HTTP 451/403) | `update` fails for that asset; stale information set; window skipped for every model after 3 stale hours | Run fails and e-mails | Full migration to Coinbase Exchange by dated amendment; never an automatic switch |
| Late or incomplete bars | Hour invalid; later runs upsert better rows; reconciliation overwrites from the archive | `n_bars` < 54, `live/reconcile.csv` | None. A window still missing data after 3 days is void |
| A model raises or returns ≤ 0 | That model has no forecast for the window | Warning in the log | Fix by amendment |
| Run too close to S | Records dropped by the clock guard; commit dropped by `guard-push` | Log, failed run | None |
| A TSA is down | The other TSA's token suffices | `verify-tsa` | If both fail before S, the forecast is `unproven` |
| Push rejected | Run fails, no rebase | Failed run | Next run reissues what is still due |
| Missing `tsfm` group | Run fails (`VOLARENA_REQUIRE_TSFM=1`) | Failed run | Fix the install |
| Tampering with `live` | `verify` / `verify-timing` fail | Live job, daily CI | Investigate from Git history |
| 60-day inactivity disables cron | Live job stops | Watchdog; check by hand weekly | Re-enable (monthly `enable` call planned, P1) |

## Sizes

- Hourly statistics: about 60,000 rows and 3 MB per asset for 2020–2026, then about 30 KB per
  month.
- Forecasts: up to 11 records per asset and due window (one per model), a few
  MB per month. Timestamp tokens: two small files per ledger entry.
- Raw archive (not committed): about 0.7 GB per asset for 2020–2026, in `VOLARENA_RAW_DIR`.

## Adding a model

A model enters only by dated amendment (PROTOCOL § 8, PREREGISTRATION § 8).

1. Implement `Model` in `src/volarena/models/` (`name`, `family`, `version`, `horizons`,
   `fit`, `predict`). A TSFM also implements `_quantiles` and pins checkpoint, revision and
   release date.
2. Add it to the look-ahead test in `tests/test_core.py`.
3. Run the backtest on BT and, for a TSFM, on PR from its release date.
4. Record the amendment: date, model ID, revision, release date.
5. Register it in `models/__init__.py`. Its live sample starts at its earliest forecast.


## Scheduling in practice (observed 2026-11-29/30)

GitHub's native schedule for `live.yml` did not fire for the first six hours after the
workflow was pushed. Then it fired once, 13 minutes late (22:51 for the :38 slot), and went
silent again. Live issuance is therefore driven by `keeper.yml`:

- A job of about 5 h 40 dispatches `live` at :08, :23 and :38, then re-dispatches itself.
  Dispatches made with GITHUB_TOKEN may start workflows; other GITHUB_TOKEN events may not.
- An hourly native cron on `keeper.yml` (:41) restarts the chain if a re-arm ever fails.
  With `cancel-in-progress: false`, it queues behind a running keeper and never interrupts it.
- The native cron on `live.yml` stays as a third trigger. Duplicate runs are harmless
  because every step is idempotent.
- Silence detection: the daily watchdog in `ci.yml`, plus the optional healthchecks.io ping
  (`HEALTHCHECK_URL` secret), which catches a silent gap within 40 minutes.
