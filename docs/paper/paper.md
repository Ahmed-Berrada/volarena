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
  at 1h, for Chronos-2 on BTC and SOL (exploratory) and Moirai-2 on BTC. The live confirmatory test is
  ongoing; the first look is on 27 February 2027.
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

Time-series foundation models (TSFMs) are pretrained on large corpora of heterogeneous
series and forecast new series without task-specific training. Volatility is a natural
target: realized variance is persistent, positive and observed at high frequency. Recent
studies compare zero-shot TSFMs with HAR-type models [@corsi2009] on daily realized
volatility [@brini2026; @goel2025], and pre-registered evaluations have begun to appear for
index futures [@upadhyay2026]. The results are mixed, and the comparisons are backtests.

This paper asks how much of an apparent TSFM advantage is produced by the way the
comparison is set up. We identify three shortcuts.

1. **A non-seasonal benchmark at intraday horizons.** Intraday volatility has a strong
   hour-of-day pattern [@andersen1997]. A HAR model without hour-of-day terms cannot
   represent it, while a TSFM given a long hourly context can. At 1h, beating plain HAR or
   Log-HAR says little about forecasting skill.
2. **Backtest periods that may overlap pretraining.** A TSFM evaluated on years that may be
   in its training corpus is not evaluated out of sample. Information can leak through
   direct overlap or through correlated series covering the same period
   [@meyer2025leakage].
3. **The sample period, under heavy-tailed losses.** The QLIKE loss [@patton2011] is the
   standard robust loss for variance forecasts, but its differentials have excess kurtosis
   in the hundreds. A single crash hour can then decide a ranking, and whether a sample
   contains that hour depends on a start date that is often set by convention, such as a
   model's release date. The same tails make the heteroskedasticity- and
   autocorrelation-consistent (HAC) Diebold–Mariano (DM) test [@diebold1995; @harvey1997]
   over-reject in short samples, mostly in the direction of a spurious TSFM win.

VolArena is a benchmark built to avoid all three. Its stated thesis, recorded before go-live,
is that *on clean data, TSFMs match but do not beat a properly specified HAR*.
<!-- source: docs/DECISIONS.md §1; docs/PREREGISTRATION.md §1 -->
The live ledger is the credibility argument, not the thesis.

**Contributions.**

- A live, prospective benchmark of realized-variance forecasts for three crypto assets at
  1h, 1d and 1w, with fourteen live models, including five zero-shot TSFMs from five
  developers and the options market's implied volatility, and a fine-tuned TSFM whose
  recipe is frozen (Section 5). Every forecast carries third-party proofs of timing
  (Section 4), and the tests follow a pre-registered group-sequential design with a pre-live
  power study (Section 6).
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
pre-live result is labelled with its status, and every number is traceable to a dated file
in the project repository.

# Related work

**Realized volatility forecasting.** The HAR model of @corsi2009 regresses future realized
variance on its daily, weekly and monthly averages and remains a hard benchmark. HARQ
[@bollerslev2016harq] lets persistence depend on realized quarticity. GARCH [@bollerslev1986]
and its asymmetric GJR variant [@glosten1993] are the standard return-based alternatives.
@andersen1997 document the intraday periodicity that any intraday benchmark must model. Our
realized variance uses the subsampling idea of @zhang2005.

**Forecast comparison.** @patton2011 shows that QLIKE and MSE rank variance forecasts
consistently when the target is a noisy but unbiased proxy, and that QLIKE is the more
robust of the two. Pairwise comparisons use the DM test [@diebold1995] with the
small-sample correction of @harvey1997 and a Newey–West long-run variance [@newey1987].
Multi-model comparisons use the Model Confidence Set (MCS) of @hansen2011mcs with the
stationary bootstrap [@politis1994].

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
Live benchmarks close both by scoring only forecasts made before the data exist. TS-Arena
[@meyer2025tsarena] is a live pre-registration platform, so far mainly for energy series;
LiveHouse-TS [@wen2026livehouse] evaluates TSFMs on data arriving after their release;
Bittensor's Synth subnet scores live crypto price distributions. VolArena does not claim to
be the first live benchmark. It is narrower: realized variance, QLIKE, econometric
benchmarks specified for each horizon, and third-party timestamps on every forecast.

