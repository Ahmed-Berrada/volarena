# VolArena pre-registration

Version 1.0, frozen at go-live on 2026-11-29. The SHA-256 of this file is recorded in the
genesis ledger entry (PROTOCOL.md § 5.2). It changes only by dated, non-retroactive
amendment (section 8). The binding decisions are in [DECISIONS.md](DECISIONS.md); the
measurement rules are in [PROTOCOL.md](PROTOCOL.md).

Hypotheses, samples, tests and thresholds are fixed here before any live outcome exists,
so confirmatory results can be told apart from exploratory ones. Results computed before
the tag `protocol-v1.0` ([results-preliminary.md](results-preliminary.md)) are exploratory.

## 1. Research questions

1. When realized volatility is forecast strictly prospectively, do zero-shot time-series
   foundation models (TSFMs) beat properly specified econometric benchmarks?
2. Do two common shortcuts, a non-seasonal HAR benchmark at 1h and backtest periods that
   overlap pretraining, manufacture a TSFM win?

Thesis stated in advance (DECISIONS § 1): on clean data, TSFMs match but do not beat a
properly specified HAR. Closest prior work, arXiv 2607.05291, compares 9 zero-shot TSFMs
with 8 econometric models on 50 assets in backtest. VolArena adds a prospective live sample,
an intraday crypto horizon and a measured backtest-to-clean gap. Disclosed limits: one venue
(Binance spot) and three highly correlated assets.

## 2. Samples (ADR-011)

For each TSFM *m* with release date release_m (date of the pinned weights commit):

| Sample | Period | Role |
|---|---|---|
| BT_m | [2021-01-01, release_m) | Pseudo-out-of-sample, may overlap pretraining |
| PR_m | [release_m, 2026-11-29) | Pseudo-out-of-sample after release |
| LV | From the model's earliest live forecast | Confirmatory |

The samples do not overlap. Estimation for econometric models uses the rolling last 2 years
of the information set (from 2020-01-01). BT and PR use the live information and refit rules
(PROTOCOL § 3–4). The benchmark is evaluated on the same windows as each TSFM.

| TSFM | release_m | PR_m status |
|---|---|---|
| `chronos-2` | 2025-10-30 | Exploratory (computed before the tag) |
| `timesfm-2.5` | 2025-10-01 | Confirmatory-secondary if run with frozen code after the tag |
| `tirex` | 2025-05-26 | Confirmatory-secondary if run with frozen code after the tag |

## 3. Models

Every model forecasts total variance over [S, S + H) from the information set of S (rows up
to S − 2 h). Econometric models are refitted on the 168 h grid anchored at 2021-01-01
(PROTOCOL § 4). Model IDs are `name@version`, version 1.

| ID | Family | Specification (`models/classic.py`) |
|---|---|---|
| `rw` | naive | Mean hourly RV over the last H hours, times H |
| `ewma` | naive | EWMA of hourly RV, half-life 24 h (1h, 1d) or 168 h (1w), times H |
| `har` | econometric | Direct HAR on per-hour mean RV of the target window. Lags 1/24/168/720 h (1h) or 24/168/720 h (1d, 1w). OLS on the last 2 years of origins. Insanity filter |
| `log-har` | econometric | Same in logs; forecast exp(fit + σ²/2) · H (residual variance σ²) |
| `log-har-s` | econometric | Log-HAR plus hour-of-day dummies of the target hour (1h only) |
| `harq` | econometric | HAR plus RV₁·√RQ₁ (Bollerslev, Patton, Quaedvlieg 2016). Insanity filter |
| `garch` | econometric | GARCH(1,1), zero mean, Gaussian QMLE. 1h: last 2,160 hourly returns, 2 steps, step 2 used. 1d/1w: last 1,000 non-overlapping 24 h returns ending at S − 1 h; 1d = 1 step, 1w = sum of 7 steps. Returns of invalid hours are dropped, not zero-filled; a 24 h block with any invalid hour is dropped |
| `gjr-garch` | econometric | GJR-GARCH(1,1,1), otherwise identical |

**Insanity filter and fallback.** For `har` and `harq`, a forecast outside [min, max] of the
training targets, or ≤ 0, is replaced by the mean hourly RV of the last 30 days times H. Every
HAR and GARCH model uses the same fallback when its fit fails (too few observations) or a
feature is missing.

**TSFMs (ADR-009, `models/tsfm.py`), zero-shot, CPU, `torch.set_num_threads(4)`:**

