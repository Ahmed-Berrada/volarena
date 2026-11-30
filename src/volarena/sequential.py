"""Group-sequential confirmatory analysis of the live 1h family (amendment A4).

Design (PREREGISTRATION.md "Amendment A4", docs/POWER.md sections 4 and 6; the boundary
formulas are those of scripts/power_study.py, copied so that analysis and design match):

- Looks for H1 (DM) at days 90, 120, ..., 330, 365 after the live start; equivalence looks
  monthly to day 730. Nothing confirmatory before day 90.
- DM: reject when |t| >= 1.15 * c_k, c_k Lan-DeMets O'Brien-Fleming-type at the Holm level.
- Equivalence: theta +/- 1.20 * e_k * SE inside the margin (0.10 first, then 0.05), e_k for
  level 2 * alpha over 730 days. The factors 1.15 and 1.20 are fixed, never re-estimated.
- Non-binding futility from half of each arm's horizon at conditional power < 10 %.
- Family: 3 TSFMs x 3 assets on the 1h horizon vs log-har-s, graphical sequential Holm
  (equal weights; each DM rejection passes its level to the others: alpha / (9 - rejected)).
  The pooled-over-assets series of each TSFM is reported at the fixed level alpha / 9
  (Bonferroni over three pooled hypotheses, outside the Holm graph).

The state at a look is obtained by replaying every earlier look on the data available
then, so an earlier rejection or equivalence stays decided.

Run: ``uv run python -m volarena.sequential --scores <csv> --now <iso> --out <md>``
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Callable, Iterable
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from volarena.analysis import _step_hours, base_name, hac_lag, load_live

SEED = 20261130
ALPHA = 0.05
KAPPA_DM = 1.15
KAPPA_EQ = 1.20
MARGINS = (0.10, 0.05)  # fixed sequence
FUT_CP = 0.10
FUT_FROM = 0.5
FIRST_LOOK = 90
N_DM = 365
N_EQ = 730
NSIM = 1_000_000
TSFMS = ("chronos-2", "timesfm-2.5", "tirex")
ASSETS = ("BTC", "ETH", "SOL")
BENCH = "log-har-s"
HORIZON = "1h"
DEFAULT_LIVE_START = "2026-11-29"  # = analysis.LIVE_START (first issued window day)


# ------------------------------------------------------------------ boundaries


def ld_obf(tfrac: np.ndarray, alpha: float, nsim: int = NSIM, seed: int = SEED):
    """Two-sided Lan-DeMets O'Brien-Fleming-type boundaries (|Z| >= c_k) by Monte Carlo
    of the canonical joint distribution (identical to scripts/power_study.py)."""
    rng = np.random.default_rng(seed)
    spend = 2 - 2 * stats.norm.cdf(stats.norm.ppf(1 - alpha / 2) / np.sqrt(tfrac))
    inc = np.diff(np.concatenate([[0], spend]))
    dt = np.diff(np.concatenate([[0], tfrac]))
    bm = np.zeros(nsim)
    alive = np.ones(nsim, bool)
    cs = []
    for k in range(len(tfrac)):
        bm += rng.standard_normal(nsim) * np.sqrt(dt[k])
        z = np.abs(bm / np.sqrt(tfrac[k]))
        m = int(round(inc[k] * nsim))
        if m < 200:
            c = stats.norm.ppf(1 - inc[k] / 2) if inc[k] > 0 else np.inf
        else:
            c = np.sort(z[alive])[::-1][m - 1]
        cs.append(c)
        alive &= c > z
    return np.array(cs), spend


def look_days(nmax: int, first: int = FIRST_LOOK, step: int = 30) -> list[int]:
    """Monthly looks from `first`; the last regular look is dropped if within 15 days of
    the final analysis at day `nmax` (identical to scripts/power_study.py)."""
    ds = [d for d in range(first, nmax, step) if nmax - d >= 15]
    return ds + [nmax]


def boundaries(look_days_, total_days: int, alpha: float, nsim: int = NSIM):
    """(c_k, e_k) on the given look grid: DM critical values (spending of `alpha`) and
    equivalence constants (level 2 * alpha), both O'Brien-Fleming-type over `total_days`.
    Use the 365-day grid for c_k and the 730-day grid for e_k, as in the design."""
    tf = np.asarray(look_days_, float) / total_days
    c, _ = ld_obf(tf, alpha, nsim)
    e, _ = ld_obf(tf, 2 * alpha, nsim)
    return c, e


@lru_cache(maxsize=64)
def _bounds(alpha: float, nsim: int):
    dl, el = look_days(N_DM), look_days(N_EQ)
    c, _ = boundaries(dl, N_DM, alpha, nsim)
    _, e = boundaries(el, N_EQ, alpha, nsim)
    return dict(zip(dl, c, strict=True)), dict(zip(el, e, strict=True))


# ------------------------------------------------------------------ statistics


def _hac(u: np.ndarray, v: np.ndarray, lag: int) -> float:
    n = len(u)
    out = u @ v / n
    for k in range(1, lag + 1):
        out += (1 - k / (lag + 1)) * (u[k:] @ v[:-k] + v[k:] @ u[:-k]) / n
    return float(out)


def pair_stats(la, lb, step: float = 1.0) -> dict:
    """theta = log(mean la / mean lb), delta-method HAC SE (same lag rule as dm_test), DM t."""
    from volarena.analysis import dm_test

    a, b = np.asarray(la, float), np.asarray(lb, float)
    n = len(a)
    out = {"n": n, "theta": np.nan, "se": np.nan, "t": np.nan}
    if n < 10:
        return out
    ma, mb = a.mean(), b.mean()
    lag = min(hac_lag(n, 1, step), n - 1)
    x, y = a - ma, b - mb
    var = (_hac(x, x, lag) / ma**2 + _hac(y, y, lag) / mb**2 - 2 * _hac(x, y, lag) / (ma * mb)) / n
    out["theta"] = float(math.log(ma / mb))
    out["se"] = float(math.sqrt(var)) if var > 0 else np.nan
    out["t"] = float(dm_test(a, b, 1, step).stat)
    return out


def cond_power_dm(t: float, frac: float, z_final: float) -> float:
    bt = t * math.sqrt(frac)
    mu, sd = bt / frac, math.sqrt(1 - frac)
    return float(stats.norm.sf((z_final - mu) / sd) + stats.norm.cdf((-z_final - mu) / sd))


def cond_power_eq(est: float, se: float, frac: float, e_final: float, margin: float) -> float:
    a = margin - e_final * se * math.sqrt(frac)
    if not a > 0:
        return 0.0
    sv = se * math.sqrt(frac * (1 - frac))
    m0 = frac * est
    return float(stats.norm.cdf((a - m0) / sv) - stats.norm.cdf((-a - m0) / sv))


# ------------------------------------------------------------------ graphical Holm


def holm_pass(
    hyps: Iterable, test: Callable[[object, float], bool], alpha: float, rejected: Iterable = ()
):
    """Graphical sequential Holm with equal weights: every open hypothesis is tested at
    alpha / (m - r), r the number rejected so far; each rejection raises the level of the
    others, until nothing new is rejected. Returns (rejected set, final level)."""
    hyps = list(hyps)
    rej = set(rejected)
    m = len(hyps)
    while True:
        level = alpha / (m - len(rej)) if len(rej) < m else alpha
        new = [h for h in hyps if h not in rej and test(h, level)]
        if not new:
            return rej, level
        rej.update(new)


# ------------------------------------------------------------------ replay


class _Arm:
    """Per-hypothesis state across looks."""

    def __init__(self):
        self.reject = None  # (day, "better"|"worse")
        self.eq = {}  # margin -> day first reached
        self.dm_closed = None  # (day, reason)
        self.eq_closed = None

    def stopped(self) -> bool:
        return self.reject is not None


def _asof(df: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    return df[df["end"] <= cutoff]


def _evaluate(st: _Arm, key, s: dict, day: int, level: float, dm_set: dict, eq_set: dict):
    """Apply the equivalence rule and futility at a look (DM rejection is handled by the
    Holm pass). Returns per-look diagnostics."""
    c, e = dm_set.get(day), eq_set.get(day)
    info = {"day": day, **s, "dm_crit": None if c is None else KAPPA_DM * c, "eq_const": None}
    if e is not None:
        info["eq_const"] = KAPPA_EQ * e
    se, th = s["se"], s["theta"]
    if e is not None and not np.isnan(se) and not st.stopped() and st.eq_closed is None:
        for m in MARGINS:
            if m not in st.eq and abs(th) + KAPPA_EQ * e * se <= m:
                st.eq[m] = day
    # futility (non-binding)
    last_dm = max(dm_set)
    last_eq = max(eq_set)
    z_fin = KAPPA_DM * dm_set[last_dm]
    e_fin = KAPPA_EQ * eq_set[last_eq]
    fd, fe = day / N_DM, day / N_EQ
    info["cp_dm"] = info["cp_eq"] = None
    if st.dm_closed is None and not np.isnan(s["t"]):
        if fd >= 1:
            st.dm_closed = (day, "horizon")
        elif fd >= FUT_FROM:
            info["cp_dm"] = cp = cond_power_dm(s["t"], fd, z_fin)
            if cp < FUT_CP:
                st.dm_closed = (day, "futility")
    if st.eq_closed is None and not np.isnan(se):
        if fe >= 1:
            st.eq_closed = (day, "horizon")
        elif fe >= FUT_FROM:
            info["cp_eq"] = cp = cond_power_eq(th, se, fe, e_fin, MARGINS[0])
            if cp < FUT_CP:
                st.eq_closed = (day, "futility")
    return info


def _replay(series: dict, grid: list[int], start: pd.Timestamp, level_fn, graph: bool):
    """Replay all looks of `grid` on `series` (key -> frame with la, lb, end)."""
    keys = list(series)
    states = {k: _Arm() for k in keys}
    last = {}
    rejected: set = set()
    for day in grid:
        cutoff = start + pd.Timedelta(days=day)
        stat = {}
        for k in keys:
            d = _asof(series[k], cutoff)
            step = _step_hours(d.index) if len(d) else 1.0
            stat[k] = pair_stats(d["la"].to_numpy(), d["lb"].to_numpy(), step)

        def test(k, level, day=day, stat=stat):
            st = states[k]
            if st.dm_closed or st.stopped() or st.eq.get(MARGINS[0]):
                return False
            c = _bounds(level, NSIM)[0].get(day)
            t = stat[k]["t"]
            return c is not None and not np.isnan(t) and abs(t) >= KAPPA_DM * c

        open_ = [k for k in keys]
        if graph:
            new, _ = holm_pass(open_, test, ALPHA, rejected)
        else:
            new = rejected | {k for k in keys if test(k, level_fn(0))}
        for k in new - rejected:
            states[k].reject = (day, "better" if stat[k]["t"] < 0 else "worse")
        rejected = new
        level = level_fn(len(rejected))
        dm_set, eq_set = _bounds(level, NSIM)
        for k in keys:
            last[k] = _evaluate(states[k], k, stat[k], day, level, dm_set, eq_set)
            last[k]["level"] = level
        # equivalence uses the level in force after rejections; stopped hypotheses freeze
    return states, last, level_fn(len(rejected)), rejected


def _decision(st: _Arm) -> str:
    if st.reject:
        return f"reject (TSFM {st.reject[1]})"
    if st.eq.get(0.05) is not None:
        return "equivalent at 0.05"
    if st.eq.get(0.10) is not None:
        return "equivalent at 0.10"
    if st.dm_closed and st.eq_closed:
        both_h = st.dm_closed[1] == "horizon" and st.eq_closed[1] == "horizon"
        return "inconclusive" if both_h else "futile"
    return "continue"


# ------------------------------------------------------------------ data


def _pairs(df: pd.DataFrame) -> tuple[dict, dict]:
    """key (tsfm, asset) -> frame(la, lb, end) on the 1h windows, plus the model names."""
    df = df[df["horizon"] == HORIZON].copy()
    df["end"] = pd.to_datetime(df["window_end"], utc=True)
    names = {}

    def version(m: str) -> int:
        tail = m.rsplit("@", 1)[-1]
        return int(tail) if tail.isdigit() else 0

    for model in sorted(df["model"].unique(), key=lambda m: (base_name(m), version(m))):
        names[base_name(model)] = model  # highest version wins (numeric: @10 > @2)
    bench = names.get(BENCH)
    out = {}
    for ts in TSFMS:
        for a in ASSETS:
            key = (ts, a)
            m = names.get(ts)
            if m is None or bench is None:
                out[key] = pd.DataFrame(columns=["la", "lb", "end"])
                continue
            sub = df[df["asset"] == a]
            w = sub[sub["model"].isin([m, bench])].pivot_table(
                index="window_start", columns="model", values="qlike"
            )
            ends = sub.drop_duplicates("window_start").set_index("window_start")["end"]
            if m not in w or bench not in w:
                out[key] = pd.DataFrame(columns=["la", "lb", "end"])
                continue
            f = pd.DataFrame({"la": w[m], "lb": w[bench]}).dropna().sort_index()
            f["end"] = ends.reindex(f.index)
            out[key] = f
    return out, names


def _pooled(pairs: dict) -> dict:
    out = {}
    for ts in TSFMS:
        frames = [pairs[(ts, a)] for a in ASSETS]
        if any(f.empty for f in frames):
            out[(ts, "pooled")] = pd.DataFrame(columns=["la", "lb", "end"])
            continue
        idx = frames[0].index
        for f in frames[1:]:
            idx = idx.intersection(f.index)
        la = sum(f.loc[idx, "la"] for f in frames) / 3
        lb = sum(f.loc[idx, "lb"] for f in frames) / 3
        end = pd.concat([f.loc[idx, "end"] for f in frames], axis=1).max(axis=1)
        out[(ts, "pooled")] = pd.DataFrame({"la": la, "lb": lb, "end": end})
    return out


# ------------------------------------------------------------------ look


def _clean(o):
    if isinstance(o, dict):
        return {str(k) if isinstance(k, tuple) else k: _clean(v) for k, v in o.items()}
    if isinstance(o, list | tuple):
        return [_clean(v) for v in o]
    if isinstance(o, float | np.floating):
        return None if np.isnan(o) or np.isinf(o) else float(o)
    if isinstance(o, np.integer):
        return int(o)
    return o


def look(scores_csv_path, now, live_start: str = DEFAULT_LIVE_START) -> dict:
    """Confirmatory state at the latest scheduled look <= now (see module doc)."""
    start = pd.Timestamp(live_start, tz="UTC")
    now_ts = pd.Timestamp(now)
    now_ts = now_ts.tz_localize("UTC") if now_ts.tzinfo is None else now_ts.tz_convert("UTC")
    df = load_live(scores_csv_path)
    pairs, names = _pairs(df)
    allp = {**pairs, **_pooled(pairs)}
    grid = sorted(set(look_days(N_DM)) | set(look_days(N_EQ)))
    done = [d for d in grid if start + pd.Timedelta(days=d) <= now_ts]
    first = start + pd.Timedelta(days=FIRST_LOOK)
    res = {
        "now": now_ts.isoformat(),
        "live_start": start.isoformat(),
        "horizon": HORIZON,
        "benchmark": names.get(BENCH, BENCH),
        "dm_looks": look_days(N_DM),
        "eq_looks": look_days(N_EQ),
    }
    if not done:
        desc = []
        for (ts, a), f in allp.items():
            f = _asof(f, now_ts)
            s = pair_stats(f["la"].to_numpy(), f["lb"].to_numpy(), 1.0)
            desc.append({"tsfm": ts, "asset": a, "n": s["n"], "theta": s["theta"]})
        res.update(
            status=f"no confirmatory look before {first.date()}",
            note="Descriptive numbers only; no test, no decision.",
            descriptive=desc,
        )
        return _clean(res)
    grid = done
    day = grid[-1]
    series = {k: allp[k] for k in pairs}
    states, last, level, rejected = _replay(
        series, grid, start, lambda r: ALPHA / max(1, len(series) - r), True
    )
    pseries = {k: allp[k] for k in allp if k[1] == "pooled"}
    pstates, plast, plevel, _ = _replay(pseries, grid, start, lambda r: ALPHA / 9, False)
    rows = []
    for pooled, (sts, lst) in ((False, (states, last)), (True, (pstates, plast))):
        for k, st in sts.items():
            info = lst[k]
            c, e = info["dm_crit"], info["eq_const"]
            se, th = info["se"], info["theta"]
            ci = {}
            if e is not None and not np.isnan(se):
                ci = {m: [th - e * se, th + e * se] for m in MARGINS}
            rows.append(
                {
                    "tsfm": k[0],
                    "asset": k[1],
                    "pooled": pooled,
                    "n": info["n"],
                    "theta": th,
                    "se": se,
                    "dm_t": info["t"],
                    "dm_crit": c,
                    "level": info["level"],
                    "eq_const": e,
                    "eq_ci": {str(m): v for m, v in ci.items()},
                    "cp_dm": info["cp_dm"],
                    "cp_eq": info["cp_eq"],
                    "dm_arm": st.dm_closed[1] if st.dm_closed else "open",
                    "eq_arm": st.eq_closed[1] if st.eq_closed else "open",
                    "rejected_day": st.reject[0] if st.reject else None,
                    "eq_days": {str(m): d for m, d in st.eq.items()},
                    "decision": _decision(st),
                }
            )
    res.update(
        status="confirmatory look",
        look_day=day,
        look_date=(start + pd.Timedelta(days=day)).isoformat(),
        holm_level=level,
        n_rejected=len(rejected),
        pooled_level=plevel,
        rows=rows,
    )
    return _clean(res)


# ------------------------------------------------------------------ output


def to_json(result: dict) -> str:
    return json.dumps(result, indent=2, sort_keys=False)


def _f(v, nd=3):
    return "" if v is None else f"{v:.{nd}f}"


def to_markdown(result: dict) -> str:
    out = ["# VolArena sequential confirmatory analysis (1h, amendment A4)", ""]
    out.append(f"Now: {result['now']}. Benchmark: {result['benchmark']}.")
    if result["status"] != "confirmatory look":
        out += ["", f"**{result['status']}**", "", f"**NON-CONFIRMATORY.** {result['note']}", ""]
        out += ["| TSFM | asset | n | theta (descriptive) |", "|---|---|---|---|"]
        for r in result["descriptive"]:
            out.append(f"| {r['tsfm']} | {r['asset']} | {r['n']} | {_f(r['theta'])} |")
        return "\n".join(out) + "\n"
    out.append(
        f"Look day {result['look_day']} ({result['look_date'][:10]}). Holm level per asset "
        f"hypothesis {result['holm_level']:.5f} ({result['n_rejected']} rejected); pooled rows "
        f"at the fixed level {result['pooled_level']:.5f}, outside the Holm graph."
    )
    out += [
        "",
        "DM rejects at |t| >= 1.15 c_k; equivalence when theta +/- 1.20 e_k SE lies inside the "
        "margin (0.10, then 0.05). Futility is non-binding.",
        "",
        "| TSFM | asset | n | theta | SE | DM t | 1.15 c_k | CI (1.20 e_k) | CP DM | CP eq "
        "| decision |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in result["rows"]:
        ci = r["eq_ci"].get("0.1")
        cis = f"[{_f(ci[0])}, {_f(ci[1])}]" if ci else ""
        out.append(
            f"| {r['tsfm']} | {r['asset']} | {r['n']} | {_f(r['theta'])} | {_f(r['se'], 4)} | "
            f"{_f(r['dm_t'], 2)} | {_f(r['dm_crit'], 2)} | {cis} | {_f(r['cp_dm'], 2)} | "
            f"{_f(r['cp_eq'], 2)} | {r['decision']} |"
        )
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--scores", required=True)
    p.add_argument("--now", required=True)
    p.add_argument("--live-start", default=DEFAULT_LIVE_START)
    p.add_argument("--out", help="Markdown output path (a .json is written beside it)")
    a = p.parse_args(argv)
    res = look(a.scores, a.now, a.live_start)
    md = to_markdown(res)
    if a.out:
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(md)
        out.with_suffix(".json").write_text(to_json(res))
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