# Data and target

**Venue and assets.** All series come from Binance spot, pairs BTCUSDT, ETHUSDT and
SOLUSDT: history from the public archive (`data.binance.vision`), live bars from
`data-api.binance.vision`. The venue never switches within a run; a migration would require
a dated amendment.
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
store the realized quarticity $\mathrm{RQ}_h = (M/3)\sum r^4$ on the offset-0 grid with
$M = 12$ (used by HARQ), the hourly log return (used by GARCH and the VaR backtests), and the
number of 1-minute bars $n_h$. An hour is *valid* iff $n_h \ge 54$ (90 %).
<!-- source: docs/PROTOCOL.md §2.2; src/volarena/data/hourly.py; src/volarena/config.py -->

**Window target.** A window is the half-open UTC interval $[S, S+H)$ with $H \in \{1, 24,
168\}$ hours; 1d windows start at 00:00 and 1w windows on Monday 00:00. The target is
$\mathrm{RV}_{[S,S+H)} = \sum_{h\in[S,S+H)} \mathrm{RV}_h$. A window is *void* for every
model, so that comparisons stay paired, if any hour is invalid or missing, or if its RV is
below $10^{-12}$.
<!-- source: docs/PROTOCOL.md §2.3, §3; docs/DECISIONS.md ADR-003 -->

**Late data.** Every run in the 02:00 UTC hour recomputes the last three complete UTC days
from the archive, which is authoritative, and logs every change to a public reconciliation
file. Scores are *provisional* until 72 h after the window closes and *final* afterwards.
Only final scores enter tests. No price data is published, only derived hourly statistics,
forecasts, timestamps and scores.
<!-- source: docs/PROTOCOL.md §2.4, §9 -->

# Live protocol

## Windows, information rule and issuance

A forecast for window $S$ may use hourly rows that *ended* at or before $S - 1$ h. The hour
$[S-1\,\mathrm{h}, S)$ leaves time to compute, publish and timestamp the forecast. The
information set is reindexed to end exactly at $S - 2$ h, with missing hours appended as
invalid rows; if more than three trailing hours are invalid, the window is skipped for every
model.
<!-- source: docs/PROTOCOL.md §3; src/volarena/windows.py -->

A run at time $t$ may issue for $S$ only if $S - 1\,\mathrm{h} \le t < S - 15$ min. The
schedule runs at minutes 8, 23 and 38 of every hour, which gives each window three chances.
A (model, asset, horizon, window) already in the ledger is never reissued. Immediately
before the ledger append, and again before `git push`, a clock guard drops any record whose
window opens within 2 minutes. A forecast that cannot be published in time is not issued.
<!-- source: docs/PROTOCOL.md §3; docs/DECISIONS.md ADR-004 -->

Backtests use the same code path. Econometric models are refitted on one grid of origins,
anchored at 2021-01-01 00:00 UTC every 168 h: for window $S$, a model is fitted on the
information set of the latest grid origin $\le S$ and predicts on that of $S$. Live and
backtest therefore produce identical forecasts for the same $S$.
<!-- source: docs/PROTOCOL.md §4; docs/DECISIONS.md ADR-008 -->

## Ledger and proofs of timing

Each issuing run appends its forecasts as canonical JSON lines to a daily file and one
entry to `live/ledger.jsonl`:
$$
e_i = \{\texttt{seq}, \texttt{issued\_at}, \texttt{file}, \texttt{first\_line},
\texttt{n\_lines}, \texttt{batch\_sha256}, \texttt{prev}, \texttt{hash}\},
$$
where `prev` is the previous entry's `hash` and `hash` is the SHA-256 of the canonical
entry without it. Each record holds the model and version, asset, horizon, window, issue
time, last information row, the forecast (total variance over the window), the protocol
version and the code commit; TSFM records also hold native log-quantiles at levels 0.1 to
0.9. The genesis entry carries the SHA-256 of the protocol, the pre-registration and the
decision record, and the code is tagged `protocol-v1.0`. Live state lives on an orphan
branch `live`. Verification commands check the hash chain, batch tiling, schema, single
source, minimum lead, and that every past ledger in the git history is a prefix of the
current one; they run before every push and daily in CI.
<!-- source: docs/PROTOCOL.md §5.1–5.3; docs/DECISIONS.md §7 -->

