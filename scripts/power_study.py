"""Power study for the confirmatory live (LV) analysis. Writes nothing; prints Markdown.

Run: ``uv run python scripts/power_study.py``. Feeds docs/POWER.md.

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
  intervals (same spending, level 2 alpha) for equivalence, non-binding futility.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261130
R = 2000  # bootstrap replicates per series
CHUNK = 250
MARGIN = 0.05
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
    monthly = w.groupby(idx.to_period("M")).mean()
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
    return dm, lr, se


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


def sequential(dm, lr, se, nk, tfrac, cdm, ceq):
    """Apply stopping rules at looks (columns). Returns outcome codes and stop look index.
    0 superior/inferior (DM), 1 equivalence, 2 futility, 3 inconclusive at max."""
    nth, r, K = dm.shape
    outcome = np.full((nth, r), 3)
    stop = np.full((nth, r), K - 1)
    done = np.zeros((nth, r), bool)
    zK = cdm[-1]
    for k in range(K):
        z = np.nan_to_num(dm[:, :, k])
        est, s = lr[:, :, k], se[:, :, k]
        s = np.nan_to_num(s, nan=np.inf)
        eff = np.abs(z) >= cdm[k]
        eq = np.abs(est) + ceq[k] * s <= MARGIN
        fut = np.zeros_like(eff)
        t = tfrac[k]
        if FUT_FROM <= t < 1:
            Bt = z * np.sqrt(t)
            mu = Bt + (Bt / t) * (1 - t)
            sd = np.sqrt(1 - t)
            cp_dm = stats.norm.sf((zK - mu) / sd) + stats.norm.cdf((-zK - mu) / sd)
            a = MARGIN - ceq[-1] * s * np.sqrt(t)
            sv = s * np.sqrt(t * (1 - t))
            with np.errstate(invalid="ignore", divide="ignore"):
                cp_eq = np.where(
                    a > 0, stats.norm.cdf((a - est) / sv) - stats.norm.cdf((-a - est) / sv), 0
                )
            fut = (cp_dm < FUT_CP) & (np.nan_to_num(cp_eq) < FUT_CP)
        for code, hit in ((0, eff), (1, eq & ~eff), (2, fut & ~eff & ~eq)):
            new = hit & ~done
            outcome[new] = code
            stop[new] = k
            done |= new
    return outcome, stop


# ------------------------------------------------------------------- reporting


def md(df: pd.DataFrame, floatfmt: str = "{:.2f}") -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, row in df.iterrows():
        cells = [floatfmt.format(v) if isinstance(v, (float, np.floating)) else str(v) for v in row]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def analytic_n(w: pd.DataFrame, h: str, theta: float, alpha: float, test: str, power=0.8):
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
            stats.norm.cdf((MARGIN - theta) / s - za)
            + stats.norm.cdf((MARGIN + theta) / s - za)
            - 1
        )
        if p >= power:
            return n
    return np.inf


def main() -> None:
    pd.set_option("display.width", 200)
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

    # 1. descriptive
    rows = []
    for (h, src), ss in sources.items():
        for a, w in ss.items():
            rows.append({"h": h, "src": src, "series": a, **describe(w, h)})
    desc = pd.DataFrame(rows)
    print("## Loss differential d = QLIKE(chronos-2) - QLIKE(bench)\n")
    print(md(desc, "{:.3f}"))
    print("\nSE(log ratio) at n windows = sigma_lr / sqrt(n).\n")

    print("## Bootstrap (pre-registered) vs delta/HAC 90 % CI of the log ratio\n")
    rr = []
    for (h, src), ss in sources.items():
        for a, w in ss.items():
            lo, hi, dlo, dhi = boot_ci_check(w, rng)
            rr.append(
                {
                    "h": h,
                    "src": src,
                    "series": a,
                    "boot_lo": lo,
                    "boot_hi": hi,
                    "delta_lo": dlo,
                    "delta_hi": dhi,
                }
            )
    print(md(pd.DataFrame(rr), "{:.3f}"))

    # 2. analytic sample sizes
    print("\n## Analytic windows (and live days) for 80 % power\n")
    rows = []
    for (h, src), ss in sources.items():
        for a, w in ss.items():
            row = {"h": h, "src": src, "series": a}
            for th in (0.05, 0.10, 0.20):
                n = analytic_n(w, h, th, ALPHAS["0.05/3"], "dm")
                row[f"DM |{th}| days"] = n / per_day[h]
            for th in (0.0, 0.03):
                n = analytic_n(w, h, th, ALPHAS["0.05/3"], "tost")
                row[f"TOST th={th} days"] = n / per_day[h]
            rows.append(row)
    print(md(pd.DataFrame(rows), "{:.0f}"))

    # 3. simulation: fixed n and sequential
    grids = {
        "1h": [7, 14, 30, 60, 90, 120, 180, 270, 365, 545, 730],
        "1d": [30, 60, 90, 180, 365, 545, 730, 1095, 1825],
        "1w": [91, 182, 365, 730, 1095],
    }
    seq_designs = {"1h": [180, 365], "1d": [365, 730]}

    def looks_days(nmax: int) -> list[int]:
        return [d for d in range(30, nmax, 30)] + [nmax]

    fixed_rows, seq_rows, bound_rows = [], [], []
    bounds = {}
    for h, nmaxs in seq_designs.items():
        for nmax in nmaxs:
            ld = np.array(looks_days(nmax))
            tf = ld / nmax
            for an, al in ALPHAS.items():
                cdm, spend = ld_obf(tf, al)
                ceq, _ = ld_obf(tf, 2 * al)
                bounds[(h, nmax, an)] = (ld, tf, cdm, ceq)
                if nmax == 365:
                    for d_, t_, c1, c2, sp in zip(ld, tf, cdm, ceq, spend):
                        bound_rows.append(
                            {
                                "h": h,
                                "alpha": an,
                                "day": d_,
                                "date": (LIVE_START + pd.Timedelta(days=int(d_))).date(),
                                "t": t_,
                                "cum_spend": sp,
                                "DM |Z|>=": c1,
                                "RCI z": c2,
                            }
                        )
    print("\n## Lan-DeMets OBF boundaries (N_max = 365 days, monthly looks)\n")
    print(md(pd.DataFrame(bound_rows), "{:.3g}"))

    seed = SEED
    for (h, src), ss in sources.items():
        fs = {"main": f_main, "low": f_lo} if h == "1h" else {"main": per_day[h]}
        for fname, pdy in fs.items():
            days_all = sorted(
                set(grids[h]) | {d for nm in seq_designs.get(h, []) for d in looks_days(nm)}
            )
            cps = np.maximum(np.round(np.array(days_all) * pdy).astype(int), 5)
            cps, uix = np.unique(cps, return_index=True)
            days_arr = np.array(days_all)[uix]
            for a, w in ss.items():
                seed += 1
                dm, lr, se = simulate(w, cps, h, seed)
                for an, al in ALPHAS.items():
                    n = cps.astype(float)
                    crit = stats.t.ppf(1 - al / 2, n - 1)
                    rej = np.nan_to_num(np.abs(dm)) >= crit
                    eq = (
                        np.abs(lr) + stats.norm.ppf(1 - al) * np.nan_to_num(se, nan=np.inf)
                        <= MARGIN
                    )
                    for j, d_ in enumerate(days_arr):
                        if d_ not in grids[h]:
                            continue
                        row = {
                            "h": h,
                            "src": src,
                            "f": fname,
                            "series": a,
                            "alpha": an,
                            "days": int(d_),
                            "n": int(cps[j]),
                        }
                        for i, th in enumerate(THETAS):
                            row[f"DM {th:+.2f}"] = rej[i, :, j].mean()
                        for th in (0.0, 0.03, 0.05):
                            i = int(np.argmin(np.abs(THETAS - th)))
                            row[f"EQ {th:+.2f}"] = eq[i, :, j].mean()
                        fixed_rows.append(row)
                    if h in seq_designs and src == "PR" or (h == "1d" and src == "BT"):
                        for nmax in seq_designs[h]:
                            ld, tf, cdm, ceq = bounds[(h, nmax, an)]
                            cols = [int(np.where(days_arr == d_)[0][0]) for d_ in ld]
                            oc, st = sequential(
                                dm[:, :, cols],
                                lr[:, :, cols],
                                se[:, :, cols],
                                cps[cols],
                                tf,
                                cdm,
                                ceq,
                            )
                            for i, th in enumerate(THETAS):
                                sd = ld[st[i]]
                                seq_rows.append(
                                    {
                                        "h": h,
                                        "src": src,
                                        "f": fname,
                                        "series": a,
                                        "alpha": an,
                                        "N_max": nmax,
                                        "theta": th,
                                        "P(DM)": (oc[i] == 0).mean(),
                                        "P(EQ)": (oc[i] == 1).mean(),
                                        "P(fut)": (oc[i] == 2).mean(),
                                        "P(max)": (oc[i] == 3).mean(),
                                        "E[days]": sd.mean(),
                                        "med days": np.median(sd),
                                        "days|DM med": np.median(sd[oc[i] == 0])
                                        if (oc[i] == 0).any()
                                        else np.nan,
                                    }
                                )
    fixed = pd.DataFrame(fixed_rows)
    seqd = pd.DataFrame(seq_rows)
    print("\n## Fixed-n simulated power (DM two-sided) and P(TOST equivalence)\n")
    print(md(fixed, "{:.3f}"))
    print("\n## Group-sequential operating characteristics\n")
    print(md(seqd, "{:.3f}"))


if __name__ == "__main__":
    main()
