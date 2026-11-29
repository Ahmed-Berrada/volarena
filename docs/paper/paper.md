---
title: "Two Shortcuts That Manufacture a Foundation-Model Win: A Live, Pre-Registered Benchmark of Realized-Volatility Forecasts"
author:
  - Ahmed BERRADA
date: "Draft, 29 November 2026"
abstract: |
  Zero-shot time-series foundation models (TSFMs) are increasingly reported to match or beat
  econometric models at forecasting financial volatility. We argue that two common
  evaluation shortcuts can manufacture such a result, and we test the claim prospectively.
  The first shortcut is a mis-specified benchmark: at the one-hour horizon, a heterogeneous
  autoregressive (HAR) model without intraday seasonality is easy to beat. The second is a
  backtest period that may overlap the models' pretraining data. A third problem amplifies
  both: under the heavy tails of the QLIKE loss differential, the Diebold–Mariano test
  over-rejects in small samples, and it does so almost entirely in the direction of a
  spurious TSFM win. We describe VolArena, a live benchmark that forecasts the realized
  variance of BTC, ETH and SOL (Binance spot) at 1h, 1d and 1w with fourteen live models
  (naive and econometric baselines, five zero-shot TSFMs from five developers, and Deribit
  implied volatility), plus a fine-tuned TSFM whose recipe was frozen in advance. Every forecast is
  hash-chained into a public append-only ledger and timestamped by two RFC 3161 authorities
  before its window opens. The hypotheses, tests, margins and a calibrated group-sequential
  design were pre-registered before any live outcome was analysed. Pre-live evidence
  supports the mechanism: adding hour-of-day effects to Log-HAR lowers 1h QLIKE by 6–11 %
  (DM $p \le 0.001$ on every asset and sample), which turns an apparent Chronos-2 win over
  Log-HAR into a tie with Log-HAR-S. On clean post-release data, Chronos-2 is not
  significantly different from the benchmark at any horizon. Confirmatory live results will
  be added at the pre-registered looks, the first on 27 February 2027.
keywords: [realized volatility, foundation models, forecast evaluation, pre-registration, QLIKE, Diebold–Mariano, group-sequential tests, cryptocurrency]
bibliography: refs.bib
link-citations: true
numbersections: true
geometry: margin=1in
fontsize: 11pt
---

<!--
Status: draft. Every number carries an HTML comment naming the file in docs/ it comes from.
Placeholders of the form [[RESULTS: ...]] will be filled from docs/results-v1.md (frozen-code
backtests) and from the live looks (`volarena look`). HTML comments are dropped by pandoc.
-->

# Introduction

Time-series foundation models (TSFMs) are pretrained on large corpora of heterogeneous
series and forecast new series without task-specific training. Their use in finance is
growing, and volatility is a natural target: realized variance is persistent, positive and
observed at high frequency. Recent studies compare zero-shot TSFMs with HAR-type
econometric models [@corsi2009] on daily realized volatility of equities and indices
[@brini2026; @goel2025], and pre-registered evaluations have begun to appear for index
futures [@upadhyay2026]. The results are mixed, and the comparisons are backtests.

This paper asks a narrower question: how much of an apparent TSFM advantage in volatility
forecasting is produced by the way the comparison is set up? We identify two shortcuts and
one statistical trap.

1. **A non-seasonal benchmark at intraday horizons.** Intraday volatility has a strong
   hour-of-day pattern [@andersen1997]. A HAR model without hour-of-day terms cannot
   represent it, while a TSFM given a long hourly context can. At 1h, beating plain HAR or
   Log-HAR therefore says little about forecasting skill.
2. **Backtest periods that may overlap pretraining.** A TSFM evaluated on years that may be
   in its training corpus is not evaluated out of sample. Information can leak through
   direct sample overlap or through correlated series covering the same period
   [@meyer2025leakage].
3. **Heavy-tailed QLIKE differentials.** The QLIKE loss [@patton2011] is the standard robust
   loss for variance forecasts, but its differentials have excess kurtosis in the hundreds
   at 1h and 1d (Section 7.3). In samples of a few months, the heteroskedasticity- and
   autocorrelation-consistent (HAC) Diebold–Mariano (DM) test [@diebold1995; @harvey1997]
   over-rejects, and it does so mostly when the sample misses the rare windows in which a
   TSFM forecast fails badly. An early "TSFM wins" is then more likely to be noise than a
   finding.

VolArena is a benchmark built to avoid all three. Its stated thesis, recorded before go-live,
is that *on clean data, TSFMs match but do not beat a properly specified HAR*.
<!-- source: docs/DECISIONS.md §1; docs/PREREGISTRATION.md §1 -->
The live ledger is the credibility argument, not the thesis.

**Contributions.**

- A live, prospective benchmark of realized-variance forecasts for three crypto assets at
  1h, 1d and 1w, with fourteen live models, including five zero-shot TSFM families from
  five developers and the options market's implied volatility, and a fine-tuned TSFM whose
  recipe is frozen (Section 5).
- A proof-of-timing design for forecasts: a hash-chained, append-only ledger, two
  independent RFC 3161 timestamps per ledger entry, a Sigstore transparency-log
  attestation, and a daily Bitcoin anchor via OpenTimestamps. A forecast enters the tests
  only if a verified third-party timestamp precedes its window (Section 4).
- A pre-registered statistical design with a pre-live power study. The study moves the
  primary horizon from 1d to 1h, and it documents the DM over-rejection under heavy tails.
  The design that results is group-sequential, with simulation-calibrated O'Brien–Fleming
  boundaries, an equivalence arm, Holm correction and non-binding futility (Section 6).
- Pre-live evidence on the first shortcut. Seasonality alone is worth 6–11 % of QLIKE at
  1h, and it is enough to turn a Chronos-2 "win" into a tie (Section 7.1).
  <!-- source: docs/results-backtest-baselines.md; docs/results-post-release.md -->
- A negative result on the second shortcut. A difference-in-differences (DiD)
  between backtest and post-release relative accuracy does not isolate contamination,
  because a placebo DiD between two pre-release periods is often far from zero
  (Section 7.4).

The paper is written before the confirmatory results exist. Placeholders mark where they
will go. Everything stated as a result here is labelled exploratory or pre-live, and every
number is traceable to a dated file in the project repository.

# Related work

**Realized volatility forecasting.** The HAR model of @corsi2009 regresses future realized
variance on its daily, weekly and monthly averages and remains a hard benchmark. HARQ
[@bollerslev2016harq] lets the persistence depend on realized quarticity to account for
measurement error. GARCH [@bollerslev1986] and its asymmetric GJR variant [@glosten1993]
are the standard return-based alternatives. @andersen1997 document the intraday periodicity
that any intraday benchmark must model. Our realized variance uses the subsampling idea of
@zhang2005: we average sparse 5-minute estimators over offset grids.

**Forecast comparison.** @patton2011 shows that QLIKE and MSE rank variance forecasts
consistently when the target is a noisy but unbiased proxy, and that QLIKE is the more
robust of the two. Pairwise comparisons use the DM test [@diebold1995] with the
small-sample correction of @harvey1997 and a Newey–West long-run variance [@newey1987].
Multi-model comparisons use the Model Confidence Set (MCS) of @hansen2011mcs with the
stationary bootstrap [@politis1994].

