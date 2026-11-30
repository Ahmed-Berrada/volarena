# VolArena protocol

Version 1.0, frozen at go-live on 2026-11-29. The SHA-256 of this file, of
[PREREGISTRATION.md](PREREGISTRATION.md) and of [DECISIONS.md](DECISIONS.md) is recorded in
the genesis ledger entry (section 5.2), and `main` is tagged `protocol-v1.0` at that code
commit. Any later change is a dated, non-retroactive amendment in section 8.

The architecture decisions in [DECISIONS.md](DECISIONS.md) (ADR-001 to ADR-016) are binding.
This document states the rules they produce and names the constant or module that
implements each one. Where code and this document disagree, this document states the
intent and the code is a bug.

## 1. What is measured

For each asset and horizon, each model forecasts the realized variance of the next aligned
window. The forecast is published and timestamped by third parties before the window
opens, and scored after it closes.

| | |
|---|---|
| Venue | Binance spot, USDT pairs only (`config.SOURCE = "binance-spot"`, ADR-002) |
| Assets | BTC, ETH, SOL (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, `config.ASSETS`) |
| Horizons | `1h`, `1d`, `1w` (`windows.Horizon`) |
| Target | Sum of hourly realized variances over the window (section 2) |
| Loss | QLIKE (primary), MSE (descriptive, section 6) |

## 2. Data and target (`volarena.data`, `volarena.scoring`)

### 2.1 Source

1-minute klines. History comes from the archive at `data.binance.vision`
(`config.BINANCE_ARCHIVE`), live bars from `data-api.binance.vision` (`config.BINANCE_API`).
Only closed bars are used. The price at instant *t* is the close of the bar that opened at
*t − 1 min*. The venue never changes inside a run and is never switched automatically. If
Binance becomes unreachable, the fallback is a full migration to Coinbase Exchange by
dated amendment (ADR-002). Every forecast record carries `source` and `symbol`, and
`volarena verify` fails if any record's `source` differs from `config.SOURCE`.

### 2.2 Hourly statistics (`data.hourly.hourly_from_minutes`)

For each UTC hour *h*, the 61 log prices at minutes 0, 1, …, 60 are taken. Missing minutes
are forward-filled (zero return). For each grid offset *k* ∈ {0,…,4}, squared 5-minute log
returns (`SUBSAMPLE_STEP_MIN = 5`) on the grid *k, k+5, …* inside the hour are summed and
scaled by 60 / (minutes covered); the five offsets are averaged:

    RV_h = (1/5) Σ_k (60 / span_k) Σ_j (p[k+5(j+1)] − p[k+5j])²

- `rq`: realized quarticity (M/3) Σ r⁴ on the offset-0 grid, M = 12 (used by HARQ).
- `ret`: hourly log return p[60] − p[0] (used by GARCH).
- `n_bars`: 1-minute bars actually received. An hour is **valid** iff
  `n_bars ≥ MIN_BARS_PER_HOUR = 54`.

Rows are stored per asset and month in `data/hourly/<ASSET>/<YYYY-MM>.csv`
(`data.store`). An existing row is replaced only by one with more bars or one that turns an
invalid hour valid, except during reconciliation, which overwrites (section 2.4).

### 2.3 Window target (`scoring.realized`)

A window's realized variance is the sum of `RV_h` over its hours. A window is **void** for
every model (so comparisons stay paired) if any hour is invalid or missing, or if the sum is
below `RV_FLOOR = 1e-12`, where QLIKE is undefined. The target never changes after go-live
(ADR-003). A 1-minute RV column `rv1` is a planned robustness target (P1).

### 2.4 Late data and reconciliation (`live.update`, `live.reconcile`)

- Each run refetches from the earlier of (last stored hour − 2 h) and the earliest invalid hour
  of the last 3 days (`live.GIVE_UP_AFTER`).
- Every run in the UTC hour `RECONCILE_HOUR_UTC = 2` begins with `volarena reconcile`: for
  each of the last 3 complete UTC days whose daily archive file is published, the hours are
  recomputed from the archive and overwrite the live-computed rows. Every change in RV or
  bar count is appended to `live/reconcile.csv` (asset, hour, time, live and archive RV and
  bar counts). The archive is authoritative.
