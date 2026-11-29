# VolArena pre-registration

Status: **draft, to be frozen at the live start.** Freezing works like this: this file's
SHA-256 goes in the first ledger entry's commit message, and the file then changes only
through dated amendments at the end.

The point of pre-registering is that the hypotheses, samples, tests and thresholds below
are fixed before any live outcome exists. A reader can then tell confirmatory results from
exploratory ones.

## 1. Research questions

1. When realized volatility is forecast strictly prospectively, do zero-shot time-series
   foundation models (TSFMs) beat the econometric benchmarks?
2. Does a pseudo-out-of-sample backtest overstate TSFM accuracy more than it overstates the
   accuracy of models that cannot have memorised the test period?

The closest prior work is arXiv 2607.05291. It compares 9 zero-shot TSFMs with 8
econometric models on 50 assets, at daily, weekly and monthly horizons, in backtest.
VolArena does not repeat that comparison. It adds a prospective live test, an intraday
crypto horizon, and a measured backtest-to-live gap.

## 2. Samples

| Sample | Period | Role |
|---|---|---|
| Train | 2020-01-01 → origin − 2 h (rolling, last 2 years) | Estimation only |
| Backtest (BT) | 2021-01-01 → 2025-12-31 | Pseudo-out-of-sample, same information rule as live |
| Post-release (PR) | Each TSFM's public release date → live start | Pseudo-out-of-sample, after the model's pretraining cut-off |
| Live (LV) | Live start → 2027-02-14 (first analysis), then ongoing | Confirmatory |

The PR sample is what lets the gap be measured against contamination. A TSFM cannot have
been pretrained on data published after its release, so on PR it is as clean as live, and
the sample is far larger. For each TSFM, the release date is the date of its first public
weights. It is recorded in the model card in section 3 when the model is added.

## 3. Models (frozen specifications)

| ID | Family | Specification |
|---|---|---|
| `rw` | naive | Mean hourly RV over the last H hours, times H |
| `ewma` | naive | EWMA of hourly RV, half-life 24 h (1h, 1d) or 168 h (1w), times H |
| `har` | econometric | Direct HAR on per-hour mean RV. Lags 1/24/168/720 h (1h) or 24/168/720 h (1d, 1w). OLS on the last 2 years. Insanity filter |
| `log-har` | econometric | Same, in logs, with an exp(σ²/2) bias correction |
| `log-har-s` | econometric | Log-HAR plus hour-of-day dummies of the target hour (1h only) |
| `harq` | econometric | HAR plus RV₁·√RQ₁ (Bollerslev, Patton, Quaedvlieg 2016). Insanity filter |
| `garch` | econometric | GARCH(1,1), zero mean, Gaussian QMLE. Hourly returns (last 2160) for 1h, 24 h block returns (last 1000) for 1d and 1w |
| `gjr-garch` | econometric | GJR-GARCH(1,1,1), otherwise identical |
| `lgbm` | ml | LightGBM on the HAR features plus hour of day and day of week. *Added in S2 by amendment* |
| `chronos-2`, `timesfm-2.5`, `moirai-2`, `ttm` | tsfm-zero-shot | 1h: log hourly RV, last 2048 h, 2-step forecast (gap hour, then target), step 2 used. 1d / 1w: log of non-overlapping 24 h RV sums ending at the cutoff, last 1024 days, 1 or 7 steps (summed). Each step's forecast is the lognormal mean median·exp(s²/2), with s = (q90 − q10)/2.563, because QLIKE is minimised by the mean and not by the median. Invalid hours are interpolated in log space. *Code: `models/tsfm.py`. Added in S3 by amendment, with exact checkpoint hashes* |
| `*-ft` | tsfm-finetuned | The two best zero-shot TSFMs on BT 1h, LoRA-fine-tuned on 2020-01 → 2025-12 only. *Added in S7* |

The insanity filter applies to models fitted in levels. A forecast outside
[min, max] of the training targets is replaced by the 30-day mean RV times H.

## 4. Hypotheses and tests

All tests use QLIKE. α = 0.05, two-sided. Within each hypothesis, p-values are corrected
across assets with Holm's method. The benchmark is `log-har` for 1d and 1w, and
`log-har-s` for 1h: on 1h the seasonal model is the strongest econometric benchmark, and
beating a weaker one would prove nothing.

| | Statement | Sample | Test |
|---|---|---|---|
| **H1** | At 1d, no zero-shot TSFM beats the benchmark | LV and PR, per asset and pooled | DM per TSFM. H1 is rejected if any TSFM beats the benchmark at the corrected level |
| **H2** | At 1h, the fine-tuned TSFMs beat the benchmark | LV (post-fine-tune windows) | DM, one-sided as pre-specified here: fine-tuned < benchmark |
| **H3** | The backtest-to-clean gap is larger for TSFMs than for econometric models | BT versus PR and LV | Difference in differences on mean QLIKE: (TSFM_clean − TSFM_BT) − (bench_clean − bench_BT). The CI comes from a block bootstrap over windows (block 168 h for 1h, 7 for 1d) |
| **H4** | In stress windows, econometric models lose less accuracy than TSFMs | BT, PR and LV | Mean QLIKE ratio stress/normal per model, with the same DiD and bootstrap as H3 |

The Model Confidence Set (10 %, T_max statistic: see PROTOCOL.md § 6 for why) is reported for every (asset, horizon, sample). It is
descriptive, not a hypothesis test.

**Regimes**, defined before any outcome is seen:

- *Stress*: the window's realized RV is above the 90th percentile of the same-horizon
  realized RV over the preceding 365 days.
- *Weekend*: the window starts on Saturday or Sunday UTC (1h and 1d only).
- *Normal*: every other window.

## 5. Power and what each horizon can support

The first analysis runs on 2027-02-14. At about 11 weeks of live data, the expected
number of windows per asset is:

| Horizon | Windows (LV) | Use |
|---|---|---|
| 1h | ~1,850 | Confirmatory: H2, H3, H4 |
| 1d | ~77 (×3 assets, pooled) | Confirmatory with PR: H1 and H3 |
| 1w | ~11 | **Descriptive only**. No test is reported on LV 1w |

With n = 77, a DM test at 80 % power detects a mean loss difference of about 0.32 standard
deviations of the loss differential. Smaller differences on 1d live are reported as
"not detectable with this sample", not as "no difference".

## 6. Exclusions and missing data

- Void windows (section 2.3 of the protocol) are dropped for every model.
- A model with no forecast for a window is dropped from that window's paired comparisons.
  The share of missing forecasts per model is reported.
- A forecast issued with stale data (`stale_hours > 0`) is kept and scored, and the count is
  reported. Dropping it would reward outages.
- Live-job outages are listed with their dates in the paper.

## 7. Amendments

| Date | Change | Reason |
|---|---|---|
| — | — | — |
