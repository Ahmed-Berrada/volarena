---
title: "Three Shortcuts That Manufacture a Foundation-Model Win: A Live, Pre-Registered Benchmark of Realized-Volatility Forecasts"
author:
  - Ahmed BERRADA
date: "Draft, 30 November 2026"
abstract: |
  Zero-shot time-series foundation models (TSFMs) are increasingly reported to match or beat
  econometric models at forecasting financial volatility. We argue that three evaluation
  shortcuts can manufacture such a result: a benchmark without intraday seasonality, a
  backtest period that may overlap pretraining, and a sample period whose start date
  decides whether a rare tail event is in or out. We describe VolArena, a live benchmark that
  forecasts the realized variance of BTC, ETH and SOL (Binance spot) at 1h, 1d and 1w with
  fourteen live models, including five zero-shot TSFMs and Deribit implied volatility. Every
  forecast is hash-chained and timestamped by two RFC 3161 authorities before its window
  opens, and the tests and a calibrated group-sequential design were pre-registered.
  Frozen-code pre-live backtests show all three mechanisms at work. On a common post-release
  window (2025-11-04 to 2026-11-28, 1,331 hourly windows per asset), dropping hour-of-day
  terms raises Log-HAR's 1h QLIKE by 10–20 %, and every TSFM beats that non-seasonal model on
  every asset. Against the seasonal benchmark, the four probabilistic TSFMs still win on BTC
  and SOL (QLIKE ratios 0.76–0.92, lower loss in 56–60 % of hours), only Chronos-2 wins on
  ETH, and TTM, a point forecaster, loses in most hours. A single hour, the crash of
  2025-10-10, moves TimesFM 2.5's BTC ratio from 0.84 to 1.22, so per-model samples that
  start before or after it give opposite rankings. A backtest-to-clean
  difference-in-differences cannot isolate contamination: its placebo fails on 7 of 15 daily
  series. After Holm correction, the pre-registered post-release tests find TSFM wins only
  at 1h, for Chronos-2 on BTC and SOL (exploratory) and Moirai-2 on BTC. The live test is
  ongoing (first look: 27 February 2027). Deribit implied variance loses on QLIKE,
  as a volatility risk premium implies, but carries information beyond the benchmark at 1d.
keywords: [realized volatility, foundation models, forecast evaluation, pre-registration, QLIKE, Diebold–Mariano, group-sequential tests, cryptocurrency]
bibliography: refs.bib
link-citations: true
numbersections: true
geometry: margin=1in
fontsize: 11pt
---

<!--
Status: draft. Every number carries an HTML comment naming the file it comes from.
Pre-live numbers are from docs/results-v1.md (frozen code, regenerated after the window-
spacing fix, see Reproducibility). Remaining placeholders [[RESULTS: ...]] are filled from the
live looks (`volarena look`). HTML comments are dropped by pandoc.
Abstract sources: docs/results-v1.md (common-window table; tail-sensitivity table; H3 table;
PR main table); "10–20 %" computed from results/v1 CSVs (see Section 7.1).
-->

# Introduction

Time-series foundation models (TSFMs) forecast new series without task-specific training,
and realized variance, persistent and observed at high frequency, is a natural target.
Recent studies compare zero-shot TSFMs with HAR-type models [@corsi2009] on daily realized
volatility [@brini2026; @goel2025], and pre-registered evaluations have begun to appear for
index futures [@upadhyay2026]. The results are mixed, and the comparisons are backtests.

This paper asks how much of an apparent TSFM advantage is produced by the way the
comparison is set up. We identify three shortcuts.

1. **A non-seasonal benchmark at intraday horizons.** Intraday volatility has a strong
   hour-of-day pattern [@andersen1997] that a HAR model without hour-of-day terms cannot
   represent and a TSFM with a long hourly context can.
2. **Backtest periods that may overlap pretraining.** A TSFM evaluated on years that may be
   in its training corpus is not evaluated out of sample [@meyer2025leakage].
3. **The sample period, under heavy-tailed losses.** The QLIKE loss [@patton2011] is the
   standard robust loss for variance forecasts, but its differentials have excess kurtosis
   in the hundreds. A single crash hour can decide a ranking, and whether a sample contains
   it depends on a start date often set by convention, such as a model's release date. The
   same tails make the Diebold–Mariano (DM) test [@diebold1995; @harvey1997] over-reject in
   short samples, mostly towards a spurious TSFM win.

VolArena is a benchmark built to avoid all three. Its stated thesis, recorded before go-live,
is that *on clean data, TSFMs match but do not beat a properly specified HAR*.
<!-- source: docs/DECISIONS.md §1; docs/PREREGISTRATION.md §1 -->
The live ledger is the credibility argument, not the thesis.

**Contributions.**

- A live, prospective benchmark of realized-variance forecasts for three crypto assets at
  1h, 1d and 1w, with fourteen live models, including five zero-shot TSFMs from five
  developers, implied volatility, and a fine-tuned TSFM with a frozen recipe (Section 5).
  Every forecast carries third-party proofs of timing (Section 4), and the tests follow a
  pre-registered group-sequential design (Section 6).
- Evidence on shortcut 1. On a common post-release window, seasonality is worth 10–20 % of
  1h QLIKE. Against non-seasonal Log-HAR, all five TSFMs win on every asset; against the
  seasonal benchmark, every ETH win except Chronos-2's disappears (Section 7.1).
- Evidence on shortcut 3, which we regard as the main pre-live finding. Per-model
  post-release samples that start before the crash of 2025-10-10 show TimesFM 2.5 and TiRex
  losing to the benchmark at 1h (QLIKE ratios 1.05–1.28). Without that one hour, their BTC
  ratio is 0.84–0.85 and their SOL ratio 0.92, the same pattern as the models whose samples
  start after it (Section 7.2). The sample period alone can manufacture or erase a TSFM win.
  <!-- source: docs/results-v1.md (tail sensitivity table) -->
- A negative result on shortcut 2. A difference-in-differences (DiD) between backtest and
  post-release relative accuracy does not isolate contamination, because a placebo DiD
  between two pre-release periods excludes zero on 7 of 15 daily series (Section 7.4).
  <!-- source: docs/results-v1.md (H3 table, PR) -->

The confirmatory results do not exist yet; placeholders mark where they will go. Every
number is traceable to a dated file in the project repository.

# Related work

**Volatility forecasting and comparison.** HAR [@corsi2009] remains a hard benchmark; HARQ
[@bollerslev2016harq] lets persistence depend on realized quarticity, and GARCH
[@bollerslev1986] and GJR [@glosten1993] are the return-based alternatives. Our realized
variance uses the subsampling idea of @zhang2005. @patton2011 shows that QLIKE and MSE rank
variance forecasts consistently under a noisy unbiased proxy, QLIKE more robustly. We use the
DM test with a Newey–West variance [@newey1987] and the Model Confidence Set (MCS) of
@hansen2011mcs with the stationary bootstrap [@politis1994].

**TSFMs for volatility and finance.** @brini2026 compares nine zero-shot TSFMs with eight
econometric models on realized volatility of 50 assets at 1, 5 and 22 days and finds that
TSFMs generally do not beat them, with TTM narrowly ahead of Log-HAR on QLIKE. @goel2025
find that TimesFM needs incremental fine-tuning to beat econometric benchmarks.
@upadhyay2026 report a pre-registered evaluation on intraday index futures and find no skill
beyond a no-change baseline once misleading metrics are removed. VolArena differs in three
ways: the sample is prospective and live, the main horizon is intraday (1h), and the
benchmark at that horizon is seasonal.

