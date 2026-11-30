# VolArena decision record

2026-11-29. Binding for the live start; it overrides PROTOCOL.md and PREREGISTRATION.md
until they are updated (backlog item 9). After the first live forecast, P0 decisions change
only by dated, non-retroactive amendment.

## 1. Pitch

**Tagline.** Volatility forecasts, committed before the market moves.

**Positioning.** Live, pre-registered forecasting benchmarks already exist: TS-Arena
(energy and general series), LiveHouse-TS (future-only evaluation rule) and Bittensor's
Synth subnet (live crypto price distributions). VolArena is narrower: it targets *realized
volatility* of crypto assets at 1h, 1d and 1w, scores with QLIKE against properly
specified econometric benchmarks (seasonal HAR), and timestamps every forecast with
third-party proofs. It is a methodological audit of how time-series foundation models
(TSFMs) are evaluated in finance, not a trading product.

**Headline thesis (B).** Two common shortcuts manufacture a TSFM win in volatility
forecasting: a non-seasonal HAR benchmark at 1h, and backtest periods that overlap
pretraining. On clean data, TSFMs match but do not beat a properly specified HAR.
**Extension (C).** Model versus market: the same forecasts are compared with Deribit
implied volatility. The live ledger is the credibility argument, not the thesis.

Disclosed limits: one venue (Binance spot), three highly correlated assets.

## 2. Architecture decisions

**ADR-001 Positioning.** P0, accepted.
Decision: remove every "first" claim (false) from README.md and docs; use section 1.
Consequences: novelty rests on financial RV, QLIKE, seasonal benchmarks and the measured gap.

**ADR-002 Venue and data source.** P0, accepted.
Context: api.binance.com returns 451 on runners; the two binance.vision hosts return 200.
Decision: Binance spot USDT only. Live bars from `data-api.binance.vision`, history from
`data.binance.vision`. New constant `SOURCE = "binance-spot"` in config.py; every hourly
row and every forecast record carries `source` and `symbol`; `verify` fails on mixing. A
daily reconciliation (`volarena reconcile`, run by the first job after 02:00 UTC) downloads
the D−1 daily archive, recomputes those hours, overwrites live-computed rows, and logs
ΔRV per hour to `live/reconcile.csv`. The venue never switches inside a run. Fallback if
Binance becomes unreachable: full migration to Coinbase Exchange by dated amendment.
Consequences: targets are archive-grade; a Source abstraction is deferred (P2).

**ADR-003 Target.** P0, accepted. Never changes after live.
Decision: keep the 5-minute subsampled hourly RV of PROTOCOL § 2 and `MIN_BARS_PER_HOUR = 54`.
A window is void if any hour is invalid or if window RV < `RV_FLOOR = 1e-12`. A window is
scored **final** at close + 72 h (after reconciliation); earlier scores are shown as
provisional and never enter tests. A 1-minute RV column `rv1` is added as a robustness
target (P1, computable retroactively from the archive).

**ADR-004 Information rule and issuance.** P0, accepted.
Decision: `INFO_LAG_HOURS = 1` unchanged. `MIN_LEAD_MINUTES = 15`. Cron `8,23,38 * * * *`
(three chances per 1h window). `issue()` reindexes history to the full hourly grid up to
S − 2 h, missing rows marked invalid; `stale_hours` = trailing invalid hours. If
`stale_hours > 3` the window is skipped for every model (paired, so no model gains). Each
asset and each model runs inside its own try/except; one failure never blocks the others.
A clock guard drops any record with `now ≥ S − 2 min` immediately before the ledger append.

**ADR-005 Validity and proof of timing.** P0, accepted.
Context: commit dates are forgeable; the activity API keeps 90 days.
Decision: after each ledger append, request RFC 3161 tokens for the entry `hash` from two
TSAs (`freetsa.org`, `timestamp.digicert.com`) with `openssl ts -query -digest <hash> -sha256 -cert`;
store `live/tsa/<seq>.<tsa>.tsr`, CA certs in `docs/tsa/`. **Validity rule:** a forecast
is valid iff its entry is in the append-only chain on branch `live` and at least one
accepted timestamp (TSA genTime, or Rekor integratedTime once ADR-007b is live) is earlier
than S. Otherwise it is `unproven`: scored, published, excluded from all tests. Commit
dates and the activity API become diagnostics only.