**TSFMs for volatility and finance.** @brini2026 compares nine zero-shot TSFMs with eight
econometric models on realized volatility of 50 assets at 1, 5 and 22 days. It finds that
TSFMs generally do not beat the econometric models, with TTM narrowly ahead of Log-HAR on
QLIKE. @goel2025 find that TimesFM needs incremental fine-tuning to beat econometric
benchmarks. @upadhyay2026 report a pre-registered evaluation of TSFMs on intraday index
futures and find no skill beyond a no-change baseline once misleading metrics are removed.
VolArena differs in three ways: the sample is prospective and live, the main horizon is
intraday (1h), and the benchmark at that horizon is seasonal.

**Leakage and live evaluation.** @meyer2025leakage describe two leakage channels in TSFM
evaluation: direct train–test overlap, and temporal overlap between correlated series.
Live benchmarks close both channels by scoring only forecasts made before the data exist.
TS-Arena [@meyer2025tsarena] is a live pre-registration platform, so far mainly for energy
series. LiveHouse-TS [@wen2026livehouse] is a continuously updated benchmark that evaluates
TSFMs on data arriving after their release. Bittensor's Synth subnet scores live crypto
price distributions. VolArena does not claim to be the first live benchmark. It is narrower:
realized variance, QLIKE, econometric benchmarks specified for each horizon, and
third-party timestamps on every forecast.

**Models.** The zero-shot TSFMs are Chronos-2 [@ansari2025chronos2], TimesFM 2.5
[@das2024timesfm; @timesfm25card], TiRex [@auer2025tirex], Moirai 2.0 [@liu2025moirai2] and
Tiny Time Mixers r2 [@ekambaram2024ttm]. The fine-tuned model uses LoRA [@hu2021lora].

**Sequential and equivalence testing.** We use the Lan–DeMets alpha-spending approach
[@lan1983] with O'Brien–Fleming-type boundaries [@obrien1979], equivalence by two one-sided
tests (TOST) [@schuirmann1987] in its repeated-confidence-interval form, Holm's step-down
correction [@holm1979] and its graphical group-sequential extension [@maurer2013]. The
risk translation uses the Kupiec [@kupiec1995] and Christoffersen [@christoffersen1998]
tests.

**Proofs of timing.** RFC 3161 [@rfc3161] defines signed time-stamp tokens over a digest.
Sigstore [@newman2022sigstore] records signed attestations in the Rekor transparency log.
OpenTimestamps [@opentimestamps] aggregates digests into Bitcoin transactions.

# Data and target

**Venue and assets.** All series come from one venue, Binance spot, for the pairs BTCUSDT,
ETHUSDT and SOLUSDT. History is taken from the public archive (`data.binance.vision`) and
live bars from `data-api.binance.vision`. The venue never switches within a run. If Binance
becomes unreachable, the fallback is a full migration by dated amendment, never an
automatic switch, which would break comparability.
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
$M = 12$ (used by HARQ), the hourly log return $p_{h,60}-p_{h,0}$ (used by GARCH and the VaR
backtests), and the number of 1-minute bars received, $n_h$. An hour is *valid* iff
$n_h \ge 54$ (90 %).
<!-- source: docs/PROTOCOL.md §2.2; src/volarena/data/hourly.py; src/volarena/config.py -->

**Window target.** A window is the half-open UTC interval $[S, S+H)$ with $H \in \{1, 24,
168\}$ hours. 1h windows start on the hour, 1d windows at 00:00 and 1w windows on Monday
00:00. The target is $\mathrm{RV}_{[S,S+H)} = \sum_{h\in[S,S+H)} \mathrm{RV}_h$. A window
is *void* for every model, so that comparisons stay paired, if any hour is invalid or
missing, or if its RV is below $10^{-12}$, where QLIKE is undefined. The target definition
can never change after go-live.
<!-- source: docs/PROTOCOL.md §2.3, §3; docs/DECISIONS.md ADR-003 -->

**Late data and reconciliation.** Live bars can arrive late or be revised. Every scheduled
run in the 02:00 UTC hour recomputes the last three complete UTC days from the daily
archive files, overwrites the live-computed rows, and logs every change in RV or bar count
to a public reconciliation file. The archive is authoritative. Scores are *provisional*
until 72 h after the window closes and *final* afterwards. Only final scores enter tests.
<!-- source: docs/PROTOCOL.md §2.4 -->

**Data terms.** No price data is published. The public state contains only derived hourly
statistics (`rv`, `rq`, `ret`, `n_bars`, `valid`), forecasts, timestamps and scores.
<!-- source: docs/PROTOCOL.md §9 -->

# Live protocol

## Windows, information rule and issuance

A forecast for window $S$ may use hourly rows that *ended* at or before $S - 1$ h, i.e.
rows starting up to $S-2$ h. The hour $[S-1\,\mathrm{h}, S)$ is a gap that leaves time to
compute, publish and timestamp the forecast. The information set is reindexed to end exactly
at $S - 2$ h, and missing hours are appended as invalid rows, so every model forecasts the
right window and sees the missing hours as missing. If more than three trailing hours are
invalid, the window is skipped for every model.
<!-- source: docs/PROTOCOL.md §3; src/volarena/windows.py -->

A run at time $t$ may issue for $S$ only if $S - 1\,\mathrm{h} \le t < S - 15$ min. The
schedule runs at minutes 8, 23 and 38 of every hour, which gives each window three chances.
A (model, asset, horizon, window) already in the ledger is never reissued. Each asset and
each model runs in its own exception handler. Immediately before the ledger append, the
clock is read again and any record whose window opens within 2 minutes is dropped.
Immediately before `git push`, a publication guard drops the whole run if any unpublished
entry has a window opening within 2 minutes. A forecast that cannot be published in time
is therefore not issued at all.
<!-- source: docs/PROTOCOL.md §3; docs/DECISIONS.md ADR-004 -->

Backtests use the same code path as the live job. Econometric models are refitted on one
grid of origins, anchored at 2021-01-01 00:00 UTC every 168 h. For window $S$, a model is
fitted on the information set of the latest grid origin $\le S$ and predicts on the
information set of $S$. Live and backtest therefore produce identical forecasts for the
same $S$.
<!-- source: docs/PROTOCOL.md §4; docs/DECISIONS.md ADR-008 -->

## Ledger

Each run that issues forecasts appends them as canonical JSON lines (sorted keys, no
spaces, no NaN) to a daily forecast file, and appends one entry to `live/ledger.jsonl`:
$$
e_i = \{\texttt{seq}, \texttt{issued\_at}, \texttt{file}, \texttt{first\_line},
\texttt{n\_lines}, \texttt{batch\_sha256}, \texttt{prev}, \texttt{hash}\},
$$
where `batch_sha256` is the SHA-256 of the batch lines, `prev` is the previous entry's
`hash` (64 zeros at genesis), and `hash` is the SHA-256 of the canonical entry without
`hash`. Each record holds the model identifier and version, asset, symbol, source, horizon,
window, issue time, last information row, number of stale hours, the forecast (total
variance over the window), the protocol version and the code commit. For TSFMs it also holds
the native log-quantiles at levels 0.1 to 0.9. The genesis entry carries the SHA-256 of the
protocol, the pre-registration and the decision record, and the code is tagged
`protocol-v1.0` at that commit.
<!-- source: docs/PROTOCOL.md §5.1–5.2 -->