| ID | Checkpoint and revision | Package |
|---|---|---|
| `chronos-2` | `amazon/chronos-2` @ `29ec3766d36d6f73f0696f85560a422f50e8498c` | `chronos-forecasting` |
| `timesfm-2.5` | `google/timesfm-2.5-200m-pytorch` @ `1d952420fba87f3c6dee4f240de0f1a0fbc790e3` | `timesfm[torch]==3.0.2` |
| `tirex` | `NX-AI/TiRex` @ `43ebaaff068c1390785c387b3e5178df3f4c92ca` | `tirex-ts==1.4.2` |

TiRex is included only if its licence permits publishing forecasts. The check recorded in
the `models/tsfm.py` docstring (2026-11-29, NXAI Community License at the pinned revision)
finds no restriction on publishing outputs for a non-commercial benchmark, so it is in
`tsfm_models()`. A model whose adapter is not working at go-live enters later by amendment
under this same specification.

- **Context.** 1h: log hourly RV, last 2,048 hours; 2 steps (gap hour, then target), step 2
  used. 1d: log of non-overlapping 24 h RV sums ending at S − 1 h, last 1,024 blocks, 1 step.
  1w: **direct**, log of non-overlapping 168 h sums ending at S − 1 h, last ≤ 256 blocks
  (minimum 52, else no forecast), 1 step. A block with at least 20/24 (1d) or 140/168 (1w)
  valid hours is rescaled from its observed hours; otherwise it is missing.
- **Missing values.** Invalid hours and missing blocks are linearly interpolated in log
  space, for every TSFM.
- **Mean forecast.** QLIKE is minimised by the conditional mean. On the grid
  uᵢ = (i − 0.5)/1000, i = 1…1000, Q(u) interpolates the model's native log-quantiles
  linearly in z = Φ⁻¹(u) (after repairing crossings); outside the outermost native levels
  (u_lo, u_hi) it uses a normal tail with slope
  s = (Q(u_hi) − Q(u_lo)) / (Φ⁻¹(u_hi) − Φ⁻¹(u_lo)). Forecast = mean of exp(Q(uᵢ))
  (`mean_from_quantiles`).
- **Stored quantiles.** Each TSFM record stores its native log-quantiles at 0.1…0.9 in
  field `q`.

**Gap alignment (ADR-010).** The 1d/1w TSFM and GARCH block forecasts cover
[S − 1 h, S + H − 1 h), because their blocks end at the information cutoff. The shift is one
hour and seasonally neutral (same set of hours of the day). It is part of the model
specification; the scored target stays [S, S + H).

**Planned, by amendment only.** Fine-tuned TSFMs (`*-ft`, family `tsfm-finetuned`: the two
best zero-shot TSFMs on BT 1h, LoRA-fine-tuned on 2020-01 → 2025-12 only); the `dvol`
implied-volatility benchmark for BTC and ETH (ADR-014, extension C).

## 4. Benchmark (ADR-008)

The benchmark is the econometric model with the lowest mean QLIKE ratio pooled across
assets on BT only: `log-har` at 1d and 1w, `log-har-s` at 1h. On 1h the seasonal model is
the strongest econometric model; beating a non-seasonal HAR would prove nothing.

## 5. Hypotheses and tests (ADR-012)

All tests use final `ok` QLIKE scores (PROTOCOL § 6), α = 0.05.

**Primary family (LV, 1d).** For each TSFM and asset:

- **H1 (superiority).** Two-sided DM test of equal QLIKE against the benchmark.
- **H1e (equivalence).** TOST with margin |log(mean QLIKE_TSFM / mean QLIKE_bench)| ≤ 0.05:
  equivalence holds if the 90 % stationary-bootstrap CI of the log ratio lies inside
  [−0.05, 0.05] (2,000 replications, mean block length n^(1/3), seed 20261130).
- H1 and H1e are each Holm-corrected over TSFMs × 3 assets. The thesis is supported if no
  TSFM beats the benchmark at the corrected level and equivalence holds.

**Secondary.** The same tests (a) on PR_m (status per section 2) and (b) pooled across
assets: the loss differential is averaged across assets per window, then tested by DM; the
bootstrap resamples common time blocks.

**H2.** At 1h, fine-tuned TSFMs beat the benchmark. One-sided DM (fine-tuned < benchmark),
LV windows after their entry. Tested only if fine-tuned models enter by amendment.