Git commit dates can be forged, so they are not a proof. After each append, the job
requests an RFC 3161 token [@rfc3161] over the entry `hash` from two independent
time-stamping authorities (`freetsa.org`, `timestamp.digicert.com`), verified with
`openssl ts -verify` against pinned CA certificates. Because the chain links every entry to
all earlier ones, a token on entry $i$ dates every entry before it. Amendment A1 adds a
Sigstore attestation [@newman2022sigstore] of the ledger and forecast files in the Rekor
transparency log on every publishing run, and a daily OpenTimestamps anchor of the ledger
head in Bitcoin [@opentimestamps].
<!-- source: docs/PROTOCOL.md §5.4, §8 amendment A1; docs/DECISIONS.md ADR-005 -->

**Validity rule.** A forecast is *valid* iff its entry is in the append-only chain and at
least one verified RFC 3161 timestamp is earlier than $S$; Rekor and OpenTimestamps are
additional evidence. Each score gets a status: `late` (issued at or after $S$, not scored),
`void` (not scored), `unproven` (no verified timestamp before $S$; shown, excluded from
tests) or `ok`. Only final `ok` scores enter tests. All forecasts are published in clear
before their windows open, and a static leaderboard, descriptive only, is rebuilt on every
run.
<!-- source: docs/PROTOCOL.md §5.5, §6, §7, §8 -->

# Models

Every model forecasts the total variance over $[S, S+H)$ from the information set of $S$.
Table 1 lists the fourteen live models and the fine-tuned model, which enters once its
checkpoint is published.
<!-- source: README.md "Models"; docs/PREREGISTRATION.md §3, amendments A2, A5, A6 -->

| Family | Model | Specification (summary) |
|---|---|---|
| Naive | `rw` | Mean hourly RV over the last $H$ hours, times $H$ |
| Naive | `ewma` | EWMA of hourly RV, half-life 24 h (1h, 1d) or 168 h (1w), times $H$ |
| Econometric | `har` | Direct HAR on per-hour mean RV of the target window; OLS, last 2 years |
| Econometric | `log-har` | HAR in logs, $F = H\exp(\hat y + \hat\sigma^2/2)$; **benchmark at 1d, 1w** |
| Econometric | `log-har-s` | Log-HAR plus 23 hour-of-day dummies of the target hour; **benchmark at 1h** |
| Econometric | `harq` | HAR plus $\mathrm{RV}^{(1)}\sqrt{\mathrm{RQ}^{(1)}}$ |
| Econometric | `garch`, `gjr-garch` | GARCH(1,1) / GJR-GARCH(1,1,1), zero mean, Gaussian QMLE |
| TSFM, primary | `chronos-2`, `timesfm-2.5`, `tirex` | Zero-shot, pinned revisions (Table 2) |
| TSFM, secondary | `moirai-2`, `ttm` | Zero-shot, isolated environments (A6) |
| Market | `dvol` | Deribit DVOL implied volatility, BTC and ETH only (A2) |
| Fine-tuned | `chronos-2-ft` | LoRA recipe frozen in A5; 1h only |

: Models. The benchmark at each horizon was chosen on the backtest sample only.

**HAR family.** Let $\overline{\mathrm{RV}}^{(k)}_S$ be the mean hourly RV over the last $k$
hours of the information set of $S$, with $k \in \{1, 24, 168, 720\}$ at 1h and
$\{24, 168, 720\}$ at 1d and 1w, and $y_S = \mathrm{RV}_{[S,S+H)}/H$. The seasonal benchmark
at 1h is
$$
\log y_S = \beta_0 + \sum_{k} \beta_k \log \overline{\mathrm{RV}}^{(k)}_S
+ \sum_{j=1}^{23}\gamma_j\,\mathbb{1}\{\mathrm{hour}(S) = j\} + \varepsilon_S,
\qquad
F_S = H\exp\bigl(\hat y_S + \hat\sigma^2_\varepsilon/2\bigr),
$$
estimated by OLS on the last two years of origins whose target window lies inside the
information set. The lognormal correction was kept deliberately: switching to a smearing
estimator after seeing results was rejected. Level models (`har`, `harq`) fall back to the
30-day mean hourly RV times $H$ when a forecast is $\le 0$, outside the range of the training
targets, or when a fit fails. GARCH is fitted on the last 2,160 hourly returns at 1h (target
hour = step 2) and on the last 1,000 non-overlapping 24 h returns at 1d and 1w.
<!-- source: docs/PREREGISTRATION.md §3; docs/DECISIONS.md ADR-008; src/volarena/models/classic.py -->