**Leakage and live evaluation.** @meyer2025leakage describe two leakage channels in TSFM
evaluation: direct train–test overlap, and temporal overlap between correlated series.
Live benchmarks close both. TS-Arena
[@meyer2025tsarena] is a live pre-registration platform, so far mainly for energy series;
LiveHouse-TS [@wen2026livehouse] evaluates TSFMs on data arriving after their release;
Bittensor's Synth subnet scores live crypto price distributions. VolArena does not claim to
be the first live benchmark. It is narrower: realized variance, QLIKE, econometric
benchmarks specified for each horizon, and third-party timestamps on every forecast.

# Data and target

**Venue and assets.** All series come from Binance spot (BTCUSDT, ETHUSDT, SOLUSDT):
history from the public archive, live bars from the public API. The venue never switches.
<!-- source: docs/PROTOCOL.md §2.1; docs/DECISIONS.md ADR-002 -->

**Hourly realized variance.** Let $p_{h,m}$ be the log price at minute $m \in \{0,\dots,60\}$
of UTC hour $h$, where the price at instant $t$ is the close of the 1-minute bar that opened
at $t-1$ min. Missing minutes are forward-filled (zero return). For each grid offset
$k \in \{0,\dots,4\}$ with $J_k$ complete 5-minute steps inside the hour,
$$
\mathrm{RV}_h = \frac{1}{5}\sum_{k=0}^{4} \frac{60}{5J_k}
\sum_{j=0}^{J_k-1}\bigl(p_{h,k+5(j+1)} - p_{h,k+5j}\bigr)^2 .
$$
The factor $60/(5J_k)$ rescales offsets whose grid covers fewer than 60 minutes. We also
store the realized quarticity (offset-0 grid, for HARQ) and the hourly log return. An hour
is *valid* iff at least 54 of its 60 one-minute bars were received.
<!-- source: docs/PROTOCOL.md §2.2; src/volarena/data/hourly.py; src/volarena/config.py -->

**Window target.** A window is the half-open UTC interval $[S, S+H)$ with $H \in \{1, 24,
168\}$ hours; 1d windows start at 00:00 and 1w windows on Monday 00:00. The target is
$\mathrm{RV}_{[S,S+H)} = \sum_{h\in[S,S+H)} \mathrm{RV}_h$. A window is *void* for every
model, so that comparisons stay paired, if any hour is invalid or missing, or if its RV is
below $10^{-12}$.
<!-- source: docs/PROTOCOL.md §2.3, §3; docs/DECISIONS.md ADR-003 -->

**Late data.** A daily run recomputes the last three UTC days from the archive, which is
authoritative, and logs every change publicly. Scores are *final* 72 h after the window
closes, and only final scores enter tests. No price data is published.
<!-- source: docs/PROTOCOL.md §2.4, §9 -->

# Live protocol

## Windows, information rule and issuance

A forecast for window $S$ may use hourly rows that *ended* at or before $S - 1$ h. The hour
$[S-1\,\mathrm{h}, S)$ leaves time to compute, publish and timestamp the forecast. The
information set is reindexed to end exactly at $S - 2$ h, with missing hours appended as
invalid rows; if more than three trailing hours are invalid, the window is skipped for every
model.
<!-- source: docs/PROTOCOL.md §3; src/volarena/windows.py -->

A run at time $t$ may issue for $S$ only if $S - 1\,\mathrm{h} \le t < S - 15$ min; runs at
minutes 8, 23 and 38 give each window three chances, and nothing is reissued. Before the
ledger append and again before `git push`, a clock guard drops any record whose window opens
within 2 minutes, so a forecast that cannot be published in time is not issued.
<!-- source: docs/PROTOCOL.md §3; docs/DECISIONS.md ADR-004 -->

Backtests use the same code path. Econometric models are refitted on one grid of origins,
anchored at 2021-01-01 00:00 UTC every 168 h: for window $S$, a model is fitted on the
information set of the latest grid origin $\le S$ and predicts on that of $S$. Live and
backtest therefore produce identical forecasts for the same $S$.
<!-- source: docs/PROTOCOL.md §4; docs/DECISIONS.md ADR-008 -->

## Ledger and proofs of timing

Each issuing run appends its forecasts as canonical JSON lines to a daily file and one
entry $e_i$ to `live/ledger.jsonl`, with fields `seq`, `issued_at`, `file`, `first_line`,
`n_lines`, `batch_sha256`, `prev` and `hash`, where `prev` is the previous entry's `hash` and `hash` is the SHA-256 of the canonical
entry without it. Records hold the forecast, the window, the issue time, the last
information row and the code commit; TSFM records also hold log-quantiles at 0.1–0.9. The
genesis entry carries the SHA-256 of the protocol, the pre-registration and the decision
record. Live state lives on an orphan branch `live`; verification commands, run before every
push and daily in CI, check the chain, the schema, the minimum lead, and that every past
ledger in the git history is a prefix of the current one.
<!-- source: docs/PROTOCOL.md §5.1–5.3; docs/DECISIONS.md §7 -->

Git commit dates can be forged. After each append, the job therefore requests an RFC 3161
token [@rfc3161] over the entry `hash` from two independent time-stamping authorities
(`freetsa.org`, `timestamp.digicert.com`); a token on entry $i$ also dates every earlier
entry. Amendment A1 adds a
Sigstore attestation [@newman2022sigstore] of the ledger and forecast files in the Rekor
transparency log on every publishing run, and a daily OpenTimestamps anchor of the ledger
head in Bitcoin [@opentimestamps].
<!-- source: docs/PROTOCOL.md §5.4, §8 amendment A1; docs/DECISIONS.md ADR-005 -->

**Validity rule.** A forecast is *valid* iff its entry is in the append-only chain and at
least one verified RFC 3161 timestamp is earlier than $S$; Rekor and OpenTimestamps are
additional evidence. Each score gets a status: `late` (issued at or after $S$, not scored),
`void` (not scored), `unproven` (no verified timestamp before $S$; shown, excluded from
tests) or `ok`. Only final `ok` scores enter tests. Forecasts are published in clear before
their windows open.
<!-- source: docs/PROTOCOL.md §5.5, §6, §7, §8 -->

**Operations report.** Missing forecasts bias a live comparison if they line up with the
outcome, and exchange APIs tend to fail during crashes, the windows that decide QLIKE
(Section 7.2). The command `volarena live-report` therefore publishes, per horizon, model
and asset, the windows expected and issued; the gaps, i.e. windows for which no model
issued; whether the 1h gaps fall on volatile hours (their realized RV against the asset's
median hourly RV over the live period); the number of RFC 3161 tokens per ledger entry; and
the lead time between issuance and window open. On 2026-11-30 there had been no gap since
the first live window (2026-11-29 17:00 UTC), all 21 ledger entries carried two tokens, and
the shortest lead was 19 minutes (median 49). Section 7.7 describes the live sample.
<!-- source: `volarena live-report` run on 2026-11-30 against the live state (sections "Gaps", "Proofs and lead times"); src/volarena/operations.py -->

# Models

Every model forecasts the total variance over $[S, S+H)$ from the information set of $S$.
Fourteen models run live, and a fine-tuned model enters once its checkpoint is published:

