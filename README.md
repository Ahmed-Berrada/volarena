# VolArena

**Volatility forecasts, committed before the market moves.**

VolArena forecasts the realized volatility of BTC, ETH and SOL (Binance spot) over the next
hour, day and week with econometric models (HAR, GARCH) and zero-shot time-series foundation
models (TSFMs). Every forecast is hash-chained into a public ledger and timestamped by two
RFC 3161 authorities before its window opens, then scored with QLIKE after it closes.

It is a methodological audit of how TSFMs are evaluated in finance, not a trading product.
Live, pre-registered forecasting benchmarks already exist: TS-Arena
(energy and general series), LiveHouse-TS (a future-only evaluation rule) and Bittensor's
Synth subnet (live crypto price distributions). VolArena is narrower: realized volatility of
crypto assets at 1h, 1d and 1w, QLIKE against properly specified econometric benchmarks
(seasonal HAR at 1h), and third-party timestamps on every forecast.

**Thesis.** Two common shortcuts manufacture a TSFM win in volatility forecasting: a
non-seasonal HAR benchmark at 1h, and backtest periods that overlap pretraining. On clean
data, TSFMs match but do not beat a properly specified HAR. The live ledger is the
credibility argument, not the thesis. Disclosed limits: one venue, three highly correlated
assets.

- **Leaderboard**: <https://ahmed-berrada.github.io/volarena/>
- **Decision record (binding)**: [docs/DECISIONS.md](docs/DECISIONS.md)
- **Protocol v1.0**: [docs/PROTOCOL.md](docs/PROTOCOL.md): data, target, issuance, ledger, proof, scoring
- **Pre-registration**: [docs/PREREGISTRATION.md](docs/PREREGISTRATION.md): samples, models, hypotheses, tests, power
- **Preliminary results** (exploratory, before go-live): [docs/results-preliminary.md](docs/results-preliminary.md)
- **Study plan and its review** (in French): [docs/plan-review.fr.md](docs/plan-review.fr.md)
- **Architecture and operations**: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## How it works

```
 GitHub Actions, minutes 8, 23, 38 of every hour (code: main, state: orphan branch live)
 ┌───────────────────────────────────────────────────────────────────────────────┐
 │ reconcile  (02 UTC) last 3 days overwritten from the Binance daily archive     │
 │ update     1-min bars ─► hourly rv / rq / ret / n_bars ─► data/hourly/         │
 │ forecast   model × asset × due window ─► live/forecasts/<date>.jsonl           │
 │            batch hash chained into live/ledger.jsonl                           │
 │            RFC 3161 tokens (freetsa, digicert) ─► live/tsa/<seq>.<tsa>.tsr     │
 │ score      closed windows ─► QLIKE, MSE, status, final ─► live/scores.csv      │
 │ verify     hash chain, batches, schema, source                                 │
 │ push       one push to live; dropped if any window opens within 2 minutes      │
 │ deploy     site/ ─► GitHub Pages artifact (never committed)                    │
 └───────────────────────────────────────────────────────────────────────────────┘
 Daily (ci.yml): verify, verify-timing (append-only), verify-tsa, watchdog.
```

A forecast for window S uses data up to S − 1 h and must be issued before S − 15 min. It is
valid only if a verified TSA token for its ledger entry is dated before S; otherwise it is
shown as `unproven` and excluded from tests. Scores are provisional for 72 hours after the
window closes, then final.

## Quick start

```bash
uv sync                    # Python 3.12, locked dependencies (baselines only)
uv sync --group tsfm       # adds Chronos-2, TimesFM 2.5, TiRex (CPU)
uv run pytest -q

# The live state is on the orphan branch `live`; check it out next to the code
git fetch origin live && git worktree add state live
export VOLARENA_ROOT=state

uv run volarena verify            # hash chain, batches, schema, source
uv run volarena verify-timing     # append-only history; commit dates (diagnostic)
uv run volarena verify-tsa        # RFC 3161 proofs of the last 48 h (needs openssl)

# One cycle by hand without contacting the TSAs (local tests only; do not push)
uv run volarena run --no-stamp
uv run volarena reconcile --days 3

# History from the archive (raw files cached in VOLARENA_RAW_DIR, never committed)
VOLARENA_RAW_DIR=~/.cache/volarena/raw uv run volarena backfill --start 2020-01 --end 2026-10

# Backtest under the live information and refit rules, then a Markdown report
uv run volarena backtest --asset BTC --horizon 1d --start 2021-01-01 --end 2025-12-31 \
    --baselines-only --out results/bt_BTC_1d.csv
uv run volarena report --dir results --out results/BACKTEST.md
```

