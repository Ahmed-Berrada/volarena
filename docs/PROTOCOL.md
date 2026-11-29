# VolArena protocol

Version 1.0. Frozen at the live start. Any later change is appended to section 8 as a
dated amendment and never applied retroactively.

The code implements this document. Where the two disagree, this document says what was
intended and the code is a bug. Each section names the module that implements it.

## 1. What is measured

For each asset and horizon, each model forecasts the realized variance of the next
aligned window. The forecast is published before the window opens and scored after it
closes. Nobody can see the outcome when the forecast is fixed, so no forecast can be
tuned to the test sample. This includes ours.

| | |
|---|---|
| Assets | BTC, ETH, SOL (Binance spot, `BTCUSDT`, `ETHUSDT`, `SOLUSDT`) |
| Horizons | `1h`, `1d`, `1w` |
| Target | Sum of hourly realized variances over the window (section 2) |
| Primary loss | QLIKE; secondary MSE (section 6) |

## 2. Realized variance (`volarena.data.hourly`)

### 2.1 Source

Binance spot 1-minute bars (klines). History comes from the public archive at
`data.binance.vision` and live data from the market-data API at `data-api.binance.vision`.
Only closed bars are used. The price at instant *t* is the close of the bar that opened at
*t − 1 min*.

### 2.2 Hourly RV

For each UTC hour *h*, the 61 log prices at minutes 0, 1, …, 60 are taken. Missing minutes
are forward-filled, which gives a zero return. For each grid offset *k* ∈ {0,…,4}, the
squared 5-minute log returns on the grid *k, k+5, …* inside the hour are summed. Each sum is
scaled by 60 / (minutes covered), and the five offsets are averaged:

    RV_h = (1/5) Σ_k (60 / span_k) Σ_j (p[k+5(j+1)] − p[k+5j])²

Subsampling reduces the noise of a single 5-minute grid at no cost in bias. With 12
returns per hour, that noise is significant.

- `RQ_h = (M/3) Σ r⁴` on the offset-0 grid (M = 12). It is used by HARQ.
- `ret_h = p[60] − p[0]`, the hourly log return. It is used by GARCH.
- An hour is **valid** if it has at least 54 of its 60 bars (`MIN_BARS_PER_HOUR`).

### 2.3 Window RV

The realized variance of a window is the sum of the `RV_h` of its hours. A window with any
invalid or missing hour is **void** for every model, so the comparison stays paired. A void
window is retried for 3 days after it closes, which allows late data to arrive, and then
recorded as void.

The construction is additive by design. Daily and weekly targets are sums of hourly
targets, so one hourly table serves every horizon. Only these derived statistics are stored
in the repository. Prices are not stored (section 9).

## 3. Windows and issuance (`volarena.windows`)

- A window is the half-open interval [S, S + H). Windows are aligned in UTC: `1h` windows
  start on the hour, `1d` windows at 00:00 and `1w` windows on Monday at 00:00.
- **Information set.** A forecast for window S may use every hour that ended at or before
  S − 1 h, that is, hourly rows up to S − 2 h. The hour [S − 1 h, S) is a gap. It gives the
  scheduled job time to run and publish before S. Backtests apply the **same rule**
  (`live.information_set`).
- **Issuance slot.** A run at time *t* may issue a forecast for window S only if
  S − 1 h ≤ *t* < S − 5 min. The job runs at minutes 20 and 45 of every hour, so each
  window has two chances. A forecast already in the ledger is never reissued.
- **Validity.** A forecast counts only if the commit that contains it was pushed before S.
  The scorer also marks as `late` any forecast whose `issued_at` is not before S.

## 4. Models (`volarena.models`)

The models are frozen in [PREREGISTRATION.md](PREREGISTRATION.md), section 3. Each model
sees only the information set. It is refitted at every live run. In backtests it is
refitted every 168 h of origins, on data available at the refit origin. A model that fails
or returns a non-positive forecast issues nothing for that window, and that window is then
excluded from its comparisons.

A model enters the live benchmark only through a dated amendment (section 8). Its live
sample starts at its entry. Leaderboards compare models on their common windows only.

## 5. Ledger and proof of timing (`volarena.ledger`)

Each run that issues forecasts appends them as canonical JSON lines (sorted keys, no
spaces) to `live/forecasts/<date>.jsonl`. It also appends one entry to `live/ledger.jsonl`:

```
{seq, issued_at, file, first_line, n_lines, batch_sha256, prev, hash}
```

`hash` is the SHA-256 of the entry without its own `hash` field. `prev` is the previous
entry's hash, and the first entry links to 64 zeros.

The ledger records **what** was forecast. Changing one digit of one forecast changes its
batch hash. Rewriting an entry breaks every later link. `volarena verify` checks the whole
chain, and CI runs it on every push.

Three independent records establish **when** a forecast was made:

1. **Commit date.** `volarena verify-timing` checks that every entry first appeared in a
   commit dated before the earliest window in its batch. The date is set by the GitHub
   runner's clock, but a committer can forge it, so it is not sufficient on its own.
2. **Push time recorded by GitHub.** It is server-side and cannot be set by the client. It
   can be read from the repository activity API (`GET /repos/{owner}/{repo}/activity`) and
   is archived weekly with the results.
3. **External anchor (planned, S4).** Once a day, the ledger head hash is stamped with
   OpenTimestamps, which anchors it in the Bitcoin blockchain. This proves the chain existed
   at that time without trusting GitHub.

The forecasts are published in clear. A commit–reveal scheme (publish the hash, reveal the
values later) adds nothing for our own models, because nobody gains from seeing them early.
It is reserved for external submissions (section 7), where a submitter may want to hide
forecasts until the window closes.

## 6. Scoring and statistics (`volarena.scoring`)

- **QLIKE** is `RV/F − log(RV/F) − 1` and is 0 for a perfect forecast. **MSE** is
  `(RV − F)²`. Both are robust to noise in the RV proxy (Patton, 2011): a noisy proxy
  ranks forecasts as the true variance would.
- **Diebold–Mariano.** The test is two-sided, uses a Newey–West variance with lag
  max(h − 1, ⌊4(n/100)^(2/9)⌋) and the Harvey–Leybourne–Newbold correction, and compares
  against Student t(n − 1).
- **Model Confidence Set.** Hansen, Lunde and Nason (2011), with the T_max statistic, a
  stationary bootstrap of 2,000 replications, block length n^(1/3) and a fixed seed. T_max
  was chosen over the range statistic T_R before the live start. On the 2021–2025 BTC 1d
  backtest, T_R excluded HAR from the set (p = 0.004), while the pairwise DM test and a
  two-model MCS both found no difference (p ≈ 0.5). The cause was one window in which the
  HAR − Log-HAR QLIKE difference was −31. T_max gave p = 0.28.
- The live leaderboard ranks models by mean QLIKE on the windows shared by every model
  that has at least 80 % of them. It reports DM p-values against HAR.

## 7. External submissions (planned, after the papers)

An external model submits `sha256(canonical(forecast record) + salt)` before S, through a
pull request or an API that commits on its behalf. It reveals the record and salt after S + H.
The scorer accepts the record only if the hash matches and was committed before S.

## 8. Amendments

| Date | Change | Reason |
|---|---|---|
| — | — | — |

## 9. Data terms

No exchange price data is committed or redistributed. The repository holds derived hourly
statistics (RV, RQ, hourly log return, bar count), forecasts and scores. The raw archive
files stay on the operator's machine (`VOLARENA_RAW_DIR`).