- Scores are **provisional** until `FINAL_AFTER_HOURS = 72` after the window closes and are
  recomputed on every run; after that they are **final** and never change (`final` column
  of `live/scores.csv`). A window still missing data 3 days after it closes is recorded as
  void. Only final scores enter tests.

## 3. Windows and issuance (`volarena.windows`, `live.issue`)

- **Windows.** A window is the half-open interval [S, S + H) in UTC. `1h` windows start on
  the hour, `1d` windows at 00:00, `1w` windows on Monday 00:00.
- **Information set** (`live.information_set`). A forecast for S may use hourly rows that
  ended at or before S − `INFO_LAG_HOURS` = S − 1 h, i.e. rows starting up to S − 2 h
  (`windows.last_info_row`). The hour [S − 1 h, S) is a gap that leaves time to publish.
  The information set is reindexed to end exactly at S − 2 h; missing hours are appended as
  invalid rows, so every model forecasts the right window and sees those hours as missing.
- **Staleness.** `stale_hours` is the number of trailing invalid hours of the information
  set. If `stale_hours > STALE_MAX_HOURS = 3`, the window is skipped for every model
  (paired, so no model gains). Otherwise `stale_hours` is recorded in each record.
- **Issuance slot** (`windows.issuable_window`). A run at time *t* may issue for S only if
  S − 1 h ≤ *t* < S − `MIN_LEAD_MINUTES` (15 min). The schedule `8,23,38 * * * *`
  (`.github/workflows/live.yml`) gives every window three chances.
- **Idempotence.** A (model, asset, horizon, window) already in the ledger is never
  reissued.
- **Isolation.** Each asset and each model runs inside its own exception handler; one
  failure never blocks the others. A model that raises or returns a non-positive or
  non-finite value issues nothing for that window.
- **Clock guard** (`config.APPEND_GUARD_MINUTES = 2`). Immediately before the ledger
  append, the clock is read again and every record whose window opens within 2 minutes is
  dropped.
- **Publication guard** (`volarena guard-push`, `ledger.late_unpushed`). Immediately before
  `git push`, if any not-yet-published entry has a window opening within 2 minutes
  (`--margin 2`), the run's commit is dropped and the run fails. A forecast that cannot be
  published in time is not issued at all.

## 4. Models and refits (`volarena.models`, `live.forecast_window`)

Model specifications are frozen in [PREREGISTRATION.md § 3](PREREGISTRATION.md#3-models).
Backtest and live share one code path (`backtest.run` calls `live.fit_view` and
`live.predict_view`):

- **Refit grid** (ADR-008). Origins are `REFIT_ANCHOR = 2021-01-01T00:00Z` + k ×
  `REFIT_HOURS` (168 h). For window S, a model is fitted on the information set of the latest
  grid origin ≤ S (`live.refit_origin`) and predicts on the information set of S. Live and
  backtest therefore produce identical forecasts for the same S.
- TSFMs are zero-shot (no fit) and are called on the information set of S.
- A model enters or leaves the live benchmark only by dated amendment (section 8). Its live
  sample starts at its earliest live forecast. Comparisons use common windows only.

## 5. Ledger, proof of timing and validity

### 5.1 Ledger (`volarena.ledger`)

Each run that issues forecasts appends them as canonical JSON lines (sorted keys, no
spaces, no NaN) to `live/forecasts/<YYYY-MM-DD>.jsonl` and appends one entry to
`live/ledger.jsonl`:

```
{seq, issued_at, file, first_line, n_lines, batch_sha256, prev, hash}
```

`batch_sha256` is the SHA-256 of the batch lines, `prev` the previous entry's `hash` (64
zeros for the genesis entry), and `hash` the SHA-256 of the canonical entry without `hash`.
Each forecast record holds `model` (`name@version`), `family`, `asset`, `symbol`, `source`,
`horizon`, `window_start`, `window_end`, `issued_at`, `info_last_row`, `stale_hours`,
`forecast` (total variance over the window), `protocol` (`"1.0"`), `code` (commit of
`main`), and for TSFMs `q` (native log-quantiles at 0.1…0.9).

