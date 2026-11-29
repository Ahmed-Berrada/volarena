"""Power study for the confirmatory live (LV) analysis. Prints Markdown tables.

Run: ``uv run python scripts/power_study.py`` (about 9 minutes, seeds fixed). Feeds
docs/POWER.md. Set POWER_CSV_DIR=<dir> to also write the tables as CSV files there.

Data: paired QLIKE of Chronos-2 against the pre-registered benchmark (log-har-s at 1h,
log-har at 1d/1w) on PR (2025-11-01 .. 2026-11-27, 1h keeps every 7th window) and on BT
1d (2021-2025). The 1h contiguous-information factor is estimated on BT 1h baselines.

Method (see docs/POWER.md):
- Live samples are simulated by a stationary bootstrap (Politis-Romano, mean block
  T^(1/3)) of the actual paired windows, so autocorrelation and heavy tails are kept.
- A true effect theta = log(mean QLIKE_TSFM / mean QLIKE_bench) is imposed by scaling the
  TSFM losses by c = exp(theta) * mean(L_bench) / mean(L_TSFM) (population = source).
- DM: HAC (Bartlett / Newey-West, pre-registered lag rule) t statistic, HLN factor,
  Student-t(n-1). TOST: CI of the log ratio, delta method with the same HAC variance,
  equivalence if the (1 - 2 alpha) CI lies inside [-0.05, 0.05].
- All statistics at every look are computed from prefix sums, so one bootstrap path per
  replicate serves every n and every theta (theta enters analytically through c).
- Group-sequential: Lan-DeMets O'Brien-Fleming-type spending for DM, repeated confidence
  intervals (same spending, level 2 alpha) for equivalence, non-binding futility per arm.
  Boundaries are then multiplied by the smallest kappa >= 1 that keeps the simulated null
  rejection rate <= alpha on every series (heavy tails make the HAC t over-reject).
"""

from __future__ import annotations

import os
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261130
R = 2000  # bootstrap replicates per series
CHUNK = 250
MARGIN = 0.05  # pre-registered equivalence margin on the log ratio
MARGINS = (0.05, 0.10)  # 0.10 shown as an alternative only
ALPHAS = {"0.05/3": 0.05 / 3, "0.05/9": 0.05 / 9}
THETAS = np.array([0.0, -0.05, 0.05, -0.10, 0.10, -0.20, 0.20, 0.03, -0.03])
ASSETS = ("BTC", "ETH", "SOL")
TSFM = "chronos-2@1"
LIVE_START = pd.Timestamp("2026-11-29")
FUT_CP = 0.10  # futility: conditional power below this for both tests
FUT_FROM = 0.5  # futility only from this information fraction


def bench_of(h: str) -> str:
    return "log-har-s@1" if h == "1h" else "log-har@1"


def nw_rule(n):
    return np.floor(4 * (np.asarray(n, float) / 100) ** (2 / 9)).astype(int)


# --------------------------------------------------------------------------- data


def load_pair(src: str, asset: str, h: str) -> pd.DataFrame:
    df = pd.read_csv(
        ROOT / f"results/{src}/bt_{asset}_{h}.csv", usecols=["window_start", "model", "qlike"]
    )
    w = df.pivot_table(index="window_start", columns="model", values="qlike")
    w = w[[TSFM, bench_of(h)]].dropna()
    w.columns = ["T", "B"]
    return w


def series_set(src: str, h: str) -> dict[str, pd.DataFrame]:
    out = {a: load_pair(src, a, h) for a in ASSETS}
    common = out["BTC"].index.intersection(out["ETH"].index).intersection(out["SOL"].index)
    out["pooled"] = sum(out[a].loc[common] for a in ASSETS) / 3.0
    return out


def lrv(x: np.ndarray, lag: int) -> float:
    x = x - x.mean()
    n = len(x)
    v = x @ x / n
    for k in range(1, lag + 1):
        v += 2 * (1 - k / (lag + 1)) * (x[k:] @ x[:-k]) / n
    return float(v)