- *Naive:* `rw` (mean hourly RV over the last $H$ hours, times $H$) and `ewma` (half-life
  24 h at 1h and 1d, 168 h at 1w).
- *Econometric:* `har` (direct HAR on the per-hour mean RV of the target window), `log-har`
  (HAR in logs; benchmark at 1d and 1w), `log-har-s` (Log-HAR plus 23 hour-of-day dummies of
  the target hour; benchmark at 1h), `harq` (HAR plus
  $\mathrm{RV}^{(1)}\sqrt{\mathrm{RQ}^{(1)}}$), and `garch`, `gjr-garch` (zero mean, Gaussian
  QMLE).
- *Zero-shot TSFMs:* `chronos-2`, `timesfm-2.5`, `tirex` (primary family) and `moirai-2`,
  `ttm` (secondary family, isolated environments, amendment A6).
- *Market:* `dvol`, Deribit DVOL implied volatility, BTC and ETH only (A2).
- *Fine-tuned:* `chronos-2-ft`, LoRA recipe frozen in A5, 1h only.
<!-- source: README.md "Models"; docs/PREREGISTRATION.md §3, amendments A2, A5, A6 -->

**HAR family.** Let $\overline{\mathrm{RV}}^{(k)}_S$ be the mean hourly RV over the last $k$
hours of the information set of $S$, with $k \in \{1, 24, 168, 720\}$ at 1h and
$\{24, 168, 720\}$ at 1d and 1w, and $y_S = \mathrm{RV}_{[S,S+H)}/H$. The seasonal benchmark
at 1h is
$$
\begin{aligned}
\log y_S &= \beta_0 + \sum_{k} \beta_k \log \overline{\mathrm{RV}}^{(k)}_S
+ \sum_{j=1}^{23}\gamma_j\,\mathbb{1}\{\mathrm{hour}(S) = j\} + \varepsilon_S,\\
F_S &= H\exp\bigl(\hat y_S + \hat\sigma^2_\varepsilon/2\bigr),
\end{aligned}
$$
estimated by OLS on the last two years of origins. The lognormal correction was kept
deliberately; switching to a smearing estimator after seeing results was rejected. Level
models fall back to the 30-day mean when a forecast is implausible or a fit fails.
<!-- source: docs/PREREGISTRATION.md §3; docs/DECISIONS.md ADR-008; src/volarena/models/classic.py -->

**Benchmark selection.** The benchmark is the econometric model with the lowest pooled QLIKE
*on the backtest sample only*.
<!-- source: docs/PREREGISTRATION.md §4; docs/DECISIONS.md ADR-008 -->

**Zero-shot TSFMs.** The models are Chronos-2 [@ansari2025chronos2], TimesFM 2.5
[@das2024timesfm; @timesfm25card], TiRex [@auer2025tirex], Moirai 2.0 [@liu2025moirai2] and
Tiny Time Mixers r2 [@ekambaram2024ttm]. Table 1 gives the pinned checkpoints. The release
date is the date of the pinned weights commit, or the package release for Moirai-2; it
starts each model's post-release sample (Section 6.2).
<!-- source: docs/PREREGISTRATION.md §3, amendment A6; src/volarena/models/tsfm.py, legacy.py -->

| Model | Checkpoint @ revision | Released | Package |
|---|---|---|---|
| `chronos-2` | `amazon/chronos-2` @ `29ec3766` | 2025-10-30 | `chronos-forecasting` |
| `timesfm-2.5` | `google/timesfm-2.5-200m-pytorch` @ `1d952420` | 2025-10-01 | `timesfm[torch]==3.0.2` |
| `tirex` | `NX-AI/TiRex` @ `43ebaaff` | 2025-05-26 | `tirex-ts==1.4.2` |
| `moirai-2` | `Salesforce/moirai-2.0-R-small` @ `30f43ff0` | 2025-11-04 | `uni2ts==2.0.0` |
| `ttm` | `ibm-granite/granite-timeseries-ttm-r2` (three branches pinned) | 2024-10-08 | `granite-tsfm==0.3.12` |

: Zero-shot TSFM checkpoints (full revision hashes in the pre-registration).

*Input.* At 1h the context is the log hourly RV of the last 2,048 hours; the model forecasts
the gap hour and the target hour, and the second step is used. At 1d and 1w the context is
the log of non-overlapping 24 h or 168 h RV sums ending at $S-1$ h, and the forecast is one
direct step, a seasonally neutral one-hour shift of the target. Invalid hours are linearly
interpolated in log space under one rule for every model.
<!-- source: docs/PREREGISTRATION.md §3; docs/DECISIONS.md ADR-009, ADR-010 -->

*From quantiles to a mean.* QLIKE is minimised by the conditional mean of the variance, not
by its median, so a mean must be derived from the log-RV quantiles $q_1 \le \dots \le q_L$
(crossings repaired by a running maximum) at levels $u_1 < \dots < u_L$. With
$z = \Phi^{-1}(u)$ and the grid $u_i = (i - 0.5)/1000$, $Q(u_i)$ interpolates the $q_\ell$
linearly in $z$, with a normal tail of slope
$s = (q_L - q_1)/(\Phi^{-1}(u_L) - \Phi^{-1}(u_1))$ outside $[u_1, u_L]$, and
$$
F = \frac{1}{1000}\sum_{i=1}^{1000} \exp\bigl(Q(u_i)\bigr).
$$
Interpolation in $z$ is exact when log-RV is normal. Chronos-2 is queried at levels 0.01,
0.05, 0.1, …, 0.9, 0.95, 0.99, and the other probabilistic models at 0.1, …, 0.9. TTM is a
point forecaster of log-RV: $F = \exp(\mu + S_2/2)$ with fixed per-horizon constants
$S_2 = 0.8575, 0.7353, 0.5649$ (1h, 1d, 1w) estimated on BTC 2020–2025.
<!-- source: docs/DECISIONS.md ADR-009; docs/PROTOCOL.md §8, amendment A6; src/volarena/models/tsfm.py, legacy.py -->

**Implied volatility.** `dvol` sets $F = (\mathrm{DVOL}/100)^2 \cdot H/8760$ from the last
Deribit DVOL print at or before $S-1$ h (BTC and ETH only). It is not part of the H1 family.
<!-- source: docs/PROTOCOL.md §8, amendment A2; docs/PREREGISTRATION.md amendment A2 -->

**Fine-tuned TSFM (amendment A5).** H2 asks whether fine-tuning helps at 1h. The recipe was
fixed before any fine-tuning run and before the 1h backtest ranking of TSFMs was available.
Only Chronos-2 shipped a documented forecasting fine-tuning API, so H2 tests one model,
`chronos-2-ft`: LoRA [@hu2021lora] with the library defaults, learning rate $10^{-5}$, 1,000
steps, batch 64, trained on log hourly RV of the three assets for 2020–2025. The holdout
2026-01-01 to 2026-11-28 is confirmatory-secondary. The checkpoint is pinned by SHA-256, and
the model enters the live benchmark once it is published. [[RESULTS: chronos-2-ft entry date and SHA-256]]
<!-- source: docs/PREREGISTRATION.md amendment A5; README.md "Models" -->

# Statistical design

## Losses and pairwise tests