Live state lives on an orphan branch `live`, separate from the code on `main`. A
verification command checks sequence contiguity, every hash link, every batch hash, that
batches tile each forecast file without gaps or overlaps, the record schema, the absence of
duplicates, the single source, and that every record was issued at least 15 minutes
before its window. A second command walks the git history of `live` and checks that every
past ledger is a prefix of the current one (append-only). Both run before every push and
daily in CI.
<!-- source: docs/PROTOCOL.md §5.3; docs/DECISIONS.md §7 -->

## Proofs of timing

Git commit dates can be forged, and the platform's activity log is kept for only 90 days,
so neither can serve as a proof. After each ledger append, the job requests an RFC 3161
token [@rfc3161] over the entry `hash` from two independent time-stamping authorities,
`freetsa.org` and `timestamp.digicert.com`, and stores both tokens. Tokens are verified with
`openssl ts -verify` against CA certificates pinned in the repository. The proof time of an
entry is the earliest verified TSA `genTime`. Because the hash chain links every entry to
all earlier ones, a token on entry $i$ also dates every entry before it.
<!-- source: docs/PROTOCOL.md §5.4; docs/DECISIONS.md ADR-005 -->

Two further proofs were added by amendment A1 on the go-live date. Every publishing run
records a Sigstore build-provenance attestation [@newman2022sigstore] of the ledger and of
the day's forecast files in the Rekor transparency log. Once a day, the ledger head is
anchored in Bitcoin with OpenTimestamps [@opentimestamps]. A forecast thus carries three
proofs from independent operators (two TSAs and Rekor) and a daily public-blockchain anchor.
<!-- source: docs/PROTOCOL.md §8, amendment A1 -->

**Validity rule.** A forecast is *valid* iff its entry is in the append-only chain and at
least one verified RFC 3161 timestamp is earlier than $S$. Amendment A1 keeps the RFC 3161
tokens as the deciding proof and treats Rekor and OpenTimestamps as additional evidence.
Each scored forecast gets a status, checked in this order: `late` if issued at or after $S$
(not scored), `void` (not scored), `unproven` if no verified timestamp precedes $S$ (scored
and shown, but excluded from tests), and `ok` otherwise. Only final `ok` scores enter
tests.
<!-- source: docs/PROTOCOL.md §5.5, §6, §8 -->

## What is published

All forecasts are published in clear before their windows open. A commit–reveal scheme
would add nothing for the benchmark's own models. The public branch serves as a static
API: hourly statistics, daily forecast files, the ledger, the TSA tokens, the verified
proof times, the scores with their status and finality flag, and the reconciliation log.
A static leaderboard is rebuilt on every run and is descriptive only.
<!-- source: docs/PROTOCOL.md §5.5, §6, §7; docs/DATA_API.md -->

# Models

Every model forecasts the total variance over $[S, S+H)$ from the information set of $S$.
Table 1 lists the fourteen live models and the fine-tuned model,
which enters once its checkpoint is published.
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
hours of the information set of $S$, with lags $k \in \{1, 24, 168, 720\}$ at 1h and
$\{24, 168, 720\}$ at 1d and 1w. The target is the per-hour mean RV of the window,
$y_S = \mathrm{RV}_{[S,S+H)}/H$. The seasonal benchmark at 1h is
$$
\log y_S = \beta_0 + \sum_{k} \beta_k \log \overline{\mathrm{RV}}^{(k)}_S
+ \sum_{j=1}^{23}\gamma_j\,\mathbb{1}\{\mathrm{hour}(S) = j\} + \varepsilon_S,
\qquad
F_S = H\exp\bigl(\hat y_S + \hat\sigma^2_\varepsilon/2\bigr),
$$
estimated by OLS on the last two years of origins whose target window lies inside the
information set. The lognormal correction $\hat\sigma^2/2$ was kept deliberately: switching
to a smearing estimator after seeing results was rejected, because changing the benchmark
after the fact is worse than a textbook correction. Level models (`har`, `harq`) go through
an insanity filter: a forecast outside the range of the training targets, or $\le 0$, is
replaced by the 30-day mean hourly RV times $H$. The same fallback applies when a fit fails.
<!-- source: docs/PREREGISTRATION.md §3; docs/DECISIONS.md ADR-008; src/volarena/models/classic.py -->

**GARCH family.** At 1h the model is fitted on the last 2,160 hourly returns and the target
hour is the second step ahead. At 1d and 1w it is fitted on the last 1,000 non-overlapping
24 h returns ending at $S-1$ h; the forecast is one step at 1d and the sum of seven steps at
1w. Returns of invalid hours are dropped, not zero-filled.
<!-- source: docs/PREREGISTRATION.md §3 -->

**Benchmark selection.** At each horizon, the benchmark is the econometric model with the
lowest mean QLIKE ratio pooled across assets *on the backtest sample only*. This gives
`log-har-s` at 1h and `log-har` at 1d and 1w.
<!-- source: docs/PREREGISTRATION.md §4; docs/DECISIONS.md ADR-008 -->

**Zero-shot TSFMs.** Table 2 gives the pinned checkpoints. The release date is the date of
the pinned weights commit, or the package release for Moirai-2.
<!-- source: docs/PREREGISTRATION.md §3, amendment A6; src/volarena/models/tsfm.py, legacy.py -->

| Model | Checkpoint @ revision | Released | Package |
|---|---|---|---|
| `chronos-2` | `amazon/chronos-2` @ `29ec3766` | 2025-10-30 | `chronos-forecasting` |
| `timesfm-2.5` | `google/timesfm-2.5-200m-pytorch` @ `1d952420` | 2025-10-01 | `timesfm[torch]==3.0.2` |
| `tirex` | `NX-AI/TiRex` @ `43ebaaff` | 2025-05-26 | `tirex-ts==1.4.2` |
| `moirai-2` | `Salesforce/moirai-2.0-R-small` @ `30f43ff0` | 2025-11-04 | `uni2ts==2.0.0` |
| `ttm` | `ibm-granite/granite-timeseries-ttm-r2` (three branches pinned) | 2024-10-08 | `granite-tsfm==0.3.12` |

: Zero-shot TSFM checkpoints (full revision hashes in the pre-registration).

*Input.* At 1h the context is the log hourly RV of the last 2,048 hours. The model forecasts
two steps (the gap hour, then the target hour) and step 2 is used. At 1d the context is the
log of non-overlapping 24 h RV sums ending at $S-1$ h (last 1,024 blocks), with one step. At
1w the forecast is *direct*: the log of non-overlapping 168 h sums ending at $S-1$ h (at most
256 blocks, at least 52), with one step. A block with at least 20/24 (1d) or 140/168 (1w)
valid hours is rescaled from its observed hours; otherwise it is missing. Invalid hours and
missing blocks are linearly interpolated in log space, under one rule for every model. The
1d and 1w block forecasts cover $[S-1\,\mathrm{h}, S+H-1\,\mathrm{h})$, a one-hour shift
that is seasonally neutral (it covers the same set of hours of the day). This shift is part
of the model specification; the scored target stays $[S, S+H)$. Inference runs on CPU with
four threads.
<!-- source: docs/PREREGISTRATION.md §3; docs/DECISIONS.md ADR-009, ADR-010 -->