**H3 (contamination gap).** DiD on log QLIKE ratios:
[log(Q̄_m / Q̄_bench) on clean] − [log(Q̄_m / Q̄_bench) on BT_m], clean = PR_m and LV
separately, at 1h and 1d. Positive means the TSFM loses relative accuracy on clean data.
95 % CI from a moving-block bootstrap of each sample independently, block length counted in
observations. Placebo: the same DiD inside BT, [2021-01-01, 2024-01-01) versus
[2024-01-01, release_m); expected near zero. The minimum detectable effect is reported.

**H4 (stress).** Econometric models lose less accuracy than TSFMs in stress. Stress is
defined **ex ante**: the benchmark's forecast exceeds the 90th percentile of same-horizon
realized RV over the windows closed in the preceding 365 days. Statistic: per model, log of
mean QLIKE stress / normal, DiD TSFM versus benchmark, same bootstrap as H3. Ex post stress
(realized RV above that percentile) and weekend windows (start on Saturday or Sunday UTC,
1h and 1d) are descriptive.

**HAC.** Newey–West lag = max(⌊4(n/100)^(2/9)⌋, h − 1, 24) for contiguous 1h series and
⌈24/step⌉ instead of 24 when a 1h series keeps every step-th window; the plain rule at 1d
and 1w. Block-bootstrap p-values are reported as robustness.

**Robustness set.** DM on QLIKE winsorized at 1/99 %; Patton (2011) family with
b ∈ {−2 (QLIKE), −1, 0 (MSE)}; Wilcoxon signed-rank; log-RV MSE (descriptive). Level MSE is
robustness only.

**Descriptive.** Model Confidence Set (10 %, T_max, PROTOCOL § 6) for every (asset,
horizon, sample). 1d 99 % VaR = q·√F with q from the normal and the standardized t₅, returns
= sum of hourly `ret`, Kupiec and Christoffersen tests; TSFM log-RV quantile coverage at
0.1/0.5/0.9 and pinball loss (ADR-013, secondary).

## 6. Schedule and power

| Date | Analysis |
|---|---|
| 2027-02-14 | Interim look, descriptive only, no test reported as confirmatory |
| 2027-12-01 | Confirmatory LV analysis (≈ 365 days) |

| Horizon | LV windows per asset at interim | at 2027-12-01 | Use |
|---|---|---|---|
| 1h | ≈ 1,850 | ≈ 8,700 | H2, H3, H4 |
| 1d | ≈ 77 | ≈ 365 | H1, H1e, H3 |
| 1w | ≈ 11 | ≈ 52 | Descriptive only |

Power is stated in advance: at n = 77 the 1d MDE is ≈ 0.37 standard deviations of the loss
differential, and power for the ≈ 0.07σ effect seen in exploratory data is ≈ 10 %. The MDE
scales as 1/√n (≈ 0.17σ at n = 365). Differences below the MDE are reported as "not
detectable with this sample", not as "no difference"; H1e is the test of "no difference".

## 7. Exclusions and missing data

- `void`, `late`, `unproven` and provisional scores are excluded from every test; their
  counts are reported.
- A model with no forecast for a window is dropped from that window's paired comparisons.
  The share of missing forecasts per model is reported.
- Windows skipped for staleness (`stale_hours > 3`) have no forecast from any model.
  Forecasts with 1–3 stale hours are kept and scored; their count is reported.
- Live-job outages are listed with their dates.

## 8. Amendments