For a forecast $F$ of a realized variance $\mathrm{RV}$,
$$
\begin{aligned}
L^{\mathrm{QLIKE}}(\mathrm{RV}, F) &= \frac{\mathrm{RV}}{F} - \log\frac{\mathrm{RV}}{F} - 1,\\
L^{\mathrm{MSE}}(\mathrm{RV}, F) &= (\mathrm{RV}-F)^2 .
\end{aligned}
$$
QLIKE is the primary loss and MSE is descriptive [@patton2011]. For a TSFM $m$ and the
benchmark $b$, let $d_t = L_{m,t} - L_{b,t}$ over the paired windows. The DM statistic is
$$
\mathrm{DM} = \frac{\bar d}{\sqrt{\hat\Omega/n}}\cdot
\sqrt{\frac{n + 1 - 2h + h(h-1)/n}{n}},
$$
compared with a Student $t(n-1)$, with the correction of @harvey1997 and a Bartlett-kernel
Newey–West $\hat\Omega$. The lag is $\max(\lfloor 4(n/100)^{2/9}\rfloor, h-1, 24)$ for
contiguous 1h series, with $\lceil 24/\mathrm{step}\rceil$ in place of 24 when only every
step-th window is kept, and the plain rule at 1d and 1w.
<!-- source: docs/PREREGISTRATION.md §5 "HAC"; docs/PROTOCOL.md §6; src/volarena/analysis.py -->

The effect size is the log ratio of mean losses, $\theta = \log(\bar L_m/\bar L_b)$, negative
when the TSFM is better. Equivalence (H1e) is a TOST [@schuirmann1987]: it holds if the 90 %
stationary-bootstrap confidence interval of $\theta$ (2,000 replications, mean block length
$n^{1/3}$) lies inside $[-m, m]$. The MCS [@hansen2011mcs] is computed at 10 % with the
$T_{\max}$ statistic, chosen before go-live because the range statistic let a single window
exclude HAR on a backtest. The robustness set is DM on QLIKE
winsorized at 1 % and 99 %, a block-bootstrap DM, the Patton family with $b \in \{-1, 0\}$,
the Wilcoxon signed-rank test, and log-RV MSE.
<!-- source: docs/PREREGISTRATION.md §5; docs/PROTOCOL.md §6 -->

## Samples

For each TSFM $m$ with release date $r_m$, three non-overlapping samples are defined. The
backtest sample $\mathrm{BT}_m = [2021\text{-}01\text{-}01, r_m)$ may overlap pretraining.
The post-release sample $\mathrm{PR}_m = [r_m, \text{live start})$ is pseudo-out-of-sample.
The live sample LV starts at the model's first live forecast and is confirmatory. Chronos-2
on PR was looked at before the `protocol-v1.0` tag and is exploratory. TimesFM 2.5 and TiRex
PR, first evaluated with frozen code after the tag, are confirmatory-secondary, as are the
PR samples of Moirai-2 and TTM. Because $r_m$ differs, the PR samples of different models
cover different periods.
<!-- source: docs/PREREGISTRATION.md §2, amendment A6; docs/DECISIONS.md ADR-011; docs/results-v1.md "How to read the status column" -->

## Power study and the choice of 1h

The pre-registration first made 1d the primary horizon. A pre-live power study, run on the
go-live date before any live outcome was analysed, changed that (amendment A4). It imposes
a true $\theta$ on the real paired loss series by rescaling every TSFM loss, which keeps
tails and dependence, resamples them with a stationary bootstrap, and applies the
pre-registered tests at the worst-case Holm level $\alpha/9 = 0.0056$. One live 1h day
carries the information of $f = 18.8$ PR windows (the PR 1h sample keeps every 7th hour;
minimum over pairs 12.2).
<!-- source: docs/POWER.md §1 -->
At 1d, detecting $|\theta| = 0.10$ with 80 % power would take roughly 17 to 34 years
(6,254–12,425 days; Appendix B). At 1h, H1 is answered within about a year for
$|\theta| \ge 0.10$ (380 days), and H1e at a 0.10 margin within one to two years; the 0.05 margin needs about four years at any horizon. The primary
family therefore moved to 1h. The 1d tests are secondary, with a single analysis at day 365
reported as underpowered, and 1w is descriptive.
<!-- source: docs/POWER.md §3; docs/PREREGISTRATION.md amendment A4 -->

## Primary family and group-sequential design

**H1 and H1e.** For each primary TSFM (Chronos-2, TimesFM 2.5, TiRex) and asset, on LV at 1h
against `log-har-s`: H1 is a two-sided DM test of equal QLIKE and H1e is equivalence. The
nine hypotheses of each arm are Holm-corrected [@holm1979], and a rejected hypothesis passes
its level on (graphical sequential Holm [@maurer2013]). Moirai-2 and TTM form a secondary
family with the same tests under a separate Holm correction.
<!-- source: docs/PREREGISTRATION.md amendments A4, A6; src/volarena/sequential.py -->

**Looks and boundaries.** The DM arm looks at days 90, 120, …, 330 and 365 after
2026-11-29; the equivalence arm continues monthly to day 730. No confirmatory statement is
made before day 90 (2027-02-27). The DM arm spends the Holm level $\alpha_i$ over 365 days
with a Lan–DeMets O'Brien–Fleming-type function [@lan1983; @obrien1979] and rejects at look
$k$ when $|t_k| \ge \kappa\,c_k$ with $\kappa = 1.15$. The equivalence arm uses repeated
confidence intervals $\hat\theta_k \pm \kappa_e\,e_k\,\widehat{\mathrm{SE}}_k$, with $e_k$ the
O'Brien–Fleming-type constants for level $2\alpha_i$ over 730 days and $\kappa_e = 1.20$.
Both factors were calibrated by simulation, so that the null rejection rate and
$P(\text{equivalence} \mid \theta = \pm m)$ stay at most $\alpha_i$, and are never
re-estimated. At $\alpha/9$ the uninflated $c_k$ falls from 5.58 at day 90 to 2.87 at day
365.
<!-- source: docs/POWER.md §4; docs/PREREGISTRATION.md amendment A4 -->

**Margins and futility.** The margins form a fixed sequence: $m = 0.10$ is confirmatory,
then $m = 0.05$ at the same looks. Futility is non-binding: from half of each arm's horizon
on, an arm closes when its conditional power falls below 10 %; if both close, the result is
"inconclusive".
<!-- source: docs/PREREGISTRATION.md amendment A4; docs/POWER.md §4 -->

**Operating characteristics.** Pooled, at $\alpha/9$: DM rejects with probability 1.00 if
$\theta = -0.20$, 0.80 if $\theta = -0.10$ and 0.004 if $\theta = 0$, where equivalence at
$m = 0.10$ is declared with probability 0.98 (median 480 days).
<!-- source: docs/POWER.md §4 -->

## Secondary hypotheses

**H2 (fine-tuning).** At 1h, `chronos-2-ft` beats `log-har-s`: one-sided DM at
$\alpha = 0.05$ on the A5 holdout and on LV.
<!-- source: docs/PREREGISTRATION.md §5, amendment A5 -->

**H3 (contamination gap).** The gap is a DiD of log QLIKE ratios,
$$
\Delta_m = \log\frac{\bar L_m}{\bar L_b}\Big|_{\text{clean}} -
\log\frac{\bar L_m}{\bar L_b}\Big|_{\mathrm{BT}_m},
$$
with clean = PR$_m$ and LV separately, at 1h and 1d. A positive value means the TSFM loses
relative accuracy on clean data. The 95 % CI comes from a moving-block bootstrap of each
sample. The placebo is the same DiD inside BT, comparing
$[2021\text{-}01\text{-}01, 2024\text{-}01\text{-}01)$ with $[2024\text{-}01\text{-}01, r_m)$,
and is expected to be near zero. The minimum detectable effect (MDE) is reported.
<!-- source: docs/PREREGISTRATION.md §5 "H3" -->