*From quantiles to a mean.* QLIKE is minimised by the conditional mean of the variance, not
by its median. TSFMs return quantiles of log-RV, so a mean must be derived. Let
$q_1 \le \dots \le q_L$ be the native log-quantiles at levels $u_1 < \dots < u_L$, with
crossings repaired by a running maximum, and let $z = \Phi^{-1}(u)$. On the grid
$u_i = (i - 0.5)/1000$, $i = 1, \dots, 1000$, $Q(u_i)$ interpolates the $q_\ell$ linearly
in $z$. Outside $[u_1, u_L]$ it uses a normal tail with slope
$s = (q_L - q_1)/(\Phi^{-1}(u_L) - \Phi^{-1}(u_1))$. The forecast is
$$
F = \frac{1}{1000}\sum_{i=1}^{1000} \exp\bigl(Q(u_i)\bigr).
$$
Interpolation in $z$ is exact when log-RV is normal. Interpolation linear in $u$ was found
during implementation to bias the mean by $+1.1$ % at $\sigma = 0.8$, and it was replaced
before go-live.
<!-- source: docs/DECISIONS.md ADR-009; src/volarena/models/tsfm.py -->
Chronos-2 is queried at levels 0.01, 0.05, 0.1, …, 0.9, 0.95, 0.99, and Moirai-2 at
0.1, …, 0.9. TTM is a point forecaster of log-RV. Its forecast is
$F = \exp(\mu + S_2/2)$ with fixed per-horizon constants $S_2 = 0.8575, 0.7353, 0.5649$ (1h,
1d, 1w), estimated on BTC 2020–2025, and its records carry no quantiles. TTM's context uses
its fixed branch lengths (1,536 at 1h, 1,024 at 1d, 512 left-padded and masked at 1w).
Moirai-2 and TTM each run in an isolated environment, because their dependencies conflict
with the main one.
<!-- source: docs/PROTOCOL.md §8, amendment A6; src/volarena/models/legacy.py -->

**Implied volatility.** The `dvol` model converts Deribit's DVOL index (annualised, in
percent) into a variance forecast, $F = (\mathrm{DVOL}/100)^2 \cdot H/8760$. It uses the last
print at or before $S-1$ h and issues nothing if that print is older than 3 h. It exists
for BTC and ETH only. It is reported in every table and in the MCS, but it is not part of
the H1 family. The DVOL series itself is not redistributed.
<!-- source: docs/PROTOCOL.md §8, amendment A2; docs/PREREGISTRATION.md amendment A2 -->

**Fine-tuned TSFM (amendment A5).** H2 asks whether fine-tuning helps at 1h. The recipe was
fixed before any fine-tuning run and before the 1h backtest ranking of TSFMs was available.
On that date only Chronos-2 shipped a documented forecasting fine-tuning API, so H2 tests a
single model, `chronos-2-ft`. The base is `amazon/chronos-2` at revision `29ec3766`, adapted
with LoRA (library default configuration) at learning rate $10^{-5}$ for 1,000 steps, batch
size 64, context 2,048, prediction length 2 and seed 20261130. It is trained on the log
hourly RV of BTC, ETH and SOL from 2020-01-01 to 2025-12-31, with no validation set.
Inference is identical to the zero-shot 1h specification. The holdout from 2026-01-01 to
2026-11-28 is confirmatory-secondary, and the live sample starts at its first issued window.
The checkpoint is pinned by SHA-256, and the model enters the live benchmark only once the
checkpoint is published. [[RESULTS: chronos-2-ft entry date and SHA-256]]
<!-- source: docs/PREREGISTRATION.md amendment A5; README.md "Models" -->

# Statistical design

## Losses and pairwise tests

For a forecast $F$ of a realized variance $\mathrm{RV}$,
$$
L^{\mathrm{QLIKE}}(\mathrm{RV}, F) = \frac{\mathrm{RV}}{F} - \log\frac{\mathrm{RV}}{F} - 1,
\qquad
L^{\mathrm{MSE}} = (\mathrm{RV}-F)^2 .
$$
QLIKE is the primary loss; MSE is descriptive. Both belong to the family of @patton2011 that
ranks forecasts consistently under a noisy unbiased proxy.
<!-- source: docs/PROTOCOL.md §6 -->

For a TSFM $m$ and the benchmark $b$, let $d_t = L_{m,t} - L_{b,t}$ over the paired windows.
The DM statistic is
$$
\mathrm{DM} = \frac{\bar d}{\sqrt{\hat\Omega/n}}\cdot
\sqrt{\frac{n + 1 - 2h + h(h-1)/n}{n}},
$$
compared with a Student $t(n-1)$, where the second factor is the correction of @harvey1997
and $\hat\Omega$ is a Bartlett-kernel Newey–West long-run variance. In the confirmatory
analysis the lag is $\max(\lfloor 4(n/100)^{2/9}\rfloor, h-1, 24)$ for contiguous 1h series,
with $\lceil 24/\mathrm{step}\rceil$ in place of 24 when only every step-th window is kept,
and the plain rule at 1d and 1w. Block-bootstrap $p$-values are reported as robustness.
<!-- source: docs/PREREGISTRATION.md §5 "HAC"; docs/PROTOCOL.md §6; src/volarena/analysis.py -->

The effect size used for equivalence and for the power study is the log ratio of mean
losses,
$$
\theta = \log\frac{\bar L_m}{\bar L_b},
$$
which is negative when the TSFM is better. Equivalence (H1e) is a TOST [@schuirmann1987]:
it holds if the 90 % stationary-bootstrap confidence interval of $\theta$ (2,000
replications, mean block length $n^{1/3}$, seed 20261130) lies inside $[-m, m]$.
<!-- source: docs/PREREGISTRATION.md §5 -->

The Model Confidence Set [@hansen2011mcs] is computed at the 10 % level with the $T_{\max}$
statistic and a stationary bootstrap (2,000 replications, block length $n^{1/3}$). The
statistic was fixed before go-live for a concrete reason. On the 2021–2025 BTC 1d backtest,
the range statistic $T_R$ excluded HAR ($p = 0.004$) because of a single window with a
QLIKE difference of $-31$, while pairwise DM found no difference ($p \approx 0.5$); $T_{\max}$
gave $p = 0.28$.
<!-- source: docs/PROTOCOL.md §6 -->

**Robustness set.** DM on QLIKE winsorized at 1 % and 99 %; the Patton family with
$b \in \{-2\ (\text{QLIKE}), -1, 0\ (\text{MSE})\}$; the Wilcoxon signed-rank test; and
log-RV MSE (descriptive).
<!-- source: docs/PREREGISTRATION.md §5 -->

## Samples

For each TSFM $m$ with release date $r_m$, three non-overlapping samples are defined. The
backtest sample $\mathrm{BT}_m = [2021\text{-}01\text{-}01, r_m)$ may overlap pretraining.
The post-release sample $\mathrm{PR}_m = [r_m, \text{live start})$ is pseudo-out-of-sample
and lies after the release. The live sample LV starts at the model's first live forecast
and is confirmatory. Everything computed before the `protocol-v1.0` tag is exploratory,
including Chronos-2 on PR. TimesFM 2.5 and TiRex PR runs made with frozen code after the
tag are confirmatory-secondary, as are the PR samples of Moirai-2 and TTM.
<!-- source: docs/PREREGISTRATION.md §2, amendment A6; docs/DECISIONS.md ADR-011 -->