| Date | Change | Reason |
|---|---|---|
| 2026-11-29 | v1.0 frozen at go-live | Genesis ledger entry |
| 2026-11-29 | **A2.** `dvol@1` (Deribit implied volatility, BTC and ETH) is added as a market benchmark. It is reported in every table and in the MCS. It is not part of the H1 family. Its BT/PR evaluation uses Deribit history from 2021-03-24 | Extension C (DECISIONS § 1, ADR-014) |
| 2026-11-29 | **A4.** Primary family moves to 1h. Group-sequential design: looks at days 90–365, O'Brien–Fleming spending, calibrated boundaries (×1.15 DM, ×1.20 equivalence). Margins in fixed sequence 0.10 then 0.05. Non-binding futility. No separate interim; first confirmatory look 2027-02-27. Full text below and in [POWER.md § 6](POWER.md) | Pre-live power study: 1d cannot reach power, the DM over-rejects under heavy tails, 0.05 alone is unreachable within two years |
| 2026-11-29 | **A5.** H2 recipe, fixed before any fine-tuning run and before the 1h BT ranking was available. H2 applies to the TSFMs whose package ships a documented forecasting fine-tuning API. On this date that is only Chronos-2 (`Chronos2Pipeline.fit`). TimesFM 2.5 has none and TiRex's trainer is not for forecasting, so H2 tests one model. Model `chronos-2-ft@1`, family `tsfm-finetuned`, 1h only. Base: `amazon/chronos-2` rev `29ec3766`. LoRA (library default config), learning rate 1e-5, 1,000 steps, batch 64, context 2048, prediction length 2, seed 20261130. Training inputs: log hourly RV of BTC, ETH and SOL from 2020-01-01 to 2025-12-31 (invalid hours interpolated in log space as in ADR-009); no validation set. Inference spec identical to ADR-009 at 1h. Evaluation: holdout 2026-01-01 to 2026-11-28 (confirmatory-secondary), then LV from its first issued window. Test: one-sided DM, fine-tuned < log-har-s, α = 0.05. The checkpoint is published as a GitHub Release asset and pinned by SHA-256 in code | Makes H2 testable without hyperparameter search on test data. The recipe follows the library's LoRA guidance |
| 2026-11-29 | **A6.** Moirai-2 and TTM r2 are added as a **secondary family**. They are tested with the same procedures, under a separate Holm correction. Their PR samples (from 2025-11-04 and 2024-10-08) are confirmatory-secondary. The primary H1 family of A4 is unchanged (3 TSFMs × 3 assets, α/9) | Adding them to the primary family would change the frozen boundaries |
| 2026-11-30 | **A8.** TTM's PR results are reclassified as **exploratory**. Its fixed bias-correction constants S2 (A6) were estimated on BTC 2020-01-01 to 2025-12-31, which overlaps its PR sample (from 2024-10-08). The constants are not changed: TTM's live forecasts keep the A6 specification, so its LV sample stays clean. The MCS uses naive and econometric benchmarks only, plus the TSFM under test: the coverage of `dvol` (from 2021-03) and of fine-tuned models must not change the paired sample. Risk rows for non-TSFM models use the common-window start (the latest primary release) | Found by an independent code review before any live look |


### Amendment A4, full text

> **Amendment A4 (2026-11-29, before any live outcome is analysed). At this date three
> 1h windows had closed; the provisional scores of the first one (17:00–18:00 UTC) were
> displayed once on the operator's terminal and on the public leaderboard. The design below
> was derived from backtest and post-release data only and does not use them.** Based on the pre-live power study (docs/POWER.md,
> scripts/power_study.py), which shows that the 1d family cannot reach adequate power
> (|θ| = 0.10 needs about 6,000–12,000 days) and that the HAC DM over-rejects at 1d
> under the observed tails:
> 1. The primary family for H1 and H1e moves from **1d to 1h** (LV, benchmark log-har-s).
>    1d H1/H1e become secondary: a single analysis at day 365, reported as underpowered,
>    with block-bootstrap p-values. 1w stays descriptive.
> 2. **Group-sequential design.** Looks at days 90, 120, …, 330 and 365 after
>    2026-11-29 for H1. Equivalence looks continue monthly to day 730. No confirmatory
>    statement before day 90. H1: two-sided DM, Lan–DeMets O'Brien–Fleming-type spending
>    of the Holm level α_i over 365 days. Reject when |t| ≥ 1.15·c_k. H1e: repeated CI
>    θ̂ ± 1.20·e_k·SE with e_k the O'Brien–Fleming-type constants for level 2α_i over 730
>    days. Equivalence holds when the interval lies inside the margin. The factors 1.15 and
>    1.20 are fixed simulation calibrations and are never re-estimated.
> 3. **Margins.** Fixed sequence: m = 0.10 (confirmatory), then m = 0.05 at the same looks.
>    0.05 remains the target. With it alone, equivalence is not reachable within two years.
> 4. **Futility, non-binding.** From half of each arm's horizon on, an arm closes when its
>    conditional power is below 10 % (DM: current trend; equivalence: assuming θ = 0
>    afterwards). If both arms close, the result is "inconclusive".
> 5. Holm over TSFMs × 3 assets applies at every look. A rejected hypothesis passes its
>    level on (graphical sequential Holm). There is no separate interim look: the
>    looks above replace both the 2027-02-14 interim and the 2027-12-01 analysis.