**H4 (stress).** A window is a stress window *ex ante* if the benchmark's forecast exceeds
the 90th percentile of same-horizon realized RV over the preceding 365 days. The statistic is
the DiD, TSFM minus benchmark, of log mean QLIKE in stress over normal windows, with the H3
bootstrap. Ex-post stress and weekend windows are descriptive.
<!-- source: docs/PREREGISTRATION.md §5 "H4"; docs/DECISIONS.md ADR-012 -->

**Risk translation.** The 1d value-at-risk is $z\sqrt{F}$ with $z$ from the normal and from a
standardized Student $t_5$, tested with Kupiec's [@kupiec1995] and Christoffersen's
[@christoffersen1998] tests; TSFM quantile coverage and pinball loss are computed from the
live quantiles. `void`, `late`, `unproven` and provisional scores are excluded from every
test and counted.
<!-- source: docs/PREREGISTRATION.md §5 "Descriptive", §7; docs/DECISIONS.md ADR-013 -->

# Results

Sections 7.1–7.6 are pre-live. They come from frozen-code backtests at tag `protocol-v1.0`
with the amendments, and every TSFM is split at its own release date. BT rows are
descriptive. Chronos-2 PR is exploratory, the other PR rows are confirmatory-secondary, and
none replaces the live test. The PR 1h samples have 1,348 (Chronos-2), 1,447 (TimesFM 2.5),
1,886 (TiRex), 1,331 (Moirai-2) and 2,675 (TTM) windows per asset.
<!-- source: docs/results-v1.md (header; PR main table, column n) -->
An earlier, pre-freeze run used a different quantile-to-mean rule, seven-step 1w aggregation
and another refit schedule. Its finding that Chronos-2 ties Log-HAR-S at 1h does not hold
under the frozen specification.
<!-- source: docs/results-preliminary.md (superseded note) -->

## The seasonal benchmark (shortcut 1)

On the full 2021–2025 backtest (43,766 hourly windows per asset), dropping the hour-of-day
dummies raises 1h QLIKE by 6.2–7.8 %, with DM $p < 0.001$ on every asset, and seasonal
Log-HAR is the best econometric model at 1h.
<!-- source: docs/results-backtest-baselines.md (1h tables); docs/results-preliminary.md §1 -->
To compare all TSFMs on the same hours, Table 2 uses the *common window*: from the latest
release date (Moirai-2, 2025-11-04) to the live start, on the 1,331 hourly windows per
asset where all five TSFMs and the benchmark have a score.
<!-- source: docs/results-v1.md (common-window table) -->

| Model | BTC ratio | BTC better | ETH ratio | ETH better | SOL ratio | SOL better |
|---|---:|---:|---:|---:|---:|---:|
| `chronos-2` | 0.759 | 0.58 | 0.890 | 0.56 | 0.835 | 0.57 |
| `timesfm-2.5` | 0.842 | 0.60 | 1.036 | 0.58 | 0.918 | 0.60 |
| `tirex` | 0.831 | 0.58 | 1.020 | 0.56 | 0.908 | 0.57 |
| `moirai-2` | 0.848 | 0.57 | 1.028 | 0.57 | 0.915 | 0.56 |
| `ttm` | 0.940 | 0.40 | 1.037 | 0.43 | 0.973 | 0.37 |
| `log-har` (no seasonality) | 1.198 | | 1.127 | | 1.102 | |

: Common window at 1h, 2025-11-04 to 2026-11-28, 1,331 windows per asset (descriptive).
Ratio = mean QLIKE / mean QLIKE of `log-har-s`; better = share of windows in which the model
loses less than `log-har-s`.
<!-- source: docs/results-v1.md (common-window table, 1h rows); log-har row computed as mean QLIKE(log-har)/mean QLIKE(log-har-s) from results/v1/bt_<asset>_1h.csv and results/v1/bt_tsfm/bt_<asset>_1h.csv with the window selection of scripts/common_windows.py -->

On this window seasonality is worth 10–20 % of QLIKE, and the shortcut matters. Against
non-seasonal Log-HAR, every TSFM wins on every asset, with ratios of 0.63–0.79 on BTC,
0.79–0.92 on ETH and 0.76–0.88 on SOL. Against Log-HAR-S, the ETH wins of TimesFM 2.5,
TiRex, Moirai-2 and TTM turn into losses (1.020–1.037); only Chronos-2 stays ahead (0.890).
<!-- source: computed from results/v1 CSVs as above (ratios against log-har); docs/results-v1.md (common-window table) -->

The seasonal benchmark does not remove every win. On BTC and SOL, the four probabilistic
TSFMs beat Log-HAR-S on average (0.759–0.918), their median loss difference is negative
($-0.013$ to $-0.022$), and they lose less in 56–60 % of hours, so they are better both on
average and on a typical hour. TTM is the exception: its median difference is positive
($+0.014$ to $+0.026$) and it loses less in only 37–43 % of hours, while its mean ratio is
below 1 on BTC and SOL. TTM is the only point forecaster, with a fixed variance correction;
the other four derive the mean from a predictive distribution that adapts to the current
state. Since QLIKE is minimised by the conditional mean, this is consistent with the
distribution mattering, although our design cannot separate output type from architecture.
<!-- source: docs/results-v1.md (common-window table); docs/PROTOCOL.md §8 amendment A6 -->
This window contains no event comparable to the crash of 2025-10-10 (Section 7.2), so
whether the advantage survives a tail event is a question for the live sample.

The ranking is not an artefact of measurement noise in the 5-minute target. Re-scoring the
same forecasts against realized variance from 1-minute returns (60 per hour) moves every 1h
ratio by less than 0.04. Only TiRex on ETH changes side, from 1.020 to 0.995. Chronos-2 on BTC
moves from 0.759 to 0.726, and TTM still loses in most hours. At 1d the ratios rise by 0.02–0.07; Moirai-2 on ETH
and SOL crosses to just above 1.
<!-- source: docs/results-v1.md (section "Robustness to the RV estimator"); scripts/rv1_robustness.py -->

## One hour decides the ranking (shortcut 3)

On 2025-10-10, 21:00–22:00 UTC, during a crypto crash, the QLIKE difference between TimesFM
2.5 and Log-HAR-S on BTC was $+271$, against about $0.1$ on a typical hour. The PR samples of
TimesFM 2.5 (from 2025-10-01), TiRex (2025-05-26) and TTM (2024-10-08) contain this hour;
those of Chronos-2 (2025-10-30) and Moirai-2 (2025-11-04) do not. Table 3 shows what that
one hour does.
<!-- source: docs/results-v1.md (caveat 2; tail sensitivity table); release dates docs/PREREGISTRATION.md §3 -->