## Power study and the choice of 1h as primary horizon

The pre-registration first made 1d the primary horizon. A pre-live power study, run on the
go-live date before any live outcome was analysed, changed that (amendment A4). The study
imposes a true $\theta$ on the real paired PR and BT loss series by multiplying every TSFM
loss by $c = e^{\theta}\bar L_b/\bar L_m$, which keeps tails, dependence and positivity. It
then resamples paths with a stationary bootstrap (2,000 paths per series) and applies the
pre-registered tests at the worst-case Holm level $\alpha/9 = 0.0056$.
<!-- source: docs/POWER.md §1 -->

Live 1h windows are contiguous, while the PR 1h sample keeps every 7th hour. To translate,
the study estimates that one live day carries the information of $f = 18.8$ PR windows
(median over 12 baseline pairs; minimum 12.2).
<!-- source: docs/POWER.md §1 -->
Table 3 summarises the analytic number of days needed for 80 % power.

| Horizon | DM, $\lvert\theta\rvert = 0.10$ | DM, $\lvert\theta\rvert = 0.20$ | Equivalence, $m = 0.05$ | Equivalence, $m = 0.10$ |
|---|---:|---:|---:|---:|
| 1h | 380 | 118 | 1,369 | 341 |
| 1d (PR / BT) | 12,425 / 6,254 | 3,541 / 1,965 | 48,913 / 22,874 | 12,240 / 5,704 |
| 1w | 15,760 | 5,487 | 48,958 | 12,208 |

: Days needed for 80 % power (pooled across assets, $\alpha/9$, $\theta = 0$ for equivalence).
<!-- source: docs/POWER.md §3 -->

At 1d, detecting $|\theta| = 0.10$ would take roughly 17 to 34 years. The 1h horizon answers
H1 within about a year for $|\theta| \ge 0.10$, and H1e at a 0.10 margin within one to two
years. The 0.05 margin needs about four years at any horizon.
<!-- source: docs/POWER.md §3 -->
The primary family therefore moved to 1h. The 1d tests become secondary, with a single
analysis at day 365 that is reported as underpowered, and 1w is descriptive.
<!-- source: docs/PREREGISTRATION.md amendment A4 -->

## Primary family and group-sequential design

**H1 and H1e.** For each primary TSFM (Chronos-2, TimesFM 2.5, TiRex) and each asset, on LV
at 1h against `log-har-s`: H1 is a two-sided DM test of equal QLIKE, and H1e is equivalence.
The nine hypotheses of each arm are Holm-corrected [@holm1979]; a rejected hypothesis passes
its level to the others (graphical sequential Holm [@maurer2013]). The pooled-over-assets
series of each TSFM is reported at the fixed level $\alpha/9$. Moirai-2 and TTM form a
secondary family with the same tests under a separate Holm correction.
<!-- source: docs/PREREGISTRATION.md amendments A4, A6; src/volarena/sequential.py -->

**Looks.** The DM arm looks at days 90, 120, …, 330 and 365 after 2026-11-29. The
equivalence arm continues monthly to day 730. No confirmatory statement is made before day
90 (2027-02-27).
<!-- source: docs/PREREGISTRATION.md amendment A4; docs/POWER.md §4 -->

**Boundaries.** The DM arm spends the Holm level $\alpha_i$ over 365 days with a
Lan–DeMets O'Brien–Fleming-type function [@lan1983; @obrien1979] and rejects at look $k$
when $|t_k| \ge \kappa\,c_k$ with $\kappa = 1.15$. The equivalence arm uses repeated
confidence intervals $\hat\theta_k \pm \kappa_e\,e_k\,\widehat{\mathrm{SE}}_k$, with $e_k$ the
O'Brien–Fleming-type constants for level $2\alpha_i$ over 730 days and $\kappa_e = 1.20$.
Equivalence holds when the interval lies inside the margin. The inflation factors were
calibrated by simulation: $\kappa$ so that the simulated null rejection rate is at most
$\alpha_i$ on every series (1.127 at $f = 18.8$, 1.33 in the $f = 12.2$ worst case), and
$\kappa_e$ so that $P(\text{equivalence} \mid \theta = \pm m) \le \alpha_i$. Both factors are
fixed and are never re-estimated on live data. At $\alpha/9$ the uninflated DM boundary
$c_k$ falls from 5.58 at day 90 to 2.87 at day 365.
<!-- source: docs/POWER.md §4; docs/PREREGISTRATION.md amendment A4 -->

**Margins.** The margins form a fixed sequence: $m = 0.10$ is confirmatory, then $m = 0.05$
is tested at the same looks. Nested margins need no extra alpha. With 0.05 alone,
equivalence is not reachable within two years.
<!-- source: docs/PREREGISTRATION.md amendment A4; docs/POWER.md §4 -->

**Futility.** Futility is non-binding. From half of each arm's horizon on, an arm closes
when its conditional power falls below 10 %: under the current trend for DM, and assuming
$\theta = 0$ from then on for equivalence. If both arms close, the result is
"inconclusive". Futility never rejects, so it cannot inflate the type-I error.
<!-- source: docs/POWER.md §4 -->

**Operating characteristics.** Pooled across assets, at $\alpha/9$ with the calibrated
boundaries and $m = 0.10$: if $\theta = -0.20$, DM rejects with probability 1.00 at a
median of 120 days; if $\theta = \pm 0.10$, DM rejects with probability 0.80 ($-$) and
0.64 ($+$); if $\theta = 0$, DM rejects with probability 0.004 and equivalence is declared
with probability 0.98 at a median of 480 days. In the $f = 12.2$ worst case, power at
$\theta = -0.10$ falls to 0.43.
<!-- source: docs/POWER.md §4 -->

## Secondary hypotheses

**H2 (fine-tuning).** At 1h, `chronos-2-ft` beats `log-har-s`: a one-sided DM test at
$\alpha = 0.05$ on the A5 holdout and on LV after the model's entry.
<!-- source: docs/PREREGISTRATION.md §5, amendment A5 -->

**H3 (contamination gap).** The gap is a difference-in-differences of log QLIKE ratios,
$$
\Delta_m = \log\frac{\bar L_m}{\bar L_b}\Big|_{\text{clean}} -
\log\frac{\bar L_m}{\bar L_b}\Big|_{\mathrm{BT}_m},
$$
with clean = PR$_m$ and LV separately, at 1h and 1d. A positive value means the TSFM loses
relative accuracy on clean data. The 95 % CI comes from a moving-block bootstrap of each
sample independently. The placebo is the same DiD inside BT, comparing
$[2021\text{-}01\text{-}01, 2024\text{-}01\text{-}01)$ with $[2024\text{-}01\text{-}01, r_m)$;
it is expected to be near zero. The minimum detectable effect is reported.
<!-- source: docs/PREREGISTRATION.md §5 "H3"; docs/DECISIONS.md §8 -->