**ADR-006 Ledger storage and integrity.** P0, accepted.
Decision: live state lives on an orphan branch `live` (`data/`, `live/`); code stays on
`main`. The workflow checks out `main` into `code/` and `live` into `state/` with
`VOLARENA_ROOT=state`. `site/` is never committed. `verify` adds: append-only check over
`git log --topo-order` of `live` (each commit's ledger and forecast files are a prefix of
the next), line contiguity between forecasts and ledger, a record schema check, and
`window_start > issued_at + MIN_LEAD`. The genesis entry carries
`protocol_sha256` of PROTOCOL.md, PREREGISTRATION.md and DECISIONS.md and the code commit;
`main` is tagged `protocol-v1.0` at that commit.

**ADR-007 Workflow hardening.** P0 (a), P1 (b–d), accepted.
(a) Single `git push`; on rejection, fail without rebasing (runs are idempotent and
`concurrency` serialises them). `deploy` runs only if `run` succeeded. `verify` runs in the
live job before push; ci.yml's daily integrity job checks out `live`.
(b) `actions/attest-build-provenance` on `live/ledger.jsonl` and the day's forecast file.
(c) cron-job.org calls `workflow_dispatch` at :13 and :33 (fine-grained PAT, actions:write,
this repo only); healthchecks.io ping at the end of each good run (period 30 min, grace 40);
a monthly `gh api -X PUT repos/Ahmed-Berrada/volarena/actions/workflows/live.yml/enable`.
(d) OpenTimestamps on the ledger head once a day.

**ADR-008 Benchmarks and econometric specs.** P0, accepted.
Decision: benchmark = econometric model with the lowest mean QLIKE ratio pooled across
assets on BT only. This gives `log-har` at 1d and 1w and `log-har-s` at 1h (BT tables,
2021–2025). Log-HAR keeps the exp(σ²/2) correction (Duan smearing rejected: changing the
benchmark after seeing results is worse than a textbook correction). Refits use one grid
anchored at `REFIT_ANCHOR = 2021-01-01T00:00Z`, every 168 h, in backtest and live: live
fits on the information set of the latest grid origin ≤ S, then predicts on the current
one. GARCH uses only returns of valid hours (invalid hours are dropped, not zero-filled).

**ADR-009 TSFM specification.** P0, accepted. Never changes after live.
- Models: `chronos-2` (`amazon/chronos-2` rev `29ec3766`, release 2025-10-30),
  `timesfm-2.5` (`google/timesfm-2.5-200m-pytorch` rev `1d952420fba87f3c6dee4f240de0f1a0fbc790e3`,
  `timesfm[torch]==3.0.2`, release 2025-10-01), `tirex` (`NX-AI/TiRex` rev
  `43ebaaff068c1390785c387b3e5178df3f4c92ca`, `tirex-ts==1.4.2`, release 2025-05-26, only if
  its licence permits publishing forecasts). Release = date of the pinned weights commit.
  A model whose adapter is not green today enters later by amendment under this same spec.
- 1h: log hourly RV, last 2048 h, 2 steps, step 2 used. 1d: log of 24 h sums ending at
  S − 1 h, last 1024 blocks, 1 step. 1w: **direct**, log of 168 h sums ending at S − 1 h,
  last ≤ 256 blocks (minimum 52), 1 step.
- Invalid hours: linear interpolation in log space for every model (NaN passthrough
  rejected: one rule for all models).
- Mean: on the grid uᵢ = (i − 0.5)/1000, Q(u) interpolates the model's native log-quantiles
  linearly in z = Φ⁻¹(u) (exact for a normal log-RV; linear-in-u was biased +1.1 % at σ = 0.8,
  found in implementation on 2026-11-29 before go-live); outside the outermost native levels (u_lo, u_hi) it uses a normal tail with
  s = (Q(u_hi) − Q(u_lo)) / (Φ⁻¹(u_hi) − Φ⁻¹(u_lo)). Forecast = mean of exp(Q(uᵢ)).