| Model (PR start) | BTC | ETH | SOL |
|---|---|---|---|
| `timesfm-2.5` (2025-10-01) | 1.215 → 0.842 | 1.281 → 1.038 | 1.150 → 0.920 |
| `tirex` (2025-05-26) | 1.158 → 0.847 | 1.154 → 0.998 | 1.047 → 0.920 |
| `ttm` (2024-10-08) | 1.095 → 0.945 | 1.114 → 1.009 | 1.037 → 0.964 |
| `chronos-2` (2025-10-30) | 0.759 → 0.774 | 0.891 → 0.843 | 0.835 → 0.857 |
| `moirai-2` (2025-11-04) | 0.848 → 0.826 | 1.028 → 0.936 | 0.915 → 0.896 |

: 1h QLIKE ratio against `log-har-s` on each model's own PR sample, with all windows →
without the single window with the largest $|d_t|$. For the first three models that window
is 2025-10-10 21:00 UTC on every asset, with $d_t$ between $+85$ and $+274$.
<!-- source: docs/results-v1.md (tail sensitivity table, 1h rows) -->

With the crash hour, TimesFM 2.5 and TiRex lose to the benchmark on every asset by 5–28 %.
Without it, their BTC ratios fall to 0.84–0.85 and their SOL ratios to 0.92, the same
pattern as Chronos-2 and Moirai-2. Dropping the worst window of Chronos-2 or Moirai-2 moves
their ratios by at most 0.10. The ranking of TSFMs on per-model PR samples is therefore
decided by the choice of start date, and a convention as innocent as "start at the release
date" picks the winner. The MCS shows the same split: on the Chronos-2 sample, Chronos-2 is
the only model in the 90 % set on every asset at 1h, while on the TimesFM 2.5, TiRex and
TTM samples, Log-HAR-S has MCS $p = 1$ on every asset.
<!-- source: docs/results-v1.md (tail sensitivity table; MCS table, 1h rows) -->

The mechanism is that QLIKE grows linearly in $\mathrm{RV}/F$ when a forecast is far too
low. The loss differential has excess kurtosis of 180–200 at 1h and 80–90 at 1d on PR, and
the top 1 % of windows carry 20–40 % of its absolute deviation. The same tails bias the DM
test. Under an imposed null, the simulated rejection rate at a nominal $\alpha/9 = 0.0056$
is 0.074 after one week and 0.011 after a year at 1h, and 0.140 after 90 days at 1d (Table
4). The distortion goes almost entirely towards a spurious TSFM win, because samples that
miss the rare windows in which a TSFM forecast fails badly favour the TSFM. Choosing a
sample that excludes a tail event and testing too early are two forms of the same shortcut.
<!-- source: docs/POWER.md §2 -->

| Live days | 7 | 30 | 90 | 365 |
|---|---:|---:|---:|---:|
| 1h | 0.074 | 0.047 | 0.021 | 0.011 |
| 1d (PR) | — | 0.058 | 0.140 | 0.059 |

: Simulated null rejection rate of the DM test at nominal 0.0056 (pooled across assets).
<!-- source: docs/POWER.md §2 -->

Hence the calibrated factor $\kappa$ and the rule that no confirmatory statement is made
before day 90.

## Pre-registered post-release tests

Table 5 reports the pre-registered H1 tests on PR at 1h.

| TSFM | Status | BTC | ETH | SOL | Pooled |
|---|---|---|---|---|---|
| `chronos-2` | exploratory | 0.759 (<0.001) | 0.891 (0.546) | 0.835 (0.006) | 0.830 (<0.001) |
| `timesfm-2.5` | conf.-secondary | 1.215 (1) | 1.281 (1) | 1.150 (1) | 1.217 (0.848) |
| `tirex` | conf.-secondary | 1.158 (1) | 1.154 (1) | 1.047 (1) | 1.122 (0.848) |
| `moirai-2` | secondary family | 0.848 (0.024) | 1.028 (1) | 0.915 (0.183) | 0.935 (0.516) |
| `ttm` | secondary family | 1.095 (1) | 1.114 (1) | 1.037 (1) | 1.083 (0.516) |

: PR, 1h, against `log-har-s`: QLIKE ratio (Holm-adjusted DM $p$). Holm runs over the nine
per-asset hypotheses of the primary family and the six of the secondary family; pooled
series are adjusted within their family. Each model on its own PR sample.
<!-- source: docs/results-v1.md (PR main table, 1h rows, columns qlike_ratio and dm_p_holm) -->

After Holm, the TSFM beats the benchmark for Chronos-2 (exploratory) on BTC, SOL and
pooled, and for Moirai-2 (confirmatory-secondary) on BTC. Every other 1h test is
inconclusive, and no PR series at any horizon establishes equivalence: no TOST interval lies
inside $\pm 0.05$, nor even inside $\pm 0.10$.
<!-- source: docs/results-v1.md (PR main table, verdict and tost columns) -->

At 1d, against Log-HAR, no TSFM win survives Holm. The smallest adjusted $p$ is TiRex on BTC
(ratio 0.796, $p = 0.089$), and Chronos-2 on BTC has ratio 0.764 with raw $p = 0.039$ and
adjusted $p = 0.31$. TTM is significantly *worse* than Log-HAR at 1d on BTC (1.094, adjusted
$p < 0.001$), SOL (1.142, $p < 0.001$) and pooled, with all five robustness tests agreeing.
At 1w (54–110 windows, descriptive), every TSFM ratio is above 1 (1.020–1.204), and no test
survives Holm.
<!-- source: docs/results-v1.md (PR main table, 1d and 1w rows; robustness column) -->

**Mean versus typical hour.** The robustness set disagrees with the mean-based DM in a
systematic way. For TimesFM 2.5 and TiRex at 1h, DM is far from significant on every asset
($p \ge 0.28$), while winsorized DM ($p \le 0.002$) and the Wilcoxon test
($p < 10^{-9}$) reject; on the common window these models lose less in most hours, so the
rank-based rejections point their way, and only the tail hour turns the mean against them.
For TTM at 1h the disagreement goes the other way: DM is not significant, but Wilcoxon
rejects with $p < 10^{-19}$, and TTM loses in most hours. At 1d, Wilcoxon rejects for
TimesFM 2.5 ($p \le 1.1 \times 10^{-5}$) and Moirai-2 ($p \le 7.2 \times 10^{-4}$) on every
asset while DM gives $p \ge 0.35$.
<!-- source: docs/results-v1.md (PR main table; PR robustness table; common-window table) -->

## The contamination gap and the failed placebo (shortcut 2)

On BT, Chronos-2, TimesFM 2.5 and TiRex all significantly beat Log-HAR at 1d on BTC and ETH
(ratios 0.808–0.866, Holm $p \le 3 \times 10^{-4}$), and none does on SOL (0.961–0.977). At
1h, the BT pooled series of TimesFM 2.5, TiRex and TTM are even *equivalent* to the
benchmark at $m = 0.05$. A pure backtest study would report a TSFM win at 1d and a tie at
1h. On PR, neither survives (Section 7.3).
<!-- source: docs/results-v1.md (BT main table; PR main table) -->

The H3 DiD does not attribute this to contamination. At 1d, it lies between $-0.085$ and
$+0.108$ for all five TSFMs and all three assets, and every 95 % interval covers zero. At
1h, no interval excludes zero on the positive side; the three that exclude zero are
negative, i.e. the TSFM did *better* on clean data: Chronos-2 on BTC ($-0.299$,
$[-0.494, -0.128]$) and SOL ($-0.186$, $[-0.347, -0.027]$), and Moirai-2 on BTC ($-0.209$,
$[-0.370, -0.049]$). The positive 1h point estimates belong to the models whose PR samples
contain the crash hour (TimesFM 2.5 $+0.152$ to $+0.239$, TiRex $+0.066$ to $+0.167$), so
shortcut 3 contaminates the contamination test itself.
<!-- source: docs/results-v1.md (H3 table, PR) -->