**H4 (stress).** Stress is defined *ex ante*: a window is a stress window if the benchmark's
forecast exceeds the 90th percentile of same-horizon realized RV over the windows that
closed in the preceding 365 days. The statistic is, per model, the log of mean QLIKE in
stress over mean QLIKE in normal windows, and then the DiD between the TSFM and the
benchmark, with the same bootstrap as H3. An ex-post definition would select windows on the
outcome, so ex-post stress and weekend windows are descriptive only.
<!-- source: docs/PREREGISTRATION.md §5 "H4"; docs/DECISIONS.md ADR-012 -->

**Risk translation.** The 1d 99 % value-at-risk is $z\sqrt{F}$, with $z$ from the normal
and from a standardized Student $t_5$. The return is the sum of hourly log returns over the
window. Coverage is tested with Kupiec's proportion-of-failures test [@kupiec1995] and
Christoffersen's independence test [@christoffersen1998]. TSFM log-RV quantile coverage at
0.1, 0.5 and 0.9 and the pinball loss are also reported. All of this is secondary.
<!-- source: docs/PREREGISTRATION.md §5 "Descriptive"; docs/DECISIONS.md ADR-013 -->

**Exclusions.** `void`, `late`, `unproven` and provisional scores are excluded from every
test, and their counts are reported. A model with no forecast for a window is dropped from
that window's paired comparisons. Live outages are listed with their dates.
<!-- source: docs/PREREGISTRATION.md §7 -->

# Results

Results in Sections 7.1–7.4 are pre-live. Unless stated otherwise they are *exploratory*:
they were computed before the protocol was frozen, with code that preceded the tag. The
1h PR sample keeps every 7th window (1,341 windows per asset); the 1d PR sample has 392
windows and the 1d BT sample 1,819.
<!-- source: docs/results-preliminary.md; docs/results-post-release.md; docs/results-backtest-baselines.md -->
Two specification details were finalised after these runs: the direct 1w aggregation for
TSFMs, and the quantile interpolation in $\Phi^{-1}(u)$. The exploratory Chronos-2 runs may
therefore differ in detail from the frozen-code reruns in `docs/results-v1.md`.
<!-- source: docs/results-preliminary.md §4; docs/DECISIONS.md ADR-009 -->

## The seasonal benchmark (shortcut 1)

Table 4 compares Log-HAR with Log-HAR-S at 1h on both pre-live samples.

| Asset | BT: QLIKE ratio log-har / log-har-s | BT: DM $p$ | PR: QLIKE ratio | PR: DM $p$ |
|---|---:|---:|---:|---:|
| BTC | 1.078 | < 0.001 | 1.097 | 0.001 |
| ETH | 1.073 | < 0.001 | 1.092 | 0.001 |
| SOL | 1.062 | < 0.001 | 1.113 | 0.001 |

: Cost of omitting intraday seasonality at 1h. BT: 2021–2025, 43,766 windows per asset.
PR: 2025-11-01 to 2026-11-27, 1,341 windows per asset. $p$-values as printed to three
decimals in the source tables (0.000 is shown as $< 0.001$).
<!-- source: docs/results-backtest-baselines.md (1h tables); docs/results-post-release.md (1h tables) -->

Dropping the hour-of-day dummies raises QLIKE by 6.2–7.8 % on BT and by 9.2–11.3 % on PR,
and the difference is significant on every asset in both samples. Seasonal Log-HAR is also
the best econometric model at 1h on every asset and sample, and the only one in the 90 %
MCS on BT.
<!-- source: docs/results-backtest-baselines.md; docs/results-post-release.md; docs/results-preliminary.md §1 -->
(The preliminary summary rounds this range to 8–11 %; the per-asset BT values are lower.)
<!-- source: docs/results-preliminary.md §1 -->

The effect on a TSFM comparison is direct. On PR at 1h, Chronos-2's mean QLIKE is 0.4283
(BTC), 0.5230 (ETH) and 0.3942 (SOL). Against Log-HAR (0.4748, 0.5300, 0.4298), that is a
ratio of 0.902, 0.987 and 0.917, a "win" on every asset. Against Log-HAR-S, the ratios are
0.990, 1.077 and 1.021, with DM $p$ = 0.858, 0.297 and 0.696: no difference.
<!-- source: docs/results-post-release.md (1h tables); ratios against log-har computed from those table values -->
A study that benchmarks a TSFM at 1h against a non-seasonal HAR would report a TSFM win
that the seasonal benchmark removes.

[[RESULTS: the same comparison for TimesFM 2.5, TiRex, Moirai-2 and TTM on PR 1h, from docs/results-v1.md]]

## Chronos-2 on clean post-release data

Table 5 reports exploratory PR results for Chronos-2 against the pre-registered benchmark.
The PR sample starts on 2025-11-01, after the pinned weights were published on 2025-10-30.

| Asset | 1d ratio | 1d DM $p$ | 1h ratio | 1h DM $p$ | 1w ratio |
|---|---:|---:|---:|---:|---:|
| BTC | 0.804 | 0.165 | 0.990 | 0.858 | 1.192 |
| ETH | 0.987 | 0.925 | 1.077 | 0.297 | 1.323 |
| SOL | 0.945 | 0.669 | 1.021 | 0.696 | 1.314 |

: Chronos-2 zero-shot, PR sample, exploratory. Ratio = QLIKE(Chronos-2)/QLIKE(benchmark);
benchmark Log-HAR at 1d and 1w, Log-HAR-S at 1h. 392 (1d), 1,341 (1h) and 55 (1w) windows.
<!-- source: docs/results-preliminary.md §2; docs/results-post-release.md -->

No difference is significant at any horizon, in either direction. The point estimates
favour Chronos-2 at 1d and the benchmark at 1w, where the 55 windows were computed with the
superseded seven-step daily aggregation and are descriptive. Chronos-2 is in the 90 % MCS
on every asset at 1d, 1h and 1w.
<!-- source: docs/results-preliminary.md §2, §4; docs/results-post-release.md (MCS p columns) -->
The pooled 1h log ratio on PR is $\hat\theta = +0.031$, and the pooled 1d value is
$-0.092$.
<!-- source: docs/POWER.md §2 -->
This is consistent with the thesis, but it is exploratory, and the PR sample is too short to
establish equivalence.

[[RESULTS: confirmatory-secondary PR results for TimesFM 2.5 and TiRex (H1, H1e, Holm), and secondary-family PR results for Moirai-2 and TTM, from docs/results-v1.md]]

[[RESULTS: dvol against log-har at 1d and 1w on PR, and VRP-sign hit rate, from docs/results-v1.md]]

## Heavy tails and DM over-rejection

The loss differential is not well behaved. Its excess kurtosis is 180–200 at 1h (PR), 80–90
at 1d (PR) and 280–690 at 1d (BT), while its first-order autocorrelation is negligible
(0.00–0.04). The top 1 % of windows carry 20–40 % of the absolute deviation of $d_t$.
<!-- source: docs/POWER.md §2 -->

Under the imposed null $\theta = 0$, the simulated rejection rates of the HAC DM test at a
nominal level of $\alpha/9 = 0.0056$ are well above nominal in short samples (Table 6).