**Benchmark selection.** At each horizon, the benchmark is the econometric model with the
lowest pooled mean QLIKE ratio *on the backtest sample only*: `log-har-s` at 1h and
`log-har` at 1d and 1w.
<!-- source: docs/PREREGISTRATION.md §4; docs/DECISIONS.md ADR-008 -->

**Zero-shot TSFMs.** The models are Chronos-2 [@ansari2025chronos2], TimesFM 2.5
[@das2024timesfm; @timesfm25card], TiRex [@auer2025tirex], Moirai 2.0 [@liu2025moirai2] and
Tiny Time Mixers r2 [@ekambaram2024ttm]. Table 2 gives the pinned checkpoints. The release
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
two steps (the gap hour, then the target hour) and step 2 is used. At 1d the context is the
log of non-overlapping 24 h RV sums ending at $S-1$ h (last 1,024 blocks), one step. At 1w
the forecast is *direct*: log of non-overlapping 168 h sums (at most 256 blocks, at least
52), one step. Blocks with enough valid hours (20/24, 140/168) are rescaled from their
observed hours; invalid hours and missing blocks are linearly interpolated in log space. The
1d and 1w block forecasts cover $[S-1\,\mathrm{h}, S+H-1\,\mathrm{h})$, a seasonally neutral
one-hour shift that is part of the model specification. Inference runs on CPU.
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
Interpolation in $z$ is exact when log-RV is normal; linear interpolation in $u$ biased the
mean by $+1.1$ % at $\sigma = 0.8$ and was replaced before go-live. Chronos-2 is queried at
levels 0.01, 0.05, 0.1, …, 0.9, 0.95, 0.99, and Moirai-2 at 0.1, …, 0.9. TTM is a point
forecaster of log-RV: $F = \exp(\mu + S_2/2)$ with fixed per-horizon constants
$S_2 = 0.8575, 0.7353, 0.5649$ (1h, 1d, 1w) estimated on BTC 2020–2025. Moirai-2 and TTM
run in isolated environments because their dependencies conflict with the main one.
<!-- source: docs/DECISIONS.md ADR-009; docs/PROTOCOL.md §8, amendment A6; src/volarena/models/tsfm.py, legacy.py -->

**Implied volatility.** `dvol` converts Deribit's DVOL index into
$F = (\mathrm{DVOL}/100)^2 \cdot H/8760$, using the last print at or before $S-1$ h and
issuing nothing if it is older than 3 h. It exists for BTC and ETH only, is reported in
every table and in the MCS, and is not part of the H1 family.
<!-- source: docs/PROTOCOL.md §8, amendment A2; docs/PREREGISTRATION.md amendment A2 -->

**Fine-tuned TSFM (amendment A5).** H2 asks whether fine-tuning helps at 1h. The recipe was
fixed before any fine-tuning run and before the 1h backtest ranking of TSFMs was available.
Only Chronos-2 shipped a documented forecasting fine-tuning API, so H2 tests one model,
`chronos-2-ft`: `amazon/chronos-2` at `29ec3766`, LoRA [@hu2021lora] with the library
default configuration, learning rate $10^{-5}$, 1,000 steps, batch 64, context 2,048,
prediction length 2, seed 20261130, trained on log hourly RV of the three assets from
2020-01-01 to 2025-12-31 with no validation set. The holdout 2026-01-01 to 2026-11-28 is
confirmatory-secondary. The checkpoint is pinned by SHA-256 and the model enters the live
benchmark once it is published. [[RESULTS: chronos-2-ft entry date and SHA-256]]
<!-- source: docs/PREREGISTRATION.md amendment A5; README.md "Models" -->