The pre-registered placebo, which compares two periods inside BT, should be near zero. At
1d its 95 % interval excludes zero on 7 of 15 series: all three assets for Chronos-2, and
BTC and ETH for TimesFM 2.5 and TiRex, with estimates from $-0.160$ to $-0.259$. At 1h every
placebo interval covers zero, but the MDE is 0.17–0.57, larger than most effects of
interest. Relative performance drifts for reasons other than pretraining overlap, so a
backtest-to-clean DiD cannot isolate contamination. Shortcut 2 shows up in *significance*,
not measurably in *accuracy*; this is a limit of the design, not evidence that
contamination is absent.
<!-- source: docs/results-v1.md (H3 table, PR; columns placebo_*, mde) -->

## Stress and risk translation

**H4.** The ex-ante stress DiD does not show that econometric models hold up better in
stress. Of 30 TSFM × asset × horizon cells (1h and 1d), one interval excludes zero:
Moirai-2 on BTC at 1h ($+0.483$, $[0.066, 0.866]$). Point estimates are positive for
Chronos-2 and Moirai-2 and negative for TimesFM 2.5 and TiRex at 1h, a split that follows
the PR start dates of Table 3; stress windows number 47–188 at 1h and 12–52 at 1d.
<!-- source: docs/results-v1.md (H4 stress table) -->

**VaR.** For the 1d 99 % VaR on each model's PR sample, the naive models under-cover
under the normal quantile: `rw` violates in 2.7–3.3 % of days and `ewma` in 2.0–2.4 %, with
Kupiec $p \le 0.01$ on every asset. ETH is miscalibrated for almost every model: 11 of 12
are rejected at 5 % (violation rates 1.9–3.5 %), GARCH being the exception ($p = 0.088$).
With Student-$t_5$ quantiles most rejections disappear: `rw` is still rejected on BTC, and
`rw`, `ewma`, TimesFM 2.5 and TiRex on ETH ($p \le 0.043$); nothing is rejected on SOL.
Christoffersen's independence test never rejects ($p \ge 0.25$). For VaR, the tail of the
return distribution matters more than the choice of variance forecast.
<!-- source: docs/results-v1.md (Risk translation, VaR 99 % normal and t5 tables) -->

## Model versus market

`dvol` is descriptive and outside the H1 family (amendment A2). Table 6 compares it with the
benchmark of each horizon (`log-har-s` at 1h, `log-har` at 1d and 1w) on BTC and ETH from
2021-03-25 to 2026-11-27, the span of the Deribit history; the 1h sample keeps every 7th
window. We report the QLIKE ratio, the share of windows in which implied variance exceeds
realized variance (VRP > 0), a Mincer–Zarnowitz regression [@mincer1969]
$\log \mathrm{RV} = a + b \log F$, and a forecast-encompassing regression [@chong1986]
$\log \mathrm{RV} = a + b_1 \log F_{\mathrm{dvol}} + b_2 \log F_{\mathrm{bench}}$, both with
HAC standard errors.
<!-- source: docs/results-v1.md ("Model vs market: Deribit implied volatility"); scripts/market.py -->

| Horizon | Asset | $n$ | QLIKE ratio | VRP > 0 | MZ $b$ | MZ $R^2$ (bench) | $b_1$ ($p$) | $b_2$ |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1h | BTC | 7,106 | 1.407 | 0.81 | 1.13 | 0.276 (0.600) | 0.05 (0.019) | 0.99 |
| 1h | ETH | 7,106 | 1.367 | 0.78 | 1.22 | 0.319 (0.591) | 0.09 (4.5e-4) | 0.97 |
| 1d | BTC | 2,069 | 1.187 | 0.76 | 1.05 | 0.382 (0.504) | 0.27 (2.0e-8) | 0.82 |
| 1d | ETH | 2,069 | 1.223 | 0.74 | 1.09 | 0.420 (0.550) | 0.24 (1.4e-7) | 0.84 |
| 1w | BTC | 291 | 1.048 | 0.77 | 0.86 | 0.449 (0.499) | 0.27 (0.062) | 0.66 |
| 1w | ETH | 291 | 1.083 | 0.74 | 0.92 | 0.460 (0.506) | 0.30 (0.037) | 0.67 |

: Deribit implied volatility against the econometric benchmark (descriptive). QLIKE ratio =
mean QLIKE of `dvol` / benchmark; MZ $R^2$ of `dvol`, with the benchmark's in parentheses;
encompassing coefficients $b_1$ (`dvol`, with HAC $p$-value) and $b_2$ (benchmark). Every $b_2$ has $p < 2 \times 10^{-5}$.
<!-- source: docs/results-v1.md ("Model vs market: Deribit implied volatility", all columns) -->

Implied variance loses to the benchmark on QLIKE everywhere, by 37–41 % at 1h, 19–22 % at
1d and 5–8 % at 1w, and it lies above realized variance in 74–81 % of windows. This is what
a volatility risk premium implies: option prices compensate sellers for variance risk, so
implied variance is an upward-biased forecast of realized variance, and QLIKE charges for
the bias.
It also explains less of log RV than the benchmark ($R^2$ 0.28–0.46 against 0.50–0.60),
although the gap narrows with the horizon. Yet implied variance is not redundant. In the
encompassing regression the benchmark keeps most of the weight ($b_2$ from 0.66 to 0.99), but
`dvol` adds information at 1d on both assets ($b_1$ of 0.27 on BTC and 0.24 on ETH,
$p < 10^{-6}$). At 1h its weight is small (0.05–0.09) despite 7,106 windows, and at 1w it is
of the same size as at 1d but only marginal ($p$ from 0.037 to 0.062, with 291 windows). The market
forecast is the wrong level but carries forward-looking information that past realized
variance does not, mostly at the daily horizon; a benchmark that ignores it leaves
information unused at 1d, whatever the TSFMs do.
<!-- source: docs/results-v1.md ("Model vs market: Deribit implied volatility") -->

## Live results

[[RESULTS: live sample description, i.e. issuance rate, counts of late / void / unproven / provisional, outages with dates, share of missing forecasts per model, from live/scores.csv at the look date]]

[[RESULTS: primary family, 1h LV: per TSFM × asset, θ̂, DM t against 1.15·c_k, RCI against the margins 0.10 and 0.05, Holm state, futility state, decision at each look from day 90 (2027-02-27), from `volarena look`]]

[[RESULTS: secondary family (Moirai-2, TTM) at 1h LV, same format]]

[[RESULTS: 1d H1/H1e at day 365, labelled underpowered, with block-bootstrap p-values; 1w descriptive]]

[[RESULTS: H2 (chronos-2-ft) on the A5 holdout and on LV]]

[[RESULTS: H3 with clean = LV; H4 ex-ante stress DiD; MCS per asset × horizon × sample]]

[[RESULTS: risk translation on LV: 1d 99 % VaR Kupiec / Christoffersen, normal and t5; TSFM quantile coverage and pinball loss from live `q` fields (not computable on backtests, which store no quantiles)]]

# Discussion

