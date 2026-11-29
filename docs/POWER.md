# Power and sequential design for the live analysis

Computed on 2026-11-29 (live start), before any live outcome was analysed. Script:
`scripts/power_study.py` (fixed seeds, about 9 minutes). Inputs: Chronos-2 against the pre-registered benchmark (log-har-s at 1h,
log-har at 1d and 1w) on PR (2025-11-01 to 2026-11-27; 1h keeps every 7th hour) and on BT
1d (2021–2025).

## 1. Method

- **Effect.** θ = log(mean QLIKE_TSFM / mean QLIKE_bench), the H1e scale. A true θ is
  imposed by multiplying every TSFM loss by c = e^θ · mean(L_bench) / mean(L_TSFM). This
  keeps tails and dependence, and keeps QLIKE positive (a shift of d would not). θ < 0 means the TSFM is better.
- **Resampling.** Stationary bootstrap of the real paired windows (mean block T^(1/3)),
  2,000 paths per series. Series: BTC, ETH, SOL and pooled (TSFM and benchmark losses
  averaged across assets per window, common time blocks).
- **Tests.** DM: HAC t with the pre-registered Newey–West lag, HLN factor, t(n−1). TOST:
  delta-method HAC CI of θ. It matches the pre-registered 90 % bootstrap CI to within
  0.01 at 1h and 0.04 at 1d (the script prints both).
- **Multiplicity.** With three TSFMs live, Holm runs over 9 tests, so the worst-case
  level is α/9 = 0.0056. Results at α/3 are in the script output. They need about 20 % fewer
  days.
- **1h information.** Live 1h is contiguous (24 windows a day), while PR 1h keeps every
  7th hour. On BT 1h baseline pairs against log-har-s, one live day carries the
  information of f = 18.8 PR windows (median of 12 pairs; minimum 12.2; 24 would mean no
  intraday correlation). 1d = 1 window a day, 1w = 1/7.

## 2. The loss differential

| Horizon, source | n | θ̂ pooled | excess kurtosis | ACF(1) | n_eff/n | σ_θ | SE(θ̂) at 365 days |
|---|---|---|---|---|---|---|---|
| 1h PR | 1,341 | +0.031 | 180–200 | 0.02–0.04 | 0.90 | 2.10 | 0.025 |
| 1d PR | 392 | −0.092 | 80–90 | 0.00–0.04 | 0.95 | 2.89 | 0.151 |
| 1d BT | 1,819 | −0.104 | 280–690 | ≈ 0 | 0.98 | 1.98 | 0.103 |
| 1w PR | 55 | +0.247 | 27–44 | −0.05 | 1.2 | 1.09 | 0.152 |

σ_θ is the per-window long-run SD of θ̂ (SE = σ_θ/√n). Autocorrelation is negligible. The
problem is the tails: the top 1 % of windows carry 20–40 % of the absolute deviation of d.
At 1d, a year of data leaves the SE of θ̂ three times wider than the ±0.05 margin.

**Small-sample bias.** With these tails the HAC DM over-rejects, almost entirely in one
direction: samples that miss the rare TSFM blow-ups show a spurious TSFM win. Simulated
null rejection rates at a nominal α/9 = 0.0056 (pooled):

| Live days | 7 | 30 | 90 | 365 |
|---|---|---|---|---|
| 1h | 0.074 | 0.047 | 0.021 | 0.011 |
| 1d (PR) | — | 0.058 | 0.140 | 0.059 |

At 1d the DM is 10× too liberal after a year. An early "TSFM wins" is likely noise.

## 3. Fixed-n power (pooled, α/9, 80 % target)

Analytic days needed (normal approximation, HAC variance):

| Horizon | DM \|θ\| = 0.10 | DM \|θ\| = 0.20 | EQ m = 0.05, θ = 0 | EQ m = 0.10, θ = 0 |
|---|---|---|---|---|
| 1h | 380 | 118 | 1,369 | 341 |
| 1d (PR / BT) | 12,425 / 6,254 | 3,541 / 1,965 | 48,913 / 22,874 | 12,240 / 5,704 |
| 1w | 15,760 | 5,487 | 48,958 | 12,208 |

Simulated (bootstrap) rejection rates:

| Horizon, days | DM θ = −0.10 | DM +0.10 | DM −0.20 | DM +0.20 | EQ m=0.05, θ=0 | EQ m=0.10, θ=0 |
|---|---|---|---|---|---|---|
| 1h, 90 | 0.37 | 0.07 | 0.93 | 0.77 | 0 | 0 |
| 1h, 180 | 0.61 | 0.35 | 1.00 | 1.00 | 0 | 0.20 |
| 1h, 365 | 0.90 | 0.84 | 1.00 | 1.00 | 0 | 0.84 |
| 1h, 730 | 1.00 | 1.00 | 1.00 | 1.00 | 0.21 | 1.00 |
| 1h, 1,095 | 1.00 | 1.00 | 1.00 | 1.00 | 0.61 | 1.00 |
| 1d PR, 365 | 0.12 | 0.03 | 0.24 | 0.02 | 0 | 0 |
| 1d PR, 1,825 | 0.17 | 0.04 | 0.69 | 0.39 | 0 | 0 |
| 1w, 365 | 0.26 | 0.02 | 0.34 | 0.00 | 0 | 0 |

