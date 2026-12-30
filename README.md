# VolArena

[![live](https://github.com/Ahmed-Berrada/volarena/actions/workflows/live.yml/badge.svg)](https://github.com/Ahmed-Berrada/volarena/actions/workflows/live.yml)
[![ci](https://github.com/Ahmed-Berrada/volarena/actions/workflows/ci.yml/badge.svg)](https://github.com/Ahmed-Berrada/volarena/actions/workflows/ci.yml)
[![leaderboard](https://img.shields.io/badge/leaderboard-live-0b57a4)](https://ahmed-berrada.github.io/volarena/)

**Volatility forecasts, committed before the market moves.**

VolArena forecasts the realized volatility of BTC, ETH and SOL (Binance spot) over the next
hour, day and week with econometric models (HAR, GARCH), five zero-shot time-series
foundation models (TSFMs) and Deribit implied volatility. Every forecast is hash-chained into
a public ledger and timestamped by two RFC 3161 authorities before its window opens, then
scored with QLIKE after it closes.

It is a methodological audit of how TSFMs are evaluated in finance, not a trading product.
Live, pre-registered forecasting benchmarks already exist: TS-Arena (energy and general
series), LiveHouse-TS (a future-only evaluation rule) and Bittensor's Synth subnet (live
crypto price distributions). VolArena is narrower: realized volatility of crypto assets at
1h, 1d and 1w, QLIKE against properly specified econometric benchmarks (seasonal HAR at 1h),
and third-party timestamps on every forecast.

> **Status: code and protocol frozen, live test running.** The first look at the live results is on 27 February 2027, and
> monthly after that. The backtest results below are final. The project closes with the live verdict.

## What the backtest found

**Thesis.** Three evaluation shortcuts can manufacture a foundation-model win in volatility
forecasting. Frozen-code backtests show all three at work. On 1,331 hourly windows that no
model could have seen in pretraining (2025-11-04 to 2026-11-28, same windows for every
model):

1. **A benchmark without seasonality.** Dropping hour-of-day terms raises log-HAR's 1h QLIKE
   by 10–20 %, and every TSFM beats that weakened model on every asset.
2. **A start date that decides a tail event.** One hour, the crash of 2025-10-10 21:00 UTC,
   moves TimesFM 2.5's BTC ratio from 0.84 to 1.22. Per-model samples that start before or
   after it give opposite rankings.
3. **Backtests that overlap pretraining.** A backtest-to-clean difference-in-differences
   cannot isolate contamination: its placebo fails on 7 of 15 daily series.

Against the *seasonal* benchmark, the four probabilistic TSFMs still win at 1h on BTC and
SOL (QLIKE ratios 0.76–0.92, lower loss in 56–60 % of hours), only Chronos-2 wins on ETH,
TTM (a point forecaster) loses in most hours, and at 1 week no TSFM has a lower mean loss
than the benchmark. Deribit implied
volatility loses on QLIKE, as a volatility risk premium implies, but adds information to the
benchmark at 1 day. These numbers are descriptive; the confirmatory test is the live one,
with its first look on 2027-02-27. Disclosed limits: one venue, three highly correlated
assets.

- **Leaderboard**: <https://ahmed-berrada.github.io/volarena/>
- **Paper (draft)**: [docs/paper/paper.md](docs/paper/paper.md), also [as a web page](https://ahmed-berrada.github.io/volarena/paper.html)
- **Results v1** (frozen-code backtests): [docs/results-v1.md](docs/results-v1.md)
- **Decision record (binding)**: [docs/DECISIONS.md](docs/DECISIONS.md)
- **Protocol v1.0**: [docs/PROTOCOL.md](docs/PROTOCOL.md): data, target, issuance, ledger, proof, scoring
- **Pre-registration**: [docs/PREREGISTRATION.md](docs/PREREGISTRATION.md): samples, models, hypotheses, tests, power
- **Power study**: [docs/POWER.md](docs/POWER.md): why the confirmatory horizon is 1h
- **Architecture and operations**: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Data API**: [docs/DATA_API.md](docs/DATA_API.md)
- History: [preliminary results](docs/results-preliminary.md) and the [study plan review](docs/plan-review.fr.md) (in French), both superseded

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
 Daily (ci.yml): verify, verify-timing (append-only), verify-tsa, check-pins, watchdog.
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

# Pre-registered analysis, risk translation, live operations
uv run volarena analyze --dir results/v1 --sample PR --horizons 1h 1d 1w
uv run volarena risk --dir results/v1 --sample PR --horizon 1d
uv run volarena look              # group-sequential decision; refuses before day 90
uv run volarena live-report       # coverage, gaps and whether gaps fell on volatile hours
uv run volarena check-pins        # pinned model revisions still resolve on Hugging Face
bash scripts/make_results_v1.sh   # regenerates docs/results-v1.md, findings.json, og.png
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
  [results-v1.md](docs/results-v1.md), summarised above and in the paper.

## Repository layout

```
main (code)
  src/volarena/
    config.py       frozen protocol constants
    windows.py      window alignment, information cutoff, issuance slot
    data/           Binance archive and API, Deribit DVOL, hourly RV, monthly CSV store
    models/         baselines (classic.py), TSFMs (tsfm.py), Moirai-2 and TTM in
                    isolated environments (legacy.py), implied volatility (dvol.py)
    live.py         update, reconcile, issue, score, proofs
    ledger.py       hash-chained ledger, verification, publication guard
    timestamps.py   RFC 3161 requests and verification (openssl ts)
    scoring.py      realized target, QLIKE, MSE, Diebold–Mariano, MCS
    backtest.py     backtest under the live rules
    analysis.py     pre-registered tests H1–H4, equivalence, Holm, robustness
    sequential.py   group-sequential looks (volarena look)
    risk.py         VaR backtests and quantile calibration
    report.py       backtest report, H3 gap statistic
    operations.py   live coverage and gap report
    pins.py         pinned-revision check
    site.py         static leaderboard and findings
    cli.py          volarena command
  scripts/          results, findings, power study, robustness, fine-tuning recipe
  legacy/           isolated uv projects for Moirai-2 and TTM
  docs/             protocol, pre-registration, decisions, results, paper
  docs/tsa/         pinned TSA certificates
live (state, orphan branch)
  data/hourly/<ASSET>/<YYYY-MM>.csv   derived hourly statistics (no prices)
  live/                               forecasts, ledger, tsa tokens, proofs, scores, reconcile log
```

## Data terms

Only derived statistics, forecasts, timestamps and scores are published. No exchange price
data is redistributed ([PROTOCOL.md § 9](docs/PROTOCOL.md#9-data-terms)).

## License

Code: © 2026 Ahmed Berrada. All rights reserved. The forecasts and scores are CC BY 4.0.