def info_factor_1h() -> pd.DataFrame:
    """PR-equivalent (every-7th-hour) windows carried by one live day of contiguous 1h
    windows: f = 24 * LRV_step7 / LRV_contig, on BT 1h baseline pairs vs log-har-s."""
    rows = []
    for a in ASSETS:
        df = pd.read_csv(
            ROOT / f"results/bt_{a}_1h.csv", usecols=["window_start", "model", "qlike"]
        )
        w = df.pivot_table(index="window_start", columns="model", values="qlike")
        for m in ("log-har@1", "har@1", "garch@1", "ewma@1"):
            d = (w[m] - w["log-har-s@1"]).dropna().to_numpy()
            l1 = lrv(d, 168)
            l7 = np.mean([lrv(d[o::7], 24) for o in range(7)])
            rows.append({"asset": a, "model": m, "f": 24 * l7 / l1})
    return pd.DataFrame(rows)


def describe(w: pd.DataFrame, h: str) -> dict:
    t, b = w["T"].to_numpy(), w["B"].to_numpy()
    d = t - b
    n = len(d)
    lag = max(nw_rule(n), 4 if h == "1h" else 0)
    dc = d - d.mean()
    acf = [float(dc[k:] @ dc[:-k] / (dc @ dc)) for k in (1, 2, 5)]
    g = t / t.mean() - b / b.mean()
    lv = lrv(d, int(lag))
    idx = pd.to_datetime(w.index)
    monthly = w.groupby(idx.tz_localize(None).to_period("M")).mean()
    return {
        "n": n,
        "log_ratio": np.log(t.mean() / b.mean()),
        "sd_d": d.std(),
        "kurt": stats.kurtosis(d),
        "acf1": acf[0],
        "acf2": acf[1],
        "acf5": acf[2],
        "n_eff/n": d.var() / lv,
        "sigma_lr": np.sqrt(lrv(g, int(lag))),  # SE(log ratio) = sigma_lr / sqrt(n)
        "top1%share": np.sort(np.abs(dc))[::-1][: max(1, n // 100)].sum() / np.abs(dc).sum(),
        "sd_monthly_lr": np.log(monthly["T"] / monthly["B"]).std(),
    }


def boot_ci_check(w: pd.DataFrame, rng: np.random.Generator) -> tuple[float, float, float, float]:
    """Pre-registered 90 % stationary-bootstrap percentile CI vs the delta/HAC normal CI."""
    t, b = w["T"].to_numpy(), w["B"].to_numpy()
    n = len(t)
    idx = sb_index(rng, 2000, n, n, n ** (1 / 3))
    lr = np.log(t[idx].mean(1) / b[idx].mean(1))
    lo, hi = np.percentile(lr, [5, 95])
    g = t / t.mean() - b / b.mean()
    se = np.sqrt(lrv(g, int(nw_rule(n))) / n)
    est = np.log(t.mean() / b.mean())
    z = stats.norm.ppf(0.95)
    return lo, hi, est - z * se, est + z * se


# ---------------------------------------------------------------------- bootstrap


def sb_index(rng, reps: int, n: int, T: int, b: float) -> np.ndarray:
    """Stationary-bootstrap indices (reps, n) into a series of length T, mean block b."""
    new = rng.random((reps, n)) < 1.0 / b
    new[:, 0] = True
    pos = np.where(new, np.arange(n), 0)
    np.maximum.accumulate(pos, axis=1, out=pos)
    start = np.take_along_axis(rng.integers(0, T, (reps, n)), pos, axis=1)
    return (start + np.arange(n) - pos) % T


def path_moments(X: np.ndarray, Y: np.ndarray, cps: np.ndarray, lags: np.ndarray):
    """For each path (rows) and checkpoint n (prefix length): means and the Bartlett-weighted
    long-run (co)variances A=LRV(X), B=LRV(Y), C=cross term, so that for any a, b
    LRV(aX + bY) = a^2 A + 2ab C + b^2 B."""
    r, N = X.shape
    z = np.zeros((r, 1))
    SX = np.concatenate([z, np.cumsum(X, 1)], 1)
    SY = np.concatenate([z, np.cumsum(Y, 1)], 1)
    n = cps.astype(float)
    mX, mY = SX[:, cps] / n, SY[:, cps] / n
    A = np.zeros((r, len(cps)))
    B = np.zeros_like(A)
    C = np.zeros_like(A)
    for k in range(int(lags.max()) + 1):
        w = np.where(k <= lags, 1 - k / (lags + 1), 0.0)
        if not w.any():
            continue

        def G(U, V, SU, SV, mU, mV, k=k):
            P = np.concatenate([z, np.cumsum(U[:, k:] * V[:, : N - k], 1)], 1)
            return (
                P[:, cps - k]
                - mV * (SU[:, cps] - SU[:, [k]])
                - mU * SV[:, cps - k]
                + (n - k) * mU * mV
            )

        gxx = G(X, X, SX, SX, mX, mX)
        gyy = G(Y, Y, SY, SY, mY, mY)
        gxy = G(X, Y, SX, SY, mX, mY)
        if k == 0:
            A += gxx
            B += gyy
            C += gxy
        else:
            gyx = G(Y, X, SY, SX, mY, mX)
            A += 2 * w * gxx
            B += 2 * w * gyy
            C += w * (gxy + gyx)
    return mX, mY, A / n, B / n, C / n


def simulate(w: pd.DataFrame, cps: np.ndarray, h: str, seed: int):
    """Bootstrap paths; returns per theta the DM t and the log-ratio (est, se), shape
    (n_theta, R, n_cps)."""
    t, b = w["T"].to_numpy(), w["B"].to_numpy()
    T = len(t)
    blk = T ** (1 / 3)
    lags = np.maximum(nw_rule(cps), 4 if h == "1h" else 0)
    rng = np.random.default_rng(seed)
    N = int(cps.max())
    out = []
    for _ in range(R // CHUNK):
        idx = sb_index(rng, CHUNK, N, T, blk)
        out.append(path_moments(t[idx], b[idx], cps, lags))
    mX, mY, A, B, C = (np.concatenate([o[i] for o in out]) for i in range(5))
    n = cps.astype(float)
    cs = np.exp(THETAS) * b.mean() / t.mean()
    dm = np.empty((len(THETAS),) + mX.shape)
    for i, c in enumerate(cs):
        v = c * c * A - 2 * c * C + B
        with np.errstate(invalid="ignore", divide="ignore"):
            dm[i] = (c * mX - mY) / np.sqrt(np.where(v > 0, v, np.nan) / n) * np.sqrt((n - 1) / n)
    vg = A / mX**2 + B / mY**2 - 2 * C / (mX * mY)
    se = np.sqrt(np.where(vg > 0, vg, np.nan) / n)
    lr = np.log(cs)[:, None, None] + np.log(mX / mY)[None]
    return dm, lr, np.broadcast_to(se, lr.shape)


# ------------------------------------------------------------------ sequential


def ld_obf(tfrac: np.ndarray, alpha: float, nsim: int = 1_000_000, seed: int = SEED):
    """Two-sided Lan-DeMets O'Brien-Fleming-type boundaries (|Z| >= c_k) by Monte Carlo
    of the canonical joint distribution; marginal quantile when the spend is negligible."""
    rng = np.random.default_rng(seed)
    spend = 2 - 2 * stats.norm.cdf(stats.norm.ppf(1 - alpha / 2) / np.sqrt(tfrac))
    inc = np.diff(np.concatenate([[0], spend]))
    dt = np.diff(np.concatenate([[0], tfrac]))
    Bm = np.zeros(nsim)
    alive = np.ones(nsim, bool)
    cs = []
    for k in range(len(tfrac)):
        Bm += rng.standard_normal(nsim) * np.sqrt(dt[k])
        Z = np.abs(Bm / np.sqrt(tfrac[k]))
        m = int(round(inc[k] * nsim))
        if m < 200:
            c = stats.norm.ppf(1 - inc[k] / 2) if inc[k] > 0 else np.inf
        else:
            c = np.sort(Z[alive])[::-1][m - 1]
        cs.append(c)
        alive &= c > Z
    return np.array(cs), spend


def look_days(nmax: int, first: int = 90, step: int = 30) -> list[int]:
    """Monthly looks from day `first`; the last regular look is dropped if within 15 days
    of the final analysis at day `nmax`."""
    ds = [d for d in range(first, nmax, step) if nmax - d >= 15]
    return ds + [nmax]


def sequential(dm, lr, se, days, dm_looks, cdm, eq_looks, ceq, margin, kdm=1.0, keq=1.0):
    """Apply the stopping rules on the union look grid `days` (columns of dm/lr/se).

    Two arms, each with its own information horizon. DM arm: reject when |t_k| >= kdm * c_k
    at a DM look (two-sided LD-OBF); closes for futility (non-binding) from half its
    information on when conditional power under the current trend < FUT_CP, and at N_dm.
    EQ arm: equivalence when the repeated CI est +/- keq * e_k * se lies inside the margin;
    closes for futility from half its information on when conditional power, assuming a
    true log ratio of 0 from now on (the most favourable case), < FUT_CP, and at N_eq.
    A DM rejection or an equivalence stops the study; otherwise it stops when both arms
    are closed. Codes: 0 TSFM better, 1 TSFM worse, 2 equivalence, 3 inconclusive (both
    arms closed early), 4 inconclusive at the last look. Returns codes and stop days."""
    nth, r, K = dm.shape
    cd = np.full(K, np.inf)
    ce = np.full(K, np.inf)
    pos = {d: i for i, d in enumerate(days)}
    for d, c in zip(dm_looks, cdm, strict=True):
        cd[pos[d]] = kdm * c
    for d, c in zip(eq_looks, ceq, strict=True):
        ce[pos[d]] = keq * c
    n_dm, n_eq = dm_looks[-1], eq_looks[-1]
    zK, eK = kdm * cdm[-1], keq * ceq[-1]
    outcome = np.full((nth, r), 4)
    stop = np.full((nth, r), K - 1)
    done = np.zeros((nth, r), bool)
    dm_open = np.ones((nth, r), bool)
    eq_open = np.ones((nth, r), bool)
    for k, day in enumerate(days):
        z = np.nan_to_num(dm[:, :, k])
        est = lr[:, :, k]
        s = np.nan_to_num(se[:, :, k], nan=np.inf)
        better = dm_open & (z <= -cd[k])
        worse = dm_open & (z >= cd[k])
        eq = eq_open & (np.abs(est) + ce[k] * s <= margin)
        for code, hit in ((0, better), (1, worse), (2, eq)):
            new = hit & ~done
            outcome[new] = code
            stop[new] = k
            done |= new
        t_dm, t_eq = day / n_dm, day / n_eq
        if t_dm >= 1:
            dm_open[:] = False
        elif t_dm >= FUT_FROM:
            bt = z * np.sqrt(t_dm)
            mu, sd = bt / t_dm, np.sqrt(1 - t_dm)
            cp = stats.norm.sf((zK - mu) / sd) + stats.norm.cdf((-zK - mu) / sd)
            dm_open &= cp >= FUT_CP
        if t_eq >= 1:
            eq_open[:] = False
        elif t_eq >= FUT_FROM:
            a = margin - eK * s * np.sqrt(t_eq)
            sv = s * np.sqrt(t_eq * (1 - t_eq))
            m0 = t_eq * est
            with np.errstate(invalid="ignore", divide="ignore"):
                cp = np.where(
                    a > 0, stats.norm.cdf((a - m0) / sv) - stats.norm.cdf((-a - m0) / sv), 0
                )
            eq_open &= np.nan_to_num(cp) >= FUT_CP
        closed = ~done & ~dm_open & ~eq_open
        outcome[closed] = np.where(k < K - 1, 3, 4)
        stop[closed] = k
        done |= closed
    return outcome, np.asarray(days)[stop]


def calibrate(fn, alpha: float) -> float:
    """Smallest boundary multiplier kappa >= 1 such that every null rejection rate
    returned by fn(kappa) (one per bootstrap population) is <= alpha."""
    if max(fn(1.0)) <= alpha:
        return 1.0
    lo, hi = 1.0, 3.0
    for _ in range(14):
        mid = (lo + hi) / 2
        if max(fn(mid)) <= alpha:
            hi = mid
        else:
            lo = mid
    return hi


def _run(sims, ix, gdays, bounds, margin, a, kd=1.0, ke=1.0):
    dm, lr, se = sims[a]
    dl, cdm, el, ceq = bounds
    return sequential(
        dm[:, :, ix], lr[:, :, ix], se[:, :, ix], gdays, dl, cdm, el, ceq, margin, kd, ke
    )


def _null_dm(run, keys, th0, k):
    """DM rejection rate (either direction) at theta = 0, per population."""
    return [np.isin(run(a, k)[0][th0], (0, 1)).mean() for a in keys]


def _null_eq(run, keys, kd, thm, k):
    """Equivalence-declaration rate at theta = +/- margin, per population."""
    return [(run(a, kd, k)[0][i] == 2).mean() for a in keys for i in thm]


# ------------------------------------------------------------------- reporting


def md(df: pd.DataFrame, floatfmt: str = "{:.2f}") -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, row in df.iterrows():
        cells = [floatfmt.format(v) if isinstance(v, (float, np.floating)) else str(v) for v in row]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def analytic_n(w, h, theta, alpha, test, margin=MARGIN, power=0.8):
    """Normal-approximation windows for `power` (HAC variance from the source sample)."""
    t, b = w["T"].to_numpy(), w["B"].to_numpy()
    lag = int(max(nw_rule(len(t)), 4 if h == "1h" else 0))
    if test == "dm":
        c = np.exp(theta) * b.mean() / t.mean()
        d = c * t - b
        sd = np.sqrt(lrv(d, lag))
        return ((stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(power)) * sd / d.mean()) ** 2
    sg = np.sqrt(lrv(t / t.mean() - b / b.mean(), lag))
    za = stats.norm.ppf(1 - alpha)
    for n in np.unique(np.round(np.logspace(1, 7, 4000))):
        s = sg / np.sqrt(n)
        p = (
            stats.norm.cdf((margin - theta) / s - za)
            + stats.norm.cdf((margin + theta) / s - za)
            - 1
        )
        if p >= power:
            return n
    return np.inf


def dump(df: pd.DataFrame, name: str) -> None:
    out = os.environ.get("POWER_CSV_DIR")
    if out:
        df.to_csv(Path(out) / f"{name}.csv", index=False)


def main() -> None:
    rng = np.random.default_rng(SEED)

    fac = info_factor_1h()
    f_main, f_lo = float(fac["f"].median()), float(fac["f"].min())
    print("## 1h information factor (PR-equivalent windows per live day)\n")
    print(md(fac.pivot(index="model", columns="asset", values="f").reset_index()))
    print(f"\nmedian f = {f_main:.1f}, min f = {f_lo:.1f} (floor 24/7 = 3.4)\n")

    sources = {
        ("1h", "PR"): series_set("pr", "1h"),
        ("1d", "PR"): series_set("pr", "1d"),
        ("1d", "BT"): series_set("bt_tsfm", "1d"),
        ("1w", "PR"): series_set("pr", "1w"),
    }
    per_day = {"1h": f_main, "1d": 1.0, "1w": 1 / 7}

    # 1. descriptive ---------------------------------------------------------------
    rows = [
        {"h": h, "src": s, "series": a, **describe(w, h)}
        for (h, s), ss in sources.items()
        for a, w in ss.items()
    ]
    desc = pd.DataFrame(rows)
    dump(desc, "describe")
    print("## Loss differential d = QLIKE(chronos-2) - QLIKE(bench)\n")
    print(md(desc, "{:.3f}"))
    print("\nSE(log ratio) at n windows = sigma_lr / sqrt(n).\n")

    rr = []
    for (h, s), ss in sources.items():
        for a, w in ss.items():
            lo, hi, dlo, dhi = boot_ci_check(w, rng)
            rr.append(
                {
                    "h": h,
                    "src": s,
                    "series": a,
                    "boot_lo": lo,
                    "boot_hi": hi,
                    "delta_lo": dlo,
                    "delta_hi": dhi,
                }
            )
    print("## Pre-registered bootstrap vs delta/HAC 90 % CI of the log ratio\n")
    print(md(pd.DataFrame(rr), "{:.3f}"))

    # 2. analytic sample sizes -----------------------------------------------------
    rows = []
    for (h, s), ss in sources.items():
        for a, w in ss.items():
            row = {"h": h, "src": s, "series": a}
            for an, al in ALPHAS.items():
                for th in (0.10, 0.20):
                    row[f"DM |{th}| {an}"] = analytic_n(w, h, th, al, "dm") / per_day[h]
                for m in MARGINS:
                    row[f"EQ m={m} {an}"] = analytic_n(w, h, 0.0, al, "tost", m) / per_day[h]
            rows.append(row)
    an_df = pd.DataFrame(rows)
    dump(an_df, "analytic_days")
    print("\n## Analytic live days for 80 % power (DM: |theta|; EQ: theta = 0)\n")
    print(md(an_df, "{:.0f}"))

    # 3. boundaries ----------------------------------------------------------------
    designs = {  # name: (horizon, N_dm days, N_eq days)
        "1h-A": ("1h", 365, 365),
        "1h-B": ("1h", 365, 730),
        "1h-C": ("1h", 365, 1095),
        "1d-A": ("1d", 365, 365),
    }
    bnd, brows = {}, []
    for name, (_h, ndm, neq) in designs.items():
        for an, al in ALPHAS.items():
            dl, el = np.array(look_days(ndm)), np.array(look_days(neq))
            cdm, sp = ld_obf(dl / ndm, al)
            ceq, sp_eq = ld_obf(el / neq, 2 * al)
            bnd[(name, an)] = (dl, cdm, el, ceq)
            if name in ("1h-A", "1h-B"):
                for d, c, s_ in zip(dl, cdm, sp, strict=True):
                    brows.append(
                        {
                            "design": name,
                            "alpha": an,
                            "test": "DM",
                            "day": d,
                            "date": (LIVE_START + pd.Timedelta(days=int(d))).date(),
                            "cum_alpha": s_,
                            "bound": c,
                        }
                    )
                if name == "1h-B":
                    for d, c, s_ in zip(el, ceq, sp_eq, strict=True):
                        brows.append(
                            {
                                "design": name,
                                "alpha": an,
                                "test": "EQ-RCI",
                                "day": d,
                                "date": (LIVE_START + pd.Timedelta(days=int(d))).date(),
                                "cum_alpha": s_,
                                "bound": c,
                            }
                        )
    bdf = pd.DataFrame(brows)
    dump(bdf, "boundaries")
    print("\n## Lan-DeMets OBF-type boundaries (|z|; RCI z multiplier)\n")
    print(md(bdf, "{:.4g}"))

    # 4. simulation ----------------------------------------------------------------
    grids = {
        "1h": [7, 14, 30, 60, 90, 120, 180, 270, 365, 545, 730, 1095],
        "1d": [30, 60, 90, 180, 365, 545, 730, 1095, 1825],
        "1w": [91, 182, 365, 730, 1095],
    }
    fixed_rows, seq_rows, cal_rows = [], [], []
    seed = SEED
    for (h, s), ss in sources.items():
        fs = {"main": f_main, "low": f_lo} if h == "1h" else {"main": per_day[h]}
        hd = [n for n, v in designs.items() if v[0] == h and (s == "PR" or h == "1d")]
        for fname, pdy in fs.items():
            days = sorted(
                set(grids[h]).union(
                    *[look_days(designs[n][1]) + look_days(designs[n][2]) for n in hd]
                )
            )
            days = np.array(days)
            cps = np.maximum(np.round(days * pdy).astype(int), 5)
            sims = {}
            for a, w in ss.items():
                seed += 1
                sims[a] = simulate(w, cps, h, seed)
            # fixed n
            for a, (dm, lr, se) in sims.items():
                for an, al in ALPHAS.items():
                    crit = stats.t.ppf(1 - al / 2, cps - 1)
                    rej = np.nan_to_num(np.abs(dm)) >= crit
                    sfin = np.nan_to_num(se, nan=np.inf)
                    for j, d in enumerate(days):
                        if d not in grids[h]:
                            continue
                        row = {
                            "h": h,
                            "src": s,
                            "f": fname,
                            "series": a,
                            "alpha": an,
                            "days": int(d),
                            "n": int(cps[j]),
                        }
                        for i, th in enumerate(THETAS):
                            row[f"DM {th:+.2f}"] = rej[i, :, j].mean()
                        for m in MARGINS:
                            eq = np.abs(lr[:, :, j]) + stats.norm.ppf(1 - al) * sfin[:, :, j] <= m
                            for th in (0.0, 0.03, m):
                                i = int(np.argmin(np.abs(THETAS - th)))
                                row[f"EQ{m} {th:+.2f}"] = eq[i].mean()
                        fixed_rows.append(row)
            # sequential
            for name in hd if fname == "main" else [n for n in hd if n == "1h-A"]:
                for an, al in ALPHAS.items():
                    dl, cdm, el, ceq = bnd[(name, an)]
                    ix = np.searchsorted(days, np.union1d(dl, el))
                    gdays = days[ix]
                    for m in MARGINS:
                        th0 = int(np.argmin(np.abs(THETAS)))
                        thm = [int(np.argmin(np.abs(THETAS - x))) for x in (-m, m)]

                        run = partial(_run, sims, ix, gdays, (dl, cdm, el, ceq), m)
                        base = {a: run(a) for a in sims}
                        kd = calibrate(partial(_null_dm, run, list(sims), th0), al)
                        ke = calibrate(partial(_null_eq, run, list(sims), kd, thm), al)
                        cal_rows.append(
                            {
                                "design": name,
                                "src": s,
                                "f": fname,
                                "alpha": an,
                                "margin": m,
                                "kappa_dm": kd,
                                "kappa_eq": ke,
                            }
                        )
                        for a in sims:
                            for lab, (oc, sd) in (
                                ("nominal", base[a]),
                                ("calibrated", run(a, kd, ke)),
                            ):
                                for i, th in enumerate(THETAS):
                                    o, dd = oc[i], sd[i]
                                    seq_rows.append(
                                        {
                                            "design": name,
                                            "src": s,
                                            "f": fname,
                                            "series": a,
                                            "alpha": an,
                                            "margin": m,
                                            "bounds": lab,
                                            "theta": th,
                                            "P(better)": (o == 0).mean(),
                                            "P(worse)": (o == 1).mean(),
                                            "P(EQ)": (o == 2).mean(),
                                            "P(futile)": (o == 3).mean(),
                                            "P(end)": (o == 4).mean(),
                                            "E[days]": dd.mean(),
                                            "q25 days": np.percentile(dd, 25),
                                            "med days": np.median(dd),
                                        }
                                    )
    fixed, seqd, cal = pd.DataFrame(fixed_rows), pd.DataFrame(seq_rows), pd.DataFrame(cal_rows)
    for df, nm in ((fixed, "fixed"), (seqd, "sequential"), (cal, "calibration")):
        dump(df, nm)
    print("\n## Fixed-n simulated rejection rate (DM two-sided) and P(TOST equivalence)\n")
    print(md(fixed, "{:.3f}"))
    print("\n## Boundary calibration multipliers (null rejection <= alpha on every series)\n")
    print(md(cal, "{:.3f}"))
    print("\n## Group-sequential operating characteristics\n")
    print(md(seqd, "{:.3f}"))


if __name__ == "__main__":
    main()