- Each TSFM record stores its native log-quantiles at 0.1…0.9 in field `q`.
- CPU, `torch.set_num_threads(4)`, `HF_HUB_OFFLINE=1` after `snapshot_download`, one `tsfm`
  dependency group installed in live; a missing group fails the run.

**ADR-010 Gap alignment.** P0, accepted.
Decision: 1d/1w TSFM and GARCH block forecasts cover [S − 1 h, S + H − 1 h). The shift is
one hour and seasonally neutral (same hour-of-day set). It is part of the model spec; the
scored target stays [S, S + H). Documented in PREREGISTRATION § 3.

**ADR-011 Samples and what is exploratory.** P0, accepted.
Decision: per TSFM m, BT_m = [2021-01-01, release_m), PR_m = [release_m, live start),
LV from its first live forecast; non-overlapping by construction. Everything computed
before `protocol-v1.0`, including Chronos-2 on PR, is exploratory. TimesFM 2.5 and TiRex
PR runs made with frozen code after the tag are **confirmatory-secondary**.

**ADR-012 Hypotheses and tests.** P0, accepted.
- Primary family (LV, 1d): H1 superiority (two-sided DM) and H1e equivalence (TOST, margin
  |log QLIKE ratio| ≤ 0.05, i.e. 90 % stationary-bootstrap CI inside the margin), each
  Holm-corrected over TSFMs × 3 assets. Secondary: PR (ADR-011) and pooled across assets
  (average the loss differential per window, then DM; bootstrap with common time blocks).
- H2 unchanged. H3: DiD on log QLIKE ratios, plus a placebo DiD inside BT (2021–2023 versus
  2024 → release_m); MDE reported; block unit = observations. H4: stress is **ex ante**
  (benchmark forecast > p90 of same-horizon realized RV over the preceding 365 days); ex
  post is descriptive.
- HAC: Newey–West lag max(rule, 24 observations) at contiguous 1h, ⌈24/step⌉ when
  subsampled; block-bootstrap p as robustness.