## Data access

The `live` branch is a static API. Raw URLs:

| File | URL |
|---|---|
| Scores (`status`, `final`) | <https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live/live/scores.csv> |
| Ledger | <https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live/live/ledger.jsonl> |
| Forecasts of a day | `https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live/live/forecasts/<YYYY-MM-DD>.jsonl` |
| Timestamp tokens | `https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live/live/tsa/<seq>.<tsa>.tsr` |
| Verified proof times | <https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live/live/proofs.csv> |
| Reconciliation log | <https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live/live/reconcile.csv> |
| Hourly statistics | `https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live/data/hourly/<ASSET>/<YYYY-MM>.csv` |

Field definitions are in [PROTOCOL.md § 5.1](docs/PROTOCOL.md#51-ledger-volarenaledger) and
§ 6.

## Models

Fourteen models are live, from five TSFM developers plus the options market.

| Family | Models |
|---|---|
| Naive | `rw`, `ewma` |
| Econometric | `har`, `log-har`, `log-har-s` (1h), `harq`, `garch`, `gjr-garch` |
| TSFM zero-shot, primary family | `chronos-2` (Amazon), `timesfm-2.5` (Google), `tirex` (NX-AI) |
| TSFM zero-shot, secondary family | `moirai-2` (Salesforce), `ttm` (IBM), each in an isolated environment under `legacy/` (amendment A6) |
| Market | `dvol`: Deribit implied volatility, BTC and ETH (amendment A2) |
| Fine-tuned | `chronos-2-ft`, a LoRA recipe frozen in amendment A5. It enters once the GPU run is published |

Benchmarks: `log-har-s` at 1h, `log-har` at 1d and 1w. All revisions are pinned. Exact
specifications are in [PREREGISTRATION.md](docs/PREREGISTRATION.md) and its dated amendments.
TiRex is built with technology from NXAI (NXAI Community License). Moirai-2 is CC-BY-NC-4.0
(this benchmark is non-commercial research).

## How conclusions are reached

- **When.** The live test is group-sequential on the 1-hour horizon. Looks happen monthly
  from day 90 (2027-02-27), with O'Brien–Fleming boundaries that permit an early stop
  without inflating false positives. [POWER.md](docs/POWER.md) explains why 1h is the
  primary horizon: at 1d, a 10 % difference would take decades to detect.
  `volarena look` computes the current decision and refuses to conclude before day 90.
- **What else.** `volarena analyze` covers H1–H4, equivalence (TOST), Holm and the
  robustness set. `volarena risk` gives VaR backtests (Kupiec, Christoffersen) and
  quantile calibration.
- **Frozen-code backtests** (2021–2026, each TSFM split at its release date):
  [results-v1.md](docs/results-v1.md), once published.

## Repository layout

```
main (code)
  src/volarena/
    config.py       frozen protocol constants
    windows.py      window alignment, information cutoff, issuance slot
    data/           Binance archive and API, hourly RV, monthly CSV store
    models/         baselines (classic.py) and TSFMs (tsfm.py)
    live.py         update, reconcile, issue, score, proofs
    ledger.py       hash-chained ledger, verification, publication guard
    timestamps.py   RFC 3161 requests and verification (openssl ts)
    scoring.py      realized target, QLIKE, MSE, Diebold–Mariano, MCS
    backtest.py     backtest under the live rules
    report.py       backtest report, H3 gap statistic
    site.py         static leaderboard
  docs/tsa/         pinned TSA certificates
live (state, orphan branch)
  data/hourly/<ASSET>/<YYYY-MM>.csv   derived hourly statistics (no prices)
  live/                               forecasts, ledger, tsa tokens, proofs, scores, reconcile log
```

## Data terms

Only derived statistics, forecasts, timestamps and scores are published. No exchange price
data is redistributed ([PROTOCOL.md § 9](docs/PROTOCOL.md#9-data-terms)).

## License

MIT for the code. The forecasts and scores are CC BY 4.0.