# Statistical design

## Losses and pairwise tests

For a forecast $F$ of a realized variance $\mathrm{RV}$,
$$
L^{\mathrm{QLIKE}}(\mathrm{RV}, F) = \frac{\mathrm{RV}}{F} - \log\frac{\mathrm{RV}}{F} - 1,
\qquad
L^{\mathrm{MSE}} = (\mathrm{RV}-F)^2 .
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
$n^{1/3}$, seed 20261130) lies inside $[-m, m]$. The MCS [@hansen2011mcs] is computed at
10 % with the $T_{\max}$ statistic, fixed before go-live because the range statistic
excluded HAR on the BTC 1d backtest ($p = 0.004$) on the strength of one window, while
pairwise DM found no difference ($p \approx 0.5$). The robustness set is DM on QLIKE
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
a true $\theta$ on the real paired PR and BT loss series by multiplying every TSFM loss by
$c = e^{\theta}\bar L_b/\bar L_m$, which keeps tails, dependence and positivity, resamples
2,000 stationary-bootstrap paths per series, and applies the pre-registered tests at the
worst-case Holm level $\alpha/9 = 0.0056$. One live 1h day carries the information of
$f = 18.8$ PR windows (the PR 1h sample keeps every 7th hour; minimum over pairs 12.2).
<!-- source: docs/POWER.md §1 -->

| Horizon | DM, $\lvert\theta\rvert = 0.10$ | DM, $\lvert\theta\rvert = 0.20$ | Equivalence, $m = 0.05$ | Equivalence, $m = 0.10$ |
|---|---:|---:|---:|---:|
| 1h | 380 | 118 | 1,369 | 341 |
| 1d (PR / BT) | 12,425 / 6,254 | 3,541 / 1,965 | 48,913 / 22,874 | 12,240 / 5,704 |
| 1w | 15,760 | 5,487 | 48,958 | 12,208 |

: Days needed for 80 % power (pooled across assets, $\alpha/9$, $\theta = 0$ for equivalence).
<!-- source: docs/POWER.md §3 -->

At 1d, detecting $|\theta| = 0.10$ would take roughly 17 to 34 years. At 1h, H1 is answered
within about a year for $|\theta| \ge 0.10$, and H1e at a 0.10 margin within one to two
years; the 0.05 margin needs about four years at any horizon. The primary family therefore
moved to 1h. The 1d tests are secondary, with a single analysis at day 365 reported as
underpowered, and 1w is descriptive.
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
Both factors were calibrated by simulation ($\kappa$: null rejection at most $\alpha_i$ on
every series, 1.127 at $f = 18.8$ and 1.33 at $f = 12.2$; $\kappa_e$:
$P(\text{equivalence} \mid \theta = \pm m) \le \alpha_i$) and are never re-estimated. At
$\alpha/9$ the uninflated boundary $c_k$ falls from 5.58 at day 90 to 2.87 at day 365.
<!-- source: docs/POWER.md §4; docs/PREREGISTRATION.md amendment A4 -->

**Margins and futility.** The margins form a fixed sequence: $m = 0.10$ is confirmatory,
then $m = 0.05$ at the same looks. Futility is non-binding: from half of each arm's horizon
on, an arm closes when its conditional power falls below 10 %; if both close, the result is
"inconclusive".
<!-- source: docs/PREREGISTRATION.md amendment A4; docs/POWER.md §4 -->

**Operating characteristics.** Pooled, at $\alpha/9$ with $m = 0.10$: if $\theta = -0.20$,
DM rejects with probability 1.00 at a median of 120 days; if $\theta = \pm 0.10$, with
probability 0.80 ($-$) and 0.64 ($+$); if $\theta = 0$, DM rejects with probability 0.004
and equivalence is declared with probability 0.98 at a median of 480 days. In the
$f = 12.2$ worst case, power at $\theta = -0.10$ falls to 0.43.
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