### 5.2 Genesis entry

The genesis entry (seq 0) carries a `protocol` object (`ledger.protocol_fingerprint`): the
protocol version and the SHA-256 of `docs/PROTOCOL.md`, `docs/PREREGISTRATION.md` and
`docs/DECISIONS.md`. Its records carry the code commit; `main` is tagged `protocol-v1.0` at
that commit.

### 5.3 Verification

| Command | Checks |
|---|---|
| `volarena verify` (`Ledger.verify`) | `seq` contiguity; every `prev` link; every entry hash; every batch hash; batches tile each forecast file contiguously (no orphan or overlapping lines); record schema; no duplicate forecast; `source` = `SOURCE`; `issued_at` < `window_start` |
| `volarena verify-timing` (`ledger.verify_timing`) | Over `git log --topo-order` of branch `live`, every past ledger is a prefix of the current one (append-only); commit dates precede each batch's earliest window (diagnostic) |
| `volarena verify-tsa` | Every entry of the last 48 h (`--since-hours`) has a verified RFC 3161 token dated before its earliest window |

`verify` runs in the live job before every push. `ci.yml` runs all three daily at 06:07 UTC
on a full checkout of `live`, together with a watchdog that fails if no batch was issued in
the last 3 hours.

### 5.4 Timestamps (`volarena.timestamps`, ADR-005)

After each ledger append, the job requests an RFC 3161 token for the entry `hash` from two
time-stamping authorities, `freetsa.org` and `timestamp.digicert.com`
(`openssl ts -query -digest <hash> -sha256 -cert`), and stores `live/tsa/<seq>.<tsa>.tsr`.
Tokens are verified with `openssl ts -verify` against the CA certificates pinned in
[docs/tsa/](tsa/README.md). A token's proof time is its TSA `genTime`; the earliest verified
one per entry is cached in `live/proofs.csv`. Entries without a verified token are rechecked
on every run.

### 5.5 Validity rule

A forecast is **valid** iff its entry is in the append-only chain on branch `live` and at
least one verified timestamp (TSA `genTime`) is earlier than S. Commit dates are forgeable
and the activity API keeps 90 days, so both are diagnostics only. Planned P1 additions, each
by dated amendment: Sigstore build-provenance attestations (whose Rekor `integratedTime`
then also counts as an accepted timestamp) and a daily OpenTimestamps anchor of the ledger
head.

Forecasts are published in clear; a commit–reveal scheme adds nothing for our own models.
External submissions are deferred indefinitely (ADR-016).

## 6. Scoring and statistics (`live.score`, `volarena.scoring`)

- **QLIKE** = RV/F − log(RV/F) − 1 (0 for a perfect forecast). **MSE** = (RV − F)². Both rank
  forecasts as the true variance would under a noisy unbiased proxy (Patton, 2011).
- **Status** of each scored forecast, in this order:

| Status | Rule | Scored | In tests |
|---|---|---|---|
| `late` | `issued_at` ≥ S | no | no |
| `void` | window void (section 2.3) | no | no |
| `unproven` | no verified timestamp before S (section 5.5) | yes, shown | no |
| `ok` | otherwise | yes | yes, once `final` |