The 1d and 1w figures largely reflect the size distortion.
Answerability: **1h** answers H1 within a year for |θ| ≥ 0.10, and H1e at a 0.10 margin
within one to two years. The 0.05 margin needs about four years at any horizon. **1d**
cannot answer H1 or H1e in any realistic time: |θ| = 0.10 needs about 17–34 years.
**1w** is descriptive.

## 4. Recommended sequential plan

**Primary horizon: 1h** (amendment below). The 1d family becomes secondary, with one
analysis at day 365 that is labelled underpowered.

- **Looks.** Days 90, 120, …, 330 and 365 for DM. Equivalence looks continue monthly to
  day 730. No confirmatory look before day 90 (≈ 2,160 windows per asset).
- **H1 (DM arm).** Two-sided, Lan–DeMets O'Brien–Fleming-type spending of α_i (Holm
  level; α/9 worst case) over 365 days. Reject when
  |t| ≥ κ·c_k with κ = 1.15. κ was calibrated so that the simulated null rejection is
  ≤ α_i on every series (1.127 at f = 18.8; 1.33 in the f = 12.2 worst case).
- **H1e (equivalence arm).** Repeated confidence intervals: θ̂ ± κ_e·e_k·SE, with e_k
  the O'Brien–Fleming-type constants for level 2α_i over 730 days and κ_e = 1.20
  (calibrated so that P(equivalence | θ = ±m) ≤ α_i). Margins form a fixed sequence:
  m = 0.10 first, then m = 0.05 at the same looks. Nested margins need no extra alpha.
- **Futility (non-binding).** From half of each arm's horizon on, an arm closes when
  conditional power is below 10 %. For DM this uses the current trend. For equivalence
  it assumes θ = 0 from then on. When both arms close, the result is "inconclusive".
  Futility never rejects, so it cannot inflate the type-I error.
- **Holm across 9 tests.** Each hypothesis has its own boundaries. A rejection passes its
  level on (graphical sequential Holm, Maurer & Bretz 2013).

Boundaries at α/9 (multiply by κ = 1.15 for DM and κ_e = 1.20 for the RCI):

| Day | Date | DM c_k | RCI e_k | | Day | Date | RCI e_k |
|---|---|---|---|---|---|---|---|
| 90 | 2027-02-27 | 5.58 | 7.23 | | 390 | 2027-12-24 | 3.60 |
| 120 | 2027-03-29 | 4.84 | 6.26 | | 450 | 2028-02-22 | 3.34 |
| 180 | 2027-05-28 | 4.00 | 5.13 | | 480 | 2028-03-23 | 3.24 |
| 240 | 2027-07-27 | 3.48 | 4.48 | | 540 | 2028-05-22 | 3.06 |
| 270 | 2027-08-26 | 3.28 | 4.26 | | 600 | 2028-07-21 | 2.92 |
| 330 | 2027-10-25 | 3.00 | 3.93 | | 660 | 2028-09-19 | 2.80 |
| 365 | 2027-11-29 | 2.87 | 3.81 (day 360) | | 730 | 2028-11-28 | 2.68 |

**Operating characteristics** (pooled, α/9, calibrated, m = 0.10, live start
2026-11-29):

| True θ | P(DM rejects) | P(equivalence) | Median stop (days) | Median decision date |
|---|---|---|---|---|
| −0.20 | 1.00 | 0 | 120 | 2027-03-29 |
| +0.20 | 1.00 | 0 | 210 | 2027-06-27 |
| −0.10 | 0.80 | 0 | 270 | 2027-08-26 |
| +0.10 | 0.64 | 0 | 330 | 2027-10-25 |
| ±0.05 | 0.06–0.19 | 0.35–0.40 | 630 | 2028-08-20 |
| +0.03 | 0.01 | 0.79 | 570 | 2028-06-21 |
| 0 | 0.004 | 0.98 | 480 | 2028-03-23 |

Per asset, ETH is the slowest (θ = −0.10: 0.67; +0.10: 0.41; P(equivalence | θ = 0) =
0.91), SOL the fastest. With 0.05 as the only margin, equivalence has probability 0 within
two years and 0.41 within three (median 960 days). In the f = 12.2 worst case (κ = 1.33),
power at θ = −0.10 falls to 0.43.

**Earliest credible decision.** A large difference (|θ| ≥ 0.2) would show at the day-120
look (2027-03-29) or by mid-2027. A 10 % difference would show between August and
November 2027. If the PR estimate (θ̂ ≈ +0.03 at 1h) is close to the truth, the DM arm
closes for futility at about day 210 (mid-2027), and equivalence at 0.10 is declared at a
median of 2028-03-23 to 2028-06-21.

## 5. Limits

Populations are one PR year and BT; live tails may be heavier. f comes from baseline
pairs (worst case reported). TimesFM-2.5 and TiRex are assumed to behave like Chronos-2.
κ is fixed now and is never re-estimated on live data.

## 6. Protocol amendment (text for PREREGISTRATION.md, section 8)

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