Sections 7.1–7.5 are pre-live. They come from frozen-code backtests at tag `protocol-v1.0`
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
To compare all TSFMs on the same hours, Table 4 uses the *common window*: from the latest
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
below 1 on BTC and SOL. TTM is the only point forecaster; its mean is
$\exp(\mu + S_2/2)$ with a fixed variance correction. The other four derive the mean from a
predictive distribution that adapts to the current state. Because QLIKE is minimised by
the conditional mean, a fixed correction is wrong in most hours, and this is consistent with
TTM's pattern, although our design cannot separate the output type from the rest of the
architecture.
<!-- source: docs/results-v1.md (common-window table); docs/PROTOCOL.md §8 amendment A6 -->
This window contains no event comparable to the crash of 2025-10-10 (Section 7.2), so
whether the advantage survives a tail event is a question for the live sample.

## One hour decides the ranking (shortcut 3)

On 2025-10-10, 21:00–22:00 UTC, during a crypto crash, the QLIKE difference between TimesFM
2.5 and Log-HAR-S on BTC was $+271$, against about $0.1$ on a typical hour. The PR samples of
TimesFM 2.5 (from 2025-10-01), TiRex (2025-05-26) and TTM (2024-10-08) contain this hour;
those of Chronos-2 (2025-10-30) and Moirai-2 (2025-11-04) do not. Table 5 shows what that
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

The mechanism is the shape of QLIKE, $\mathrm{RV}/F - \log(\mathrm{RV}/F) - 1$, which grows
linearly in $\mathrm{RV}/F$ when a forecast is far too low. The loss differential has excess
kurtosis of 180–200 at 1h and 80–90 at 1d on PR, and the top 1 % of windows carry 20–40 % of
its absolute deviation, while its autocorrelation is negligible. The same tails bias the DM
test. Under an imposed null, the simulated rejection rate at a nominal $\alpha/9 = 0.0056$
is 0.074 after one week and 0.011 after a year at 1h, and 0.140 after 90 days at 1d (Table
6). The distortion goes almost entirely towards a spurious TSFM win, because samples that
miss the rare windows in which a TSFM forecast fails badly favour the TSFM. Choosing a
sample that excludes a tail event and testing too early are two forms of the same shortcut.
<!-- source: docs/POWER.md §2 -->

| Live days | 7 | 30 | 90 | 365 |
|---|---:|---:|---:|---:|
| 1h | 0.074 | 0.047 | 0.021 | 0.011 |
| 1d (PR) | — | 0.058 | 0.140 | 0.059 |

: Simulated null rejection rate of the DM test at nominal 0.0056 (pooled across assets).
<!-- source: docs/POWER.md §2 -->

This is why the calibrated factor $\kappa$ exists and why no confirmatory statement is made
before day 90: an early leaderboard that shows a TSFM ahead with a nominally significant DM
test is what this mechanism produces under the null.

## Pre-registered post-release tests

Table 7 reports the pre-registered H1 tests on PR at 1h.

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

After Holm, the TSFM beats the benchmark for Chronos-2 on BTC, SOL and pooled, and for
Moirai-2 on BTC. Chronos-2 is exploratory, because its PR results were seen before the
freeze. The Moirai-2 BTC result is confirmatory-secondary but uses the same windows as the
common window. Every other 1h test is inconclusive, and no PR series at any horizon
establishes equivalence: no TOST interval lies inside $\pm 0.05$, nor even inside
$\pm 0.10$.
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
asset while DM gives $p \ge 0.35$. "Better on average" and "better on most days" are
different claims, and the data separate them.
<!-- source: docs/results-v1.md (PR main table; PR robustness table; common-window table) -->

[[RESULTS: dvol against log-har at 1d and 1w on PR, and VRP-sign hit rate (not in docs/results-v1.md; in the 1h MCS, dvol is outside the 90 % set on every sample)]]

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
interest. The relative performance of TSFMs against HAR drifts over time for reasons other
than pretraining overlap, so a backtest-to-clean DiD cannot isolate contamination. We find
an effect of shortcut 2 on *significance* (BT wins that PR does not confirm) but not a
measurable effect on *accuracy*, and we report this as a limit of the design, not as
evidence that contamination is absent.
<!-- source: docs/results-v1.md (H3 table, PR; columns placebo_*, mde) -->

