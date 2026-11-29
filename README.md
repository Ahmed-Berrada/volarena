# VolArena

**A live, tamper-evident benchmark of realized-volatility forecasts.** Econometric models
(HAR, GARCH) and time-series foundation models forecast the realized variance of BTC, ETH
and SOL over the next hour, day and week. Every forecast is committed to this repository
before its window opens and scored after it closes. Nobody, including the author, can tune a
forecast to an outcome that does not exist yet.

- **Protocol**: [docs/PROTOCOL.md](docs/PROTOCOL.md). It defines what is measured, the
  information rule, the ledger and the statistics.
- **Pre-registration**: [docs/PREREGISTRATION.md](docs/PREREGISTRATION.md). It fixes the
  hypotheses, samples, tests and power before any outcome exists.
- **Architecture and operations**: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **Preliminary results** (exploratory, before the live start): [docs/results-preliminary.md](docs/results-preliminary.md)
- **Study plan and its review** (in French): [docs/plan-review.fr.md](docs/plan-review.fr.md).

## Why a live benchmark

Backtests of foundation models have a problem that econometric backtests do not have:
the model may have seen the test period during pretraining, either directly or through
correlated series (see arXiv 2510.13654). A forecast that is published before its outcome
exists cannot be contaminated. VolArena measures how much a standard backtest overstates
each model's accuracy, by comparing that backtest with the same model's live record.

## How it works

```
 every 30 min (GitHub Actions)
 ┌──────────────────────────────────────────────────────────────────────────┐
 │ update    Binance 1-min bars ─► hourly RV / RQ / return ─► data/hourly/  │
 │ forecast  each model × asset × due window ─► live/forecasts/*.jsonl      │
 │           batch hash chained into live/ledger.jsonl                      │
 │ score     closed windows ─► realized RV ─► QLIKE, MSE ─► live/scores.csv │
 │ site      leaderboard ─► site/ (GitHub Pages)                            │
 │ commit + push  (must land before the window opens)                       │
 └──────────────────────────────────────────────────────────────────────────┘
 CI on every push: tests, `volarena verify` (hash chain), `volarena verify-timing`.
 Daily watchdog: fails (and e-mails) if no forecast was issued in the last 3 hours.
```

## Quick start

```bash
uv sync                                   # Python 3.12, locked dependencies
uv run pytest -q                          # protocol tests (look-ahead, ledger, scoring)

# History: about 2 GB of archives are cached in VOLARENA_RAW_DIR, never committed
VOLARENA_RAW_DIR=/srv/backups/volarena/raw uv run volarena backfill --start 2020-01 --end 2026-10

# Backtest under the live information rule
uv run volarena backtest --asset BTC --horizon 1d --start 2021-01-01 --end 2025-12-31 \
    --baselines-only --out results/bt_BTC_1d.csv

# One live cycle by hand (the scheduled job runs exactly this)
uv run volarena run
uv run volarena verify
```

## Models

| Family | Models |
|---|---|
| Naive | random walk, EWMA |
| Econometric | HAR, Log-HAR, Log-HAR with hour-of-day seasonality (1h), HARQ, GARCH(1,1), GJR-GARCH |
| ML | LightGBM on HAR features *(planned)* |
| TSFM zero-shot | Chronos-2, TimesFM 2.5, Moirai 2, TTM *(planned, protocol amendment)* |
| TSFM fine-tuned | the two best zero-shot TSFMs, LoRA on 2020–2025 *(planned)* |

The exact specifications are in [PREREGISTRATION.md, section 3](docs/PREREGISTRATION.md#3-models-frozen-specifications).

## Repository layout

```
src/volarena/
  config.py       frozen protocol constants
  windows.py      window alignment, information cutoff, issuance slot
  data/           Binance archive and API, hourly RV construction, CSV store
  models/         model interface, baselines (TSFMs in models/tsfm.py)
  live.py         update / issue / score: the scheduled job
  backtest.py     backtest under the live information rule
  ledger.py       hash-chained forecast ledger, timing verification
  scoring.py      realized targets, QLIKE / MSE, Diebold–Mariano, MCS
  site.py         static leaderboard
data/hourly/<ASSET>/<YYYY-MM>.csv   derived hourly statistics (no prices)
live/                                forecasts, ledger, scores
site/                                generated leaderboard
```

## Data terms

Only derived statistics, forecasts and scores are published. No exchange price data is
redistributed. See [PROTOCOL.md, section 9](docs/PROTOCOL.md#9-data-terms).

## License

MIT for the code. The forecasts and scores are CC BY 4.0.