| Live days | 7 | 30 | 90 | 365 |
|---|---:|---:|---:|---:|
| 1h | 0.074 | 0.047 | 0.021 | 0.011 |
| 1d (PR) | — | 0.058 | 0.140 | 0.059 |

: Simulated null rejection rate of the DM test at nominal 0.0056 (pooled across assets).
<!-- source: docs/POWER.md §2 -->

The distortion goes almost entirely in one direction. Bootstrap samples that miss the rare
windows in which the TSFM forecast fails badly show a spurious TSFM win. At 1d the test is
about ten times too liberal even after a year. At 1h it is 13 times too liberal after one
week and still about twice too liberal after a year. This is the reason for the calibrated
inflation factor $\kappa$ and for the rule that no confirmatory statement is made before
day 90.
<!-- source: docs/POWER.md §2, §4 -->
An early leaderboard that shows a TSFM ahead, with a nominally significant DM test, is
exactly what this mechanism produces under the null.

The same tail behaviour separates the mean from the typical day. In the frozen-code
results, the pre-registered DM test and the rank-based robustness tests sometimes disagree.
When they do, "better on average" and "better on most days" are different claims, and both
are reported.
<!-- source: scripts/make_results_v1.sh (header text of docs/results-v1.md) -->
[[RESULTS: cases where DM and Wilcoxon / winsorized DM disagree, from docs/results-v1.md]]

## The contamination gap and the failed placebo (shortcut 2)

At 1d, Chronos-2 *significantly beats* Log-HAR on BT for BTC (ratio 0.851, $p = 0.002$) and
ETH (0.879, $p < 0.001$), but not for SOL (0.998, $p = 0.974$). A pure backtest study would
report a TSFM win on two of three assets. On PR the significance disappears (Table 5).
<!-- source: docs/results-preliminary.md §3 -->

The H3 DiD, however, does not attribute this to contamination. It is $+0.002$ (95 % CI
$[-0.062, 0.074]$) for BTC, $+0.030$ ($[-0.033, 0.108]$) for ETH and $-0.010$
($[-0.062, 0.050]$) for SOL, and every interval covers zero. The loss of significance is
mostly a matter of sample size (392 windows against 1,819). In this exploratory data, H3 is
not supported for Chronos-2 at 1d.
<!-- source: docs/results-preliminary.md §3 -->

The pre-registered placebo weakens the DiD as an instrument. Comparing two periods that are
both inside BT, and so both possibly contaminated, the placebo DiD is often not near zero.
The relative performance of TSFMs against HAR drifts over time for reasons other than
pretraining overlap, so a backtest-to-clean DiD cannot cleanly isolate contamination.
<!-- source: scripts/make_results_v1.sh (header text of docs/results-v1.md) -->
[[RESULTS: placebo DiD and CI per TSFM, asset and horizon, and the MDE, from docs/results-v1.md, H3 table]]

The second shortcut therefore shows up in this data as an effect on *significance*: BT
yields significant TSFM wins that clean data does not confirm. We do not find a measurable
effect on *accuracy*. We report this as a limit of the design, not as evidence that
contamination is absent.

## Live results

[[RESULTS: live sample description, i.e. issuance rate, counts of late / void / unproven / provisional, outages with dates, share of missing forecasts per model, from live/scores.csv at the look date]]

[[RESULTS: primary family, 1h LV: per TSFM × asset, θ̂, DM t against 1.15·c_k, RCI against the margins 0.10 and 0.05, Holm state, futility state, decision at each look from day 90 (2027-02-27), from `volarena look`]]

[[RESULTS: secondary family (Moirai-2, TTM) at 1h LV, same format]]

[[RESULTS: 1d H1/H1e at day 365, labelled underpowered, with block-bootstrap p-values; 1w descriptive]]

[[RESULTS: H2 (chronos-2-ft) on the A5 holdout and on LV]]

[[RESULTS: H3 with clean = LV; H4 ex-ante stress DiD; MCS per asset × horizon × sample]]

[[RESULTS: risk translation: 1d 99 % VaR Kupiec / Christoffersen, normal and t5; TSFM quantile coverage and pinball loss from live `q` fields]]

# Discussion

**What a "win" means.** QLIKE penalises under-prediction of variance heavily, and its
differentials are dominated by a few windows. A TSFM can be better on most days and worse
on average, or the reverse. The pre-registered estimand is the mean, because that is what
QLIKE ranks and what a risk manager pays for. The rank-based robustness tests describe the
typical day. Neither replaces the other, and a claim of superiority should say which one it
means. The DM over-rejection result adds a practical rule: in short samples, a significant
TSFM win under QLIKE is more likely when the sample happens to contain no tail event. An
honest live benchmark has to wait, and it has to say in advance how long.

**What the design does and does not establish.** A live sample removes both leakage
channels for the forecasts it contains. It does not make the models comparable in other
respects. The TSFMs are run zero-shot with one fixed input specification, chosen in advance
for every model, so a TSFM that would do better with another context length or input
transform is not given that chance. This is deliberate: a fixed specification cannot be
tuned on test data. The econometric models are refitted weekly on two years of data.

**Limitations.**

- *One venue.* All data come from Binance spot. Venue-specific microstructure, outages and
  data revisions affect every model equally, but the results may not carry over to other
  venues.
  <!-- source: docs/DECISIONS.md §1 -->
- *Three correlated assets.* BTC, ETH and SOL are highly correlated, so the nine
  hypotheses of each family are far from independent, and the pooled series adds less
  information than three independent assets would. Holm is valid under dependence but
  conservative.
  <!-- source: docs/DECISIONS.md §1 -->
- *CPU inference.* TSFMs run on CPU with four threads in a scheduled job with a
  45-minute issuance slot. This favours small checkpoints (Moirai-2 is run in its small
  version) and rules out ensembles or test-time sampling. Larger variants may do better.
  <!-- source: docs/PREREGISTRATION.md §3; docs/PROTOCOL.md §8 -->
- *DVOL is not a forecast of realized variance.* Implied volatility includes a variance
  risk premium, so `dvol` is expected to be biased upwards. It measures what the options
  market prices, not its best forecast. It covers BTC and ETH only, and it is annualised
  over a 30-day horizon that matches none of ours exactly.
- *Power.* The 1d and 1w horizons cannot answer H1 or H1e in a realistic time. The 0.05
  equivalence margin, the one the thesis targets, needs about four years at any horizon.
  <!-- source: docs/POWER.md §3 -->
- *Design inputs.* The power study and the calibrations were derived from one PR year and
  BT. Live tails may be heavier. The study assumes that TimesFM 2.5 and TiRex behave like
  Chronos-2.
  <!-- source: docs/POWER.md §5 -->
- *Amendment on the go-live date.* Amendment A4 was adopted after three 1h windows had
  closed. The provisional score of the first window was displayed once. The design was
  derived from backtest and post-release data only, and the amendment records this.
  <!-- source: docs/PREREGISTRATION.md, amendment A4 full text -->
- *Placebo.* The H3 placebo shows that the DiD does not isolate contamination. A staggered
  event study across release dates is planned but not pre-registered.
  <!-- source: docs/DECISIONS.md §5 -->

# Reproducibility

The code is MIT-licensed and the forecasts and scores are CC BY 4.0. The repository is
`github.com/Ahmed-Berrada/volarena`: code on `main` (tag `protocol-v1.0`), live state on
the orphan branch `live`.
<!-- source: README.md -->