## Stress and risk translation

**H4.** The ex-ante stress DiD does not show that econometric models hold up better in
stress. Of 30 TSFM × asset × horizon cells (1h and 1d), one interval excludes zero:
Moirai-2 on BTC at 1h ($+0.483$, $[0.066, 0.866]$). Point estimates are positive for
Chronos-2 and Moirai-2 and negative for TimesFM 2.5 and TiRex at 1h, a split that follows
the PR start dates of Table 5; stress windows number 47–188 at 1h and 12–52 at 1d.
<!-- source: docs/results-v1.md (H4 stress table) -->

**VaR.** For the 1d 99 % VaR on each model's PR sample, the naive models under-cover
under the normal quantile: `rw` violates in 2.7–3.3 % of days and `ewma` in 2.0–2.4 %, with
Kupiec $p \le 0.01$ on every asset. ETH is miscalibrated for almost every model: 11 of 12
are rejected at 5 % (violation rates 1.9–3.5 %), GARCH being the exception ($p = 0.088$).
With Student-$t_5$ quantiles most rejections disappear: `rw` is still rejected on BTC, and
`rw`, `ewma`, TimesFM 2.5 and TiRex on ETH ($p \le 0.043$); nothing is rejected on SOL. Christoffersen's independence test never
rejects ($p \ge 0.25$), so violations do not cluster. For VaR, the tail of the return
distribution matters more than the variance forecast.
<!-- source: docs/results-v1.md (Risk translation, VaR 99 % normal and t5 tables) -->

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
a property of any model. One hour moves TimesFM 2.5's 1h ratio on BTC by 0.37 and reverses its
ranking against the benchmark on two of three assets. Studies that evaluate each model from
its own release date, or that end a sample just before a crash, can therefore report a
"win" or a "loss" that depends on the calendar. We draw three practical rules. Compare
models on common windows. Report the ratio without the worst window and the share of
windows won alongside the mean. And do not read a significant DM test from a sample that
has not yet contained a tail event; pre-register how long to wait.
<!-- source: docs/results-v1.md (tail sensitivity table: TimesFM 2.5 BTC 1.215 → 0.842) -->

**What a "win" means.** QLIKE penalises under-prediction heavily, so a model can be better on
most hours and worse on average, as TimesFM 2.5 and TiRex are on their PR samples, or the
reverse, as TTM is. The pre-registered estimand is the mean, because that is what QLIKE
ranks and what a risk manager pays for in a crash; the rank-based tests describe the typical
hour. A claim of superiority should say which one it means.

**The thesis.** The recorded thesis is that TSFMs match but do not beat a properly specified
HAR. The pre-live evidence is mixed. Against the seasonal benchmark, the probabilistic TSFMs
are ahead on BTC and SOL on a common, crash-free window, both on average and on most hours,
and Chronos-2 is ahead on all three assets. On samples that contain the crash, the mean
advantage of two of them disappears. The distinction between probabilistic and point
forecasters suggests that, under QLIKE, the value of a TSFM lies in its predictive
distribution, not in its point path. The live test, with its pre-registered waiting rule,
decides.

**What the design does not establish.** A live sample removes both leakage channels for the
forecasts it contains, but it does not make the models comparable in other respects. The
TSFMs run zero-shot with one input specification fixed in advance, so a TSFM that would do
better with another context or transform is not given that chance; this is deliberate,
because a fixed specification cannot be tuned on test data.

**Limitations.**

- *One venue and three correlated assets.* All data come from Binance spot, and BTC, ETH and
  SOL are highly correlated, so the hypotheses of each family are far from independent. Holm
  is valid under dependence but conservative.
  <!-- source: docs/DECISIONS.md §1 -->
- *CPU inference.* TSFMs run on CPU within a 45-minute issuance slot, which favours small
  checkpoints (Moirai-2 is run in its small version) and rules out ensembles.
  <!-- source: docs/PREREGISTRATION.md §3; docs/PROTOCOL.md §8 -->
- *DVOL* includes a variance risk premium, covers BTC and ETH only, and is annualised over 30
  days; it measures what the options market prices, not its best forecast.