- Robustness set: winsorized 1/99 DM, Patton family b ∈ {−2 (QLIKE), −1, 0 (MSE)} (the
  report's b-values were mislabelled), Wilcoxon signed-rank, log-RV MSE descriptive. Level
  MSE is demoted to robustness.
- Interim look 2027-02-14, descriptive only. Confirmatory LV analysis 2027-12-01 (≈ 365
  days). Power is stated: at n = 77 the 1d MDE is ≈ 0.37σ and power for the observed
  ≈ 0.07σ effect is ≈ 10 %.

**ADR-013 Risk translation.** Spec P0, implementation P1, accepted.
Decision: 1d 99 % VaR = q·√F with q from the normal and the standardized t₅; returns =
sum of hourly `ret` over the window; Kupiec POF and Christoffersen independence. TSFM
log-RV quantile coverage at 0.1/0.5/0.9 and pinball loss. All secondary.

**ADR-014 Implied-volatility benchmark (C).** P1, accepted.
Decision: model `dvol` for BTC and ETH: F = (DVOL/100)² · H/8760, last DVOL print at or
before S − 1 h, from Deribit's public API. Enters by amendment; LV from entry; BT/PR from
Deribit history. VRP-sign hit rate reported. Nearest-expiry ATM IV: P2.

**ADR-015 Code defects.** P0 except where noted, accepted.
All HIGH and MEDIUM findings are fixed before live (see ADR-004/006/007/008). Additionally:
`update()` refetches every invalid hour of the last 72 h; `upsert` replaces a row when
n_bars ≥ old; `score` updates `seen` inside the loop; `_get` does not sleep after the last
attempt. F9 (backtest fit failure → NaN) and F13 (backfill tail): P1, then a BT rerun.

**ADR-016 Rejected.** "First live" claims (false). Binance.US, OKX, Bybit, Kraken (illiquid,
ToS, blocked, 720 bars). Automatic venue switch (breaks comparability). Duan smearing
(ADR-008). NaN passthrough (ADR-009). Activity API as proof (90 days, not probative).
Toto, Sundial. External commit–reveal submissions: no demand, deferred indefinitely.

## 3. P0 build backlog (in order)

1. [ ] **Config constants** (ADR-002/003/004/008): `SOURCE`, `RV_FLOOR`, `MIN_LEAD_MINUTES=15`,
   `REFIT_ANCHOR`, `STALE_MAX_HOURS=3` in `config.py`. Test: `pytest -k config` asserts values.
2. [ ] **Issuance and data fixes** (ADR-004, 015): `live.py` (`issue`, `update`, `score`,
   `cmd_run`), `data/store.py`, `data/binance.py`. Test: stale fixture skips at 4 h and
   issues at 3 h; one asset raising still yields forecasts for the others; a NaN row with 60
   bars is replaced; duplicate scores counted once; a run at S − 1 min appends nothing.
3. [ ] **Econometric alignment** (ADR-008): `backtest.py`, `live.py`, `models/classic.py`.
   Test: live and backtest produce identical forecasts for the same S; GARCH ignores
   invalid-hour returns.
4. [ ] **TSFM spec** (ADR-009/010): `models/tsfm.py`, `models/__init__.py`, `pyproject.toml`,
   `uv.lock`. Test: quantile integration equals the analytic lognormal mean within 0.5 % for
   normal log-quantiles; 1w uses one 168 h step; records contain `q`; missing group raises;
   TimesFM input unchanged after the call; TiRex licence checked and recorded.
5. [ ] **Reconciliation** (ADR-002/003): `volarena reconcile` in `cli.py`, `live.py`. Test:
   archive day overwrites live rows; ΔRV logged; provisional/final flag set at close + 72 h.
6. [ ] **Ledger integrity** (ADR-006): `ledger.py`, `cli.py`. Test: rewriting entry 3 and
   re-chaining fails `verify`; orphan forecast lines fail; mixed `source` fails; genesis
   entry has `protocol_sha256`.
7. [ ] **Timestamps** (ADR-005): `ledger.py` (`timestamp`, `verify-tsa`), `docs/tsa/`.
   Test: probe both TSAs from a runner; a token for a known hash verifies with
   `openssl ts -verify`; a fabricated genTime ≥ S marks the forecast `unproven`.
8. [ ] **Branch and workflow** (ADR-006/007a): create orphan `live` with `data/` and `live/`;
   rewrite `.github/workflows/live.yml` and `ci.yml`; remove `site/` and `live/` from main.
   Test: a `workflow_dispatch` run commits only to `live`, tokens present, Pages deploys from
   the artifact, `main` unchanged.
9. [ ] **Docs freeze** (ADR-001, 003–013): README.md, PROTOCOL.md v1.0, PREREGISTRATION.md
   rewritten to match. Test: no "first" claim (`grep -ri first`); every ADR P0 constant
   appears in the docs.
10. [ ] **Go live**: tag `protocol-v1.0`, run once by hand, enable the schedule. Test: genesis
    entry valid, `verify` and `verify-tsa` green, next two scheduled runs issue on time.

## 4. P1 (first week, by dated amendment)

- Sigstore attestations, cron-job.org dispatch, healthchecks.io, monthly enable, daily
  OpenTimestamps (ADR-007b–d).
- TimesFM 2.5 and TiRex confirmatory-secondary PR runs and report (ADR-011).
- `dvol` benchmark and VRP score (ADR-014); probe Deribit from a runner first.
- VaR and quantile-calibration report (ADR-013).
- `rv1` robustness column (ADR-003); F9, F13 and a BT rerun on the refit grid.
- Per-call source logging; alert after two consecutive runs with HTTP 451 or no bars.
- Schema doc for `live/*.jsonl` and `scores.csv` as a static API with raw URLs.

## 5. P2 (later, maybe)

Moirai-2 and TTM (legacy job); fine-tuned TSFMs (H2); staggered event study; ATM IV;
realized kernel; vol-targeting value; auto-evaluation of new TSFMs at release; Source
abstraction; contributing the stream to TS-Arena or LiveHouse-TS.

## 6. Open questions for the owner

1. Do you accept a public confirmatory date of 2027-12-01, with only a descriptive interim
   on 2027-02-14?
2. If TiRex's licence restricts publishing forecasts, drop it or ask NX-AI for permission?
3. Deribit terms: publish derived DVOL forecasts only (default), or also the DVOL series?

## 7. Implementation notes (2026-11-29, before go-live)

Where the implementation differs from the ADR text above, **the implementation is the
frozen protocol**. PROTOCOL.md and PREREGISTRATION.md describe the implementation.

| ADR | As implemented | Why |
|---|---|---|
| 002 | Each forecast record carries `source` and `symbol`. `verify` requires both fields and rejects any source other than `SOURCE`. Hourly CSV rows do not carry a source: every series lives on one single-venue branch | A per-row source column on 60k rows per asset is redundant |
| 002 | `reconcile` runs in every scheduled run of the 02 UTC hour and covers the last 3 complete days | It is idempotent, and three passes survive a missed run |
| 006 | The genesis field is `protocol`: the version plus one SHA-256 per document. The code commit is carried by each record (`code`) | Same guarantee |
| 006 | The append-only history check lives in `verify-timing`, in the daily CI job with full history. `verify`, run before every push, checks chain, batches, contiguity, schema, duplicates, source and the minimum lead (`window_start − issued_at ≥ MIN_LEAD_MINUTES`) | The live job checks out with depth 1 |
| 007 | `verify-tsa` in daily CI checks entries from the last 48 h | A single old TSA outage must not keep CI red forever. `unproven` status handles validity per record |
| 009 | No `HF_HUB_OFFLINE`: weights are pinned by revision and cached by `actions/cache`. Python packages are pinned by `uv.lock` | Equivalent pinning, fewer moving parts |
| 009 | Q(u) is interpolated linearly in Φ⁻¹(u) | See ADR-009 |
| 012 | The analysis code for TOST, Holm, the pooled DM, placebo, ex-ante H4, the robustness set and the 24-lag HAC floor is P1. It must exist before the interim look on 2027-02-14. The DiD (`report.gap_did`) is on log QLIKE ratios and refuses overlapping samples | None of it affects what is recorded live |
| 015 | `upsert` replaces a stored hour only if the new row has strictly more bars or turns an invalid hour valid. `force=True` for reconciliation | Equal-bar refetches carry no new information |
| 008 | The leaderboard's DM column uses the pre-registered benchmark: `log-har-s` at 1h, `log-har` otherwise | — |

## 8. Owner decisions (2026-11-29)

1. Analysis as early as the data allow, no fixed calendar date and no separate interim:
   replaced by the group-sequential plan of [POWER.md](POWER.md) (amendment A4). The
   2027-02-14 and 2027-12-01 dates above are superseded.
2. Swarm defaults accepted: publish only derived DVOL forecasts. The documentation agent's
   choices stand: TOST bootstrap 2,000 replications, placebo split 2024-01-01, MDE scaling.
3. The project iterates towards a product. There is no end date.

## 9. Status (2026-11-30)

| Item | Status |
|---|---|
| P0 backlog (items 1–10) | Done. Live since 2026-11-29 16:26 UTC |
| Sigstore attestations, OpenTimestamps, monthly re-enable | Done (A1). The keeper replaces cron-job.org (A3, A7) |
| healthchecks.io dead-man switch | Code done. Needs the owner's `HEALTHCHECK_URL` secret |
| TimesFM 2.5 / TiRex confirmatory-secondary PR runs | Done: [results-v1.md](results-v1.md) |
| dvol market benchmark | Live (A2). Backtests 2021–2026 and the model-vs-market regressions are in results-v1 |
| VaR and calibration (ADR-013) | Done: `volarena risk`. Quantile calibration needs live records (`q`) |
| Analysis code (TOST, Holm, pooled DM, placebo, H4, robustness) | Done: `volarena analyze`. The sequential look is `volarena look` (A4) |
| Static data API docs | Done: [DATA_API.md](DATA_API.md) |
| Moirai-2, TTM (legacy envs) | Live as the secondary family (A6). TTM PR is exploratory (A8) |
| Fine-tuned TSFM (H2) | Recipe frozen (A5), Kaggle script ready. Needs one GPU run by the owner |
| Operations report, pin check | Done: `volarena live-report`, `volarena check-pins` |
| Paper | Draft in [paper/](paper/), with a published HTML version |
| Not done (P2) | Realized kernel and 1-min RV robustness target, staggered event study, ATM IV, vol-targeting value, contribution to TS-Arena or LiveHouse-TS, external submissions |