**The sample period is a modelling choice.** The largest effect in the pre-live data is not
a property of any model. One hour moves TimesFM 2.5's 1h ratio on BTC by 0.37 and reverses
its ranking against the benchmark on two of three assets, so a study that starts each model
at its release date, or ends just before a crash, reports a "win" or a "loss" set by the
calendar. Three rules follow: compare models on common windows; report the ratio without the
worst window and the share of windows won beside the mean; and do not read a significant DM
test from a sample that has not yet contained a tail event, but pre-register how long to
wait.
<!-- source: docs/results-v1.md (tail sensitivity table: TimesFM 2.5 BTC 1.215 → 0.842) -->

**What a "win" means.** A model can be better on most hours and worse on average, as TimesFM
2.5 and TiRex are on their PR samples, or the reverse, as TTM is. The pre-registered
estimand is the mean, which is what QLIKE ranks and what a risk manager pays for in a crash.
Implied volatility adds a third case: worse on both counts, yet informative beyond the
benchmark at 1d. A claim of superiority should say which one it means.

**The thesis.** The recorded thesis is that TSFMs match but do not beat a properly specified
HAR, and the pre-live evidence is mixed. On a common, crash-free window, the probabilistic
TSFMs beat the seasonal benchmark on BTC and SOL, on average and on most hours, and
Chronos-2 on all three assets; on samples that contain the crash, the mean advantage of two
of them disappears. The contrast between probabilistic and point forecasters suggests that,
under QLIKE, the value of a TSFM lies in its predictive distribution rather than its point
path. The live test, with its pre-registered waiting rule, decides.

**Limitations.** Each TSFM runs zero-shot with one input specification fixed in advance, on
CPU within a 45-minute issuance slot, which favours small checkpoints (Moirai-2 runs in its
small version) and rules out ensembles. All data come from one venue, and BTC, ETH and SOL
are highly correlated, so Holm, valid under dependence, is conservative. The 0.05
equivalence margin needs about four years at any horizon. The power study used the
pre-freeze Chronos-2 series ($\hat\theta = +0.031$ at 1h), while the frozen-code pooled 1h
ratio of 0.830 corresponds to $\hat\theta \approx -0.19$, and live tails may be heavier
than those of one PR year. Amendment A4 was adopted after three 1h windows had closed and
the provisional score of the first had been displayed once; its design used pre-live data
only. Finally, since the DiD does not isolate contamination, a staggered event study across
release dates is planned, but it is not pre-registered.
<!-- source: docs/DECISIONS.md §1, §5; docs/PREREGISTRATION.md §3, amendment A4 full text; docs/PROTOCOL.md §8; docs/POWER.md §2, §3, §5; docs/results-v1.md (PR main table, chronos-2 1h pooled 0.8301; log computed) -->

# Reproducibility

Code (all rights reserved) is on `main` of `github.com/Ahmed-Berrada/volarena` at tag `protocol-v1.0`;
forecasts, scores, ledger and proofs (CC BY 4.0) are static files on the branch `live`.
<!-- source: README.md; docs/DATA_API.md -->

```bash
uv sync && uv sync --group tsfm && uv run pytest -q
bash scripts/make_results_v1.sh       # docs/results-v1.md from results/v1/
uv run python scripts/power_study.py  # docs/POWER.md (fixed seeds)
uv run volarena look                  # group-sequential decision; refuses before day 90
uv run volarena verify && uv run volarena verify-timing && uv run volarena verify-tsa
```

Moirai-2 and TTM have their own locked environments under `legacy/`. Tokens, attestations
and anchors can also be checked without the package (`openssl ts -verify`,
`gh attestation verify`, `ots verify`).
<!-- source: README.md "How conclusions are reached"; docs/DATA_API.md "Examples"; docs/PROTOCOL.md §8 amendment A1 -->

**Transparency note: an analysis bug.** Under pandas 3, timestamps parsed from strings get
an inferred resolution, so the analysis misread the spacing between kept windows as one
hour for every series. The HAC lag and the correction of @harvey1997 then treated a 1d or 1w
window as 24 or 168 observations, inflating the 1d and 1w DM statistics. The spacing is now
computed after an explicit conversion to nanoseconds, and every number in this paper comes
from `docs/results-v1.md` as regenerated after the fix; the forecasts were not affected.
<!-- source: src/volarena/analysis.py (`_step_hours` and its comment); src/volarena/analysis.py `hac_lag` -->

# Acknowledgements and licences {.unnumbered}

TiRex is built with technology from NXAI (NXAI Community License). Moirai-2 weights are
CC-BY-NC-4.0 and are used in a non-commercial research benchmark. TTM r2 is Apache-2.0.
<!-- source: README.md "Models"; src/volarena/models/legacy.py -->

# References {.unnumbered}

::: {#refs}
:::

\appendix

# Appendix A: Amendment log {.unnumbered}

All amendments are dated and non-retroactive. A1–A6 were adopted on the go-live date,
2026-11-29, and A7 (operational) on 2026-11-30.
<!-- source: docs/PROTOCOL.md §8; docs/PREREGISTRATION.md §8 -->

| ID | Change | Reason |
|---|---|---|
| A1 | Sigstore attestation (Rekor) of the ledger and forecast files on every publishing run; daily OpenTimestamps anchor of the ledger head. RFC 3161 tokens still decide validity | Strengthens the proof of timing; affects no forecast |
| A2 | `dvol` (Deribit DVOL, BTC and ETH) enters as a market benchmark; reported everywhere, not in the H1 family; BT/PR from Deribit history starting 2021-03-24 | Extension "model versus market" |
| A3 | A `keeper` workflow dispatches the live job while the platform's native schedule does not fire | Operational; runs are idempotent |
| A4 | Primary family moves to 1h; group-sequential design with calibrated O'Brien–Fleming boundaries (×1.15 DM, ×1.20 equivalence); margins 0.10 then 0.05; non-binding futility; first confirmatory look 2027-02-27 | Pre-live power study: 1d cannot reach power, DM over-rejects under heavy tails, 0.05 alone is unreachable within two years |
| A5 | H2 recipe frozen: `chronos-2-ft`, LoRA, learning rate $10^{-5}$, 1,000 steps, batch 64, trained on 2020–2025; holdout 2026-01-01 to 2026-11-28 | Makes H2 testable without hyperparameter search on test data |
| A6 | Moirai-2 and TTM r2 enter as a secondary family, isolated environments, separate Holm correction | More TSFM families; the frozen primary boundaries are unchanged |
| A7 | The keeper no longer stops itself; an hourly native cron restarts the chain if it breaks. No forecast window was lost | One success does not prove an irregular scheduler is reliable |
<!-- source: docs/PROTOCOL.md §8 amendment A7 -->

# Appendix B: Power study {.unnumbered}

The design of Section 6.3 rests on this table.

| Horizon | DM, $\lvert\theta\rvert = 0.10$ | DM, $\lvert\theta\rvert = 0.20$ | Equivalence, $m = 0.05$ | Equivalence, $m = 0.10$ |
|---|---:|---:|---:|---:|
| 1h | 380 | 118 | 1,369 | 341 |
| 1d (PR / BT) | 12,425 / 6,254 | 3,541 / 1,965 | 48,913 / 22,874 | 12,240 / 5,704 |
| 1w | 15,760 | 5,487 | 48,958 | 12,208 |

: Days needed for 80 % power (pooled across assets, $\alpha/9$, $\theta = 0$ for equivalence).
<!-- source: docs/POWER.md §3 -->
