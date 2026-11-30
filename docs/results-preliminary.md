# Preliminary results (exploratory, 29 Nov 2026)

> **Superseded by [results-v1.md](results-v1.md) (2026-11-30).** The numbers below were
> computed before the protocol freeze, with an earlier quantile-to-mean rule (q10/q50/q90,
> lognormal), seven-step 1w aggregation and a different refit schedule. They are kept as the
> record of what was known at freeze time. In particular, "Chronos-2 ties log-har-s at 1h"
> does not hold under the frozen specification. See results-v1, and its common-window table.


**Status: exploratory.** These results come from the backtest (BT) and post-release (PR)
samples, computed before the live start and before the pre-registration was frozen. They
are not the confirmatory test, which is the live sample. They are recorded here, with their
date, so that anyone can see what was known when the pre-registration was frozen.

Full tables:

- [results-backtest-baselines.md](results-backtest-baselines.md): BT 2021–2025, 8 baselines,
  3 assets, 3 horizons.
- [results-post-release.md](results-post-release.md): PR, from 2025-11-01 to 2026-11-27,
  baselines plus Chronos-2 zero-shot. The 1h horizon keeps every 7th window.

## 1. The econometric ranking is stable and textbook

- At **1d** and **1w**, Log-HAR is the best or tied for best on every asset. It is in every
  Model Confidence Set. HARQ comes close. GARCH-family models lose 25–50 % in QLIKE.
- At **1h**, the hour-of-day term matters a lot. Log-HAR-S beats Log-HAR by 6–11 % in
  QLIKE, with DM p < 0.001 on every asset and in both samples. **A study that benchmarks
  TSFMs at 1h against a non-seasonal HAR would report a spurious TSFM win.** On BTC PR 1h,
  Chronos-2 beats Log-HAR (0.428 against 0.475) but ties Log-HAR-S (0.433, p = 0.86).

## 2. Chronos-2 zero-shot ties the best econometric model on clean data

Checkpoint `amazon/chronos-2`, revision `29ec3766`, weights published on 2025-10-30. The PR
sample starts on 2025-11-01, so it lies entirely after the weights were published.

| Asset | 1d PR rel | 1d PR DM p | 1h PR rel | 1h PR DM p | 1w PR rel |
|---|---:|---:|---:|---:|---:|
| BTC | 0.804 | 0.165 | 0.990 | 0.858 | 1.192 |
| ETH | 0.987 | 0.925 | 1.077 | 0.297 | 1.323 |
| SOL | 0.945 | 0.669 | 1.021 | 0.696 | 1.314 |

`rel` is the ratio QLIKE(Chronos-2) / QLIKE(benchmark). The benchmark is Log-HAR at 1d and
1w, and Log-HAR-S at 1h. There are 392 windows at 1d, 1,341 at 1h and 55 at 1w.

**No difference is significant**, in either direction. The point estimates favour Chronos-2
at 1d and Log-HAR at 1w, where its 7-step daily aggregation looks weak. With only 55
windows, 1w is descriptive (pre-registration, section 5).

## 3. The backtest flatters Chronos-2's significance, but not its accuracy

At 1d, Chronos-2 against Log-HAR, in BT (2021–2025, 1,819 windows) and in PR (392 windows):

| Asset | BT rel | BT DM p | PR rel | DiD (H3) | 95 % CI |
|---|---:|---:|---:|---:|---|
| BTC | 0.851 | 0.002 | 0.804 | +0.002 | [−0.062, +0.074] |
| ETH | 0.879 | < 0.001 | 0.987 | +0.030 | [−0.033, +0.108] |
| SOL | 0.998 | 0.974 | 0.945 | −0.010 | [−0.062, +0.050] |

Read with care:

- On BT, Chronos-2 **significantly beats** Log-HAR on BTC and ETH. A pure backtest study
  would report that result.
- On clean data, that significance disappears. The difference-in-differences is close to
  zero, and its CI covers zero on every asset. So **there is no evidence yet of a
  contamination gap** at 1d. The loss of significance is mostly a matter of sample size:
  392 windows against 1,819.
- H3 is therefore **not supported so far** for Chronos-2 at 1d. That is a result in its own
  right, and the live sample decides. The pre-registration keeps H3 as written: the
  hypothesis is fixed before the confirmatory data exist, not chosen to match exploratory
  data.

## 4. What this changes in the plan

1. The paper's honest headline is shaping up as "zero-shot TSFMs match, but do not beat,
   a properly specified HAR on clean data". The methodological point is that two common
   shortcuts each manufacture a TSFM win: dropping intraday seasonality from the benchmark,
   and testing on in-sample (BT) periods.
2. The other three TSFMs (TimesFM 2.5, Moirai 2, TTM) must each get their own pinned
   revision and release date. Each one's PR sample starts at its own release.
3. The 1w aggregation for TSFMs (7 daily steps) looks weak. Changing it now, before the
   freeze and with the reason recorded, is legitimate. Changing it after the live start is
   not. Decision for the operator: keep it, or switch to direct weekly sums.

## Reproduce

```bash
uv sync --group tsfm
uv run volarena backtest --asset BTC --horizon 1d --start 2025-11-01 --end 2026-11-27 --out results/pr/bt_BTC_1d.csv
uv run volarena report --dir results/pr --out results/pr/POST_RELEASE.md
```

The DiD comes from `volarena.report.gap_did`: a moving-block bootstrap with blocks of 7
days and 2,000 replications, seed 20261130.