**Environment and tests.**

```bash
uv sync                    # Python 3.12, locked dependencies (baselines)
uv sync --group tsfm       # adds Chronos-2, TimesFM 2.5, TiRex (CPU)
uv sync --project legacy/moirai && uv sync --project legacy/ttm
uv run pytest -q
```

**Backtests and reports.**

```bash
VOLARENA_RAW_DIR=~/.cache/volarena/raw uv run volarena backfill --start 2020-01 --end 2026-10
uv run volarena backtest --asset BTC --horizon 1d --start 2021-01-01 --end 2025-12-31 \
    --baselines-only --out results/bt_BTC_1d.csv
bash scripts/make_results_v1.sh          # regenerates docs/results-v1.md
uv run python scripts/power_study.py     # docs/POWER.md (fixed seeds, about 9 minutes)
```

**Live analysis.** `volarena look` computes the current group-sequential decision and
refuses to conclude before day 90. `volarena analyze` covers H1–H4, TOST, Holm and the
robustness set, and `volarena risk` gives the VaR backtests and quantile calibration.
<!-- source: README.md "How conclusions are reached" -->

**Data API.** The `live` branch is served as static files under
`https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live/`: `live/scores.csv`
(with `status` and `final`), `live/ledger.jsonl`, `live/forecasts/<date>.jsonl`,
`live/tsa/<seq>.<tsa>.tsr`, `live/proofs.csv`, `live/reconcile.csv` and
`data/hourly/<ASSET>/<YYYY-MM>.csv`. For an exact snapshot, a commit SHA can replace `live`
in the URL.
<!-- source: docs/DATA_API.md -->

**Verifying the proofs.** With both branches checked out (`git worktree add state live`,
`VOLARENA_ROOT=state`):

```bash
uv run volarena verify          # hash chain, batches, schema, source, minimum lead
uv run volarena verify-timing   # append-only history over git log of branch live
uv run volarena verify-tsa      # RFC 3161 tokens (openssl), entries of the last 48 h
```

A single token can be checked without the package:

```bash
openssl ts -verify -digest <entry hash> -in <seq>.freetsa.tsr \
  -CAfile docs/tsa/freetsa-ca.pem -untrusted docs/tsa/freetsa-tsa.crt
openssl ts -reply -in <seq>.freetsa.tsr -text | grep 'Time stamp'
```

The Sigstore attestations can be checked with
`gh attestation verify <file> --repo Ahmed-Berrada/volarena`, and the daily anchors with `ots verify live/ots/<date>.txt.ots`.
<!-- source: docs/DATA_API.md "Examples"; docs/PROTOCOL.md §8 amendment A1 -->

# Acknowledgements and licences {.unnumbered}

TiRex is built with technology from NXAI (NXAI Community License). Moirai-2 weights are
CC-BY-NC-4.0 and are used in a non-commercial research benchmark. TTM r2 is Apache-2.0.
<!-- source: README.md "Models"; src/volarena/models/legacy.py -->

# References {.unnumbered}

::: {#refs}
:::

\appendix

# Appendix A: Amendment log {.unnumbered}

All amendments are dated and non-retroactive. All six were adopted on the go-live date,
2026-11-29.
<!-- source: docs/PROTOCOL.md §8; docs/PREREGISTRATION.md §8 -->

| ID | Change | Reason |
|---|---|---|
| A1 | Sigstore attestation (Rekor) of the ledger and forecast files on every publishing run; daily OpenTimestamps anchor of the ledger head. RFC 3161 tokens still decide validity | Strengthens the proof of timing; affects no forecast |
| A2 | `dvol` (Deribit DVOL, BTC and ETH) enters as a market benchmark; reported everywhere, not in the H1 family; BT/PR from Deribit history starting 2021-03-24 | Extension "model versus market" |
| A3 | A self-stopping `keeper` workflow dispatches the live job while the platform's native schedule does not fire | Operational; runs are idempotent |
| A4 | Primary family moves to 1h; group-sequential design with calibrated O'Brien–Fleming boundaries (×1.15 DM, ×1.20 equivalence); margins 0.10 then 0.05; non-binding futility; first confirmatory look 2027-02-27 | Pre-live power study: 1d cannot reach power, DM over-rejects under heavy tails, 0.05 alone is unreachable within two years |
| A5 | H2 recipe frozen: `chronos-2-ft`, LoRA, learning rate $10^{-5}$, 1,000 steps, batch 64, trained on 2020–2025; holdout 2026-01-01 to 2026-11-28 | Makes H2 testable without hyperparameter search on test data |
| A6 | Moirai-2 and TTM r2 enter as a secondary family, isolated environments, separate Holm correction | More TSFM families; the frozen primary boundaries are unchanged |

**Amendment A4, disclosure (summary).** At the date of A4, three 1h windows
had closed, and the provisional scores of the first one (17:00–18:00 UTC) had been displayed
once on the operator's terminal and on the public leaderboard. The design was derived from
backtest and post-release data only and does not use them. A4 replaces both the earlier
descriptive interim look (2027-02-14) and the fixed confirmatory date (2027-12-01).
<!-- source: docs/PREREGISTRATION.md "Amendment A4, full text"; docs/DECISIONS.md §8 -->

# Appendix B: Architecture decisions {.unnumbered}

The decision record (ADR-001 to ADR-016) is binding, and its SHA-256 is in the genesis
ledger entry. Where the implementation differs from the ADR text, the implementation is the
frozen protocol and is documented.
<!-- source: docs/DECISIONS.md §2, §7 -->

| ADR | Decision |
|---|---|
| 001 | No "first" claims; positioning relative to TS-Arena, LiveHouse-TS and Synth |
| 002 | Binance spot only; archive and API hosts; daily reconciliation; migration only by amendment |
| 003 | 5-minute subsampled hourly RV, 54-bar validity, void rule, final at close + 72 h |
| 004 | Information lag 1 h, 15-minute lead, three issuance slots, staleness skip, isolation, clock guard |
| 005 | Two RFC 3161 TSAs; validity iff a verified timestamp precedes $S$; commit dates are diagnostic |
| 006 | Orphan `live` branch; append-only and contiguity checks; genesis fingerprint |
| 007 | Single push, no rebase; Sigstore, external dispatch, health checks, OpenTimestamps |
| 008 | Benchmark chosen on BT: `log-har-s` at 1h, `log-har` at 1d/1w; lognormal correction; weekly refit grid |
| 009 | TSFM input, interpolation and quantile-to-mean rule; pinned revisions |
| 010 | One-hour block shift for 1d/1w block forecasts, part of the model specification |
| 011 | BT/PR/LV per TSFM, non-overlapping; what is exploratory |
| 012 | Hypotheses, TOST margin, pooled DM, H3 placebo, ex-ante H4, HAC floor, robustness set |
| 013 | 1d VaR translation with Kupiec and Christoffersen; quantile coverage |
| 014 | `dvol` implied-volatility benchmark |
| 015 | Code defects fixed before go-live |
| 016 | Rejected options: other venues, automatic venue switch, smearing, NaN passthrough, activity log as proof, external submissions |

: Summary of the architecture decision records.
<!-- source: docs/DECISIONS.md §2 -->