- *Power and design inputs.* The 0.05 equivalence margin needs about four years at any
  horizon. The power study used the pre-freeze Chronos-2 series ($\hat\theta = +0.031$ at
  1h), while the frozen-code pooled 1h ratio of 0.830 corresponds to
  $\hat\theta \approx -0.19$, and live tails may be heavier than those of one PR year.
  <!-- source: docs/POWER.md §2, §3, §5; docs/results-v1.md (PR main table, chronos-2 1h pooled 0.8301; log computed) -->
- *Amendment on the go-live date.* A4 was adopted after three 1h windows had closed; the
  provisional score of the first was displayed once. The design used backtest and
  post-release data only, and the amendment records this.
  <!-- source: docs/PREREGISTRATION.md, amendment A4 full text -->
- *Placebo.* The H3 placebo shows that the DiD does not isolate contamination. A staggered
  event study across release dates is planned but not pre-registered.
  <!-- source: docs/DECISIONS.md §5 -->

# Reproducibility

The code is MIT-licensed and the forecasts and scores are CC BY 4.0. The repository is
`github.com/Ahmed-Berrada/volarena`: code on `main` (tag `protocol-v1.0`), live state on the
orphan branch `live`, served as static files (scores with `status` and `final`, ledger,
forecasts, TSA tokens, proofs and reconciliation log).
<!-- source: README.md; docs/DATA_API.md -->

```bash
uv sync && uv sync --group tsfm   # Python 3.12, locked; adds Chronos-2, TimesFM 2.5, TiRex
uv sync --project legacy/moirai && uv sync --project legacy/ttm
uv run pytest -q
bash scripts/make_results_v1.sh          # regenerates docs/results-v1.md from results/v1/
uv run python scripts/power_study.py     # docs/POWER.md (fixed seeds)
uv run volarena look                     # group-sequential decision; refuses before day 90
uv run volarena verify && uv run volarena verify-timing && uv run volarena verify-tsa
```

A single RFC 3161 token can be checked without the package with `openssl ts -verify`
against the CA files in `docs/tsa/`, the Sigstore attestations with `gh attestation verify`,
and the daily anchors with `ots verify`.
<!-- source: README.md "How conclusions are reached"; docs/DATA_API.md "Examples"; docs/PROTOCOL.md §8 amendment A1 -->

**Transparency note: an analysis bug.** While generating the frozen-code results we found
that the analysis misread the spacing between kept windows. Under pandas 3, timestamps
parsed from strings get an inferred resolution (seconds or microseconds), so the raw
integer values were not nanoseconds. The spacing then came out as one hour for every
series: weekly windows looked hourly, so the HAC lag and the small-sample correction of
@harvey1997 treated a 1d or 1w window as 24 or 168 observations instead of one, and the 1d
and 1w DM statistics were inflated. The spacing is now computed after an explicit conversion to
nanoseconds. All numbers in this paper come from `docs/results-v1.md` as regenerated after
the fix; the forecasts themselves were not affected.
<!-- source: src/volarena/analysis.py (`_step_hours` and its comment); src/volarena/analysis.py `hac_lag` -->

# Acknowledgements and licences {.unnumbered}

TiRex is built with technology from NXAI (NXAI Community License). Moirai-2 weights are
CC-BY-NC-4.0 and are used in a non-commercial research benchmark. TTM r2 is Apache-2.0.
<!-- source: README.md "Models"; src/volarena/models/legacy.py -->

# References {.unnumbered}

::: {#refs}
:::

\appendix

# Appendix: Amendment log {.unnumbered}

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

**Amendment A4, disclosure (summary).** At the date of A4, three 1h windows had closed, and
the provisional scores of the first one (17:00–18:00 UTC) had been displayed once on the
operator's terminal and on the public leaderboard. The design was derived from backtest and
post-release data only and does not use them. A4 replaces both the earlier descriptive
interim look (2027-02-14) and the fixed confirmatory date (2027-12-01).
<!-- source: docs/PREREGISTRATION.md "Amendment A4, full text"; docs/PROTOCOL.md §8 amendment A7 -->