- **Diebold–Mariano** (`scoring.diebold_mariano`): two-sided, Newey–West long-run variance
  with lag max(h − 1, ⌊4(n/100)^(2/9)⌋), Harvey–Leybourne–Newbold correction, Student
  t(n − 1). The confirmatory lag floor and further tests are in
  [PREREGISTRATION.md § 5](PREREGISTRATION.md#5-hypotheses-and-tests).
- **Model Confidence Set** (`scoring.model_confidence_set`): Hansen, Lunde and Nason (2011),
  10 % level, **T_max** statistic, stationary bootstrap of 2,000 replications, block length
  n^(1/3), seed 20261130. T_max was fixed before go-live: on the 2021–2025 BTC 1d backtest,
  the range statistic T_R excluded HAR (p = 0.004) because of a single window with a QLIKE
  difference of −31, while pairwise DM found no difference (p ≈ 0.5); T_max gave p = 0.28.
- **Leaderboard** (`volarena.site`): descriptive. Per (asset, horizon), mean QLIKE over the
  `ok` windows shared by every model that has at least 80 % of them.

## 7. Storage and publication (ADR-006, ADR-007)

- Code lives on `main`. All live state lives on the orphan branch `live`: `data/hourly/`,
  `live/forecasts/`, `live/ledger.jsonl`, `live/tsa/`, `live/proofs.csv`, `live/scores.csv`,
  `live/reconcile.csv`.
- The workflow checks out `main` into `code/` and `live` into `state/`, with
  `VOLARENA_ROOT=state` (`config.REPO_ROOT`). It installs the `tsfm` dependency group;
  `VOLARENA_REQUIRE_TSFM=1` makes a missing group fail the run.
- One `git push` per run; a rejected push fails without rebasing (runs are idempotent and
  `concurrency: live` serialises them).
- `site/` is never committed. It is built each run and deployed to GitHub Pages from an
  artifact, only if the run job succeeded.

## 8. Amendments

| Date | Change | Reason |
|---|---|---|
| 2026-11-29 | v1.0 frozen at go-live | Genesis ledger entry |
| 2026-11-29 | **A1.** A Sigstore attestation (`actions/attest-build-provenance`, Rekor) of `live/ledger.jsonl` and the day's forecast files runs on every publishing run before the push. A daily OpenTimestamps anchor of the ledger head (`live/ots/<date>.txt` + `.ots`) runs in the first run at 03 UTC. The validity rule (§ 5) is unchanged: RFC 3161 tokens decide. The two new proofs are additional evidence | ADR-007b/d (P1). Strengthens the proof of timing; affects no forecast |
| 2026-11-29 | **A2.** Model `dvol@1` (family `implied`, Deribit DVOL; BTC and ETH only) enters the live benchmark from its first issued window. F = (DVOL/100)² · H/8760, using the last print known at or before S − 1 h; no forecast if that print is older than 3 h. The DVOL series is fetched into a temporary directory and never published | ADR-014. Market benchmark for extension C. Not a TSFM, so the H1 family is unchanged |
| 2026-11-29 | **A3.** A self-stopping `keeper` workflow dispatches `live` at the issuance slots while GitHub's native schedule does not fire | Operational. Runs are idempotent |
| 2026-11-29 | **A6.** Moirai-2 (`Salesforce/moirai-2.0-R-small` rev `30f43ff0`, released 2025-11-04, CC-BY-NC-4.0) and TTM r2 (`ibm-granite/granite-timeseries-ttm-r2`, branch revisions pinned, released 2024-10-08, Apache-2.0) enter the live benchmark. Each runs in its own uv project under `legacy/` and is called in a subprocess. TTM gives point forecasts of log-RV: F = exp(μ + S2/2) with S2 fixed per horizon (`legacy/ttm/s2_constants.py`: 0.8575, 0.7353, 0.5649), no field `q`. TTM's context uses its fixed branches (1536 at 1h, 1024 at 1d, 512 left-padded and masked at 1w) | More TSFM families, so the conclusion can generalise. Dependency conflicts (torch < 2.5 and < 2.12) make isolation necessary |
| 2026-11-30 | **A7 (operational).** The keeper no longer stops itself. On 2026-11-29 the native schedule fired once (22:51) and then went silent, and the A3 rule ("stop when the native schedule ran in the last 2 h") stopped the keeper. No forecast window was lost: the 23:38 run had issued 00:00, and the 00:38 manual run issued 01:00. The keeper now always re-arms, and an hourly native cron restarts the chain if it breaks | One success does not prove an irregular scheduler is reliable |

## 9. Data terms

No exchange price data is committed or redistributed. The `live` branch holds derived hourly
statistics (`rv`, `rq`, `ret`, `n_bars`, `valid`), forecasts, timestamps and scores. Raw
archive files stay outside the repository (`VOLARENA_RAW_DIR`).
