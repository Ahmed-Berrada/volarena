"""Risk translation (ADR-013, secondary): 1d VaR backtests and TSFM quantile calibration.

VaR = z * sqrt(F) for the left tail of the window log return (sum of hourly ``ret`` over
[S, S + 24 h), all hours valid), z from the normal and from a standardized Student-t(5).
Tests: Kupiec POF, Christoffersen independence and conditional coverage. Economic figure:
realized volatility of r / sqrt(F) (1 = calibrated) and the share |r| / sqrt(F) > 3.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from volarena.analysis import (
    HORIZON_HOURS,
    LIVE_START,
    _md_table,
    load_backtests,
    load_live,
    release_date,
    samples,
)
from volarena.config import DATA_DIR

LEVELS = (0.99, 0.95)
T_DF = 5
QUANTILE_LEVELS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
NO_QUANTILES_MSG = (
    "Quantile calibration skipped: backtest CSVs do not store quantiles; "
    "it is computed from live records (field `q`) only."
)


# ----------------------------------------------------------------------------- quantiles


def z_value(level: float, dist: str) -> float:
    """Left-tail multiplier: VaR = z * sqrt(F). ``dist``: 'normal' or 't5' (variance 1)."""
    if dist == "normal":
        return float(stats.norm.ppf(level))
    if dist == "t5":
        return float(stats.t.ppf(level, T_DF) * math.sqrt((T_DF - 2) / T_DF))
    raise ValueError(f"unknown distribution {dist!r}")


# ----------------------------------------------------------------------------- returns


def window_returns(hourly: pd.DataFrame, starts, hours: int = 24) -> pd.Series:
    """Sum of hourly ``ret`` over [S, S + hours h) per window start; NaN unless every one
    of the ``hours`` rows exists and is valid."""
    ret = hourly["ret"].where(hourly["valid"].astype(bool))
    starts = pd.DatetimeIndex(pd.to_datetime(starts, utc=True))
    out = np.full(len(starts), np.nan)
    pos = {t: i for i, t in enumerate(ret.index)}
    vals = ret.to_numpy(dtype=float)
    for k, s in enumerate(starts):
        i = pos.get(s)
        if i is None or i + hours > len(vals):
            continue
        if ret.index[i + hours - 1] != s + pd.Timedelta(hours=hours - 1):
            continue  # gap in the index
        seg = vals[i : i + hours]
        if not np.isnan(seg).any():
            out[k] = seg.sum()
    return pd.Series(out, index=starts)


# ----------------------------------------------------------------------------- tests


def _xlogy(x: float, y: float) -> float:
    return 0.0 if x == 0 else x * math.log(y)


def kupiec_pof(hits, p: float) -> dict:
    """Kupiec proportion-of-failures LR test (chi2(1)). ``p`` is the nominal violation rate."""
    h = np.asarray(hits, dtype=int)
    n, x = len(h), int(h.sum())
    if n == 0:
        return {"n": 0, "x": 0, "rate": np.nan, "lr": np.nan, "p": np.nan}
    pi = x / n
    ll0 = _xlogy(n - x, 1 - p) + _xlogy(x, p)
    ll1 = _xlogy(n - x, 1 - pi) + _xlogy(x, pi)
    lr = max(0.0, -2 * (ll0 - ll1))
    return {"n": n, "x": x, "rate": pi, "lr": lr, "p": float(stats.chi2.sf(lr, 1))}


def christoffersen(hits, p: float) -> dict:
    """Christoffersen independence (chi2(1)) and conditional coverage (chi2(2)) tests."""
    h = np.asarray(hits, dtype=int)
    kup = kupiec_pof(h, p)
    nan = {"lr_ind": np.nan, "p_ind": np.nan, "lr_cc": np.nan, "p_cc": np.nan}
    if len(h) < 2:
        return nan
    a, b = h[:-1], h[1:]
    n00 = int(((a == 0) & (b == 0)).sum())
    n01 = int(((a == 0) & (b == 1)).sum())
    n10 = int(((a == 1) & (b == 0)).sum())
    n11 = int(((a == 1) & (b == 1)).sum())
    n0, n1 = n00 + n01, n10 + n11
    pi01 = n01 / n0 if n0 else 0.0
    pi11 = n11 / n1 if n1 else 0.0
    pi = (n01 + n11) / (n0 + n1)
    ll0 = _xlogy(n00 + n10, 1 - pi) + _xlogy(n01 + n11, pi)
    ll1 = _xlogy(n00, 1 - pi01) + _xlogy(n01, pi01) + _xlogy(n10, 1 - pi11) + _xlogy(n11, pi11)
    lr_ind = max(0.0, -2 * (ll0 - ll1))
    lr_cc = kup["lr"] + lr_ind
    return {
        "lr_ind": lr_ind,
        "p_ind": float(stats.chi2.sf(lr_ind, 1)),
        "lr_cc": lr_cc,
        "p_cc": float(stats.chi2.sf(lr_cc, 2)),
    }


def var_backtest(returns, forecast, level: float = 0.99, dist: str = "normal") -> dict:
    """VaR backtest of one (model, asset, sample): hits where r < -z * sqrt(F)."""
    r = np.asarray(returns, dtype=float)
    f = np.asarray(forecast, dtype=float)
    ok = np.isfinite(r) & np.isfinite(f) & (f > 0)
    r, f = r[ok], f[ok]
    sd = np.sqrt(f)
    hits = (r < -z_value(level, dist) * sd).astype(int)
    out = {"level": level, "dist": dist, "violations": int(hits.sum())}
    out.update(kupiec_pof(hits, 1 - level))
    out.update(christoffersen(hits, 1 - level))
    s = r / sd
    out["vt_vol"] = float(np.std(s, ddof=0)) if len(s) else np.nan
    out["share_gt3"] = float((np.abs(s) > 3).mean()) if len(s) else np.nan
    return out


# ----------------------------------------------------------------------------- calibration


def pinball(y, q, tau: float) -> np.ndarray:
    d = np.asarray(y, dtype=float) - np.asarray(q, dtype=float)
    return np.maximum(tau * d, (tau - 1) * d)


def quantile_calibration(df: pd.DataFrame, levels=QUANTILE_LEVELS) -> pd.DataFrame:
    """Coverage of log(realized) by each native quantile and average pinball loss.
    ``df`` needs ``q`` (sequence of len(levels) log-RV quantiles) and ``realized``."""
    rows = []
    d = df[df["q"].notna() & (df["realized"] > 0)]
    if not len(d):
        return pd.DataFrame()
    q = np.vstack([np.asarray(v, dtype=float) for v in d["q"]])
    y = np.log(d["realized"].to_numpy(dtype=float))
    for j, tau in enumerate(levels):
        rows.append(
            {
                "tau": tau,
                "coverage": float((y <= q[:, j]).mean()),
                "pinball": float(pinball(y, q[:, j], tau).mean()),
                "n": len(y),
            }
        )
    out = pd.DataFrame(rows)
    out.attrs["mean_pinball"] = float(out["pinball"].mean())
    return out


def load_live_quantiles(state_dir, scores: pd.DataFrame) -> pd.DataFrame:
    """Join live forecast records carrying ``q`` to final scores (realized)."""
    recs = []
    for f in sorted((Path(state_dir) / "forecasts").glob("*.jsonl")):
        for line in f.read_text().splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("q") is not None:
                recs.append({k: r[k] for k in ("asset", "horizon", "model", "window_start", "q")})
    if not recs or scores is None or not len(scores):
        return pd.DataFrame()
    q = pd.DataFrame(recs)
    q["window_start"] = pd.to_datetime(q["window_start"], utc=True)
    q = q.drop_duplicates(["asset", "horizon", "model", "window_start"], keep="last")
    return q.merge(
        scores[["asset", "horizon", "model", "window_start", "realized"]],
        on=["asset", "horizon", "model", "window_start"],
    )


# ----------------------------------------------------------------------------- driver


def _sample_frame(df: pd.DataFrame, model: str, sample: str, default_release) -> pd.DataFrame:
    if sample == "LV":
        return df
    try:
        rel = release_date(model)
    except KeyError:
        rel = default_release
    return samples(df, model, rel)[sample]


def analyze_risk(
    results_dir,
    data_dir=DATA_DIR,
    sample: str = "PR",
    horizon: str = "1d",
    assets=("BTC", "ETH", "SOL"),
    live_path=None,
    state_dir=None,
) -> dict:
    """Tables: var (per model x asset x level x dist), calib (live TSFM quantiles), meta.
    Non-TSFM models are split at the earliest TSFM release."""
    if sample not in ("PR", "LV", "BT"):
        raise ValueError("sample must be PR, LV or BT")
    if horizon not in HORIZON_HOURS:
        raise ValueError(f"unknown horizon {horizon}")
    hours = HORIZON_HOURS[horizon]
    assets = list(assets)
    live = None
    if sample == "LV" or live_path:
        live = load_live(live_path or Path("live/scores.csv"))
    src = live if sample == "LV" else load_backtests(results_dir, [horizon], assets)
    if src is None or not len(src):
        raise FileNotFoundError("no data for the requested sample")
    tsfms = sorted(src.loc[src["family"] == "tsfm-zero-shot", "model"].unique())
    rels = [release_date(m) for m in tsfms]
    # Non-TSFM rows use the window set of the common-window comparison: from the latest
    # primary-family release (results-v1), so they are paired with the TSFM rows.
    from volarena.analysis import PRIMARY_TSFMS

    prim = [release_date(m) for m in tsfms if m.split("@")[0] in PRIMARY_TSFMS]
    default_release = max(prim) if prim else (max(rels) if rels else LIVE_START)

    rows = []
    for a in assets:
        try:
            from volarena.data import store

            hourly = store.load(a, Path(data_dir), complete=True)
        except FileNotFoundError:
            continue
        sa = src[(src["asset"] == a) & (src["horizon"] == horizon)]
        for m, g in sa.groupby("model"):
            g = _sample_frame(g, m, sample, default_release)
            if not len(g):
                continue
            r = window_returns(hourly, g["window_start"], hours)
            rr = r.reindex(pd.DatetimeIndex(g["window_start"])).to_numpy()
            for lv in LEVELS:
                for dist in ("normal", "t5"):
                    res = var_backtest(rr, g["forecast"].to_numpy(), lv, dist)
                    rows.append({"model": m, "asset": a, "sample": sample, **res})
    var = pd.DataFrame(rows)
    calib, msg = pd.DataFrame(), NO_QUANTILES_MSG
    if sample == "LV" and state_dir is not None and live is not None:
        lq = load_live_quantiles(state_dir, live)
        lq = lq[lq["horizon"] == horizon] if len(lq) else lq
        parts = []
        for (m, a), g in lq.groupby(["model", "asset"]) if len(lq) else []:
            c = quantile_calibration(g)
            if len(c):
                c.insert(0, "asset", a)
                c.insert(0, "model", m)
                parts.append(c)
        if parts:
            calib, msg = pd.concat(parts, ignore_index=True), ""
        else:
            msg = "Quantile calibration: no live records with `q` and final scores yet."
    return {"var": var, "calib": calib, "meta": {"sample": sample, "horizon": horizon, "msg": msg}}


def to_markdown(tables: dict) -> str:
    meta = tables["meta"]
    v = tables["var"]
    cols = [
        "model",
        "asset",
        "violations",
        "n",
        "rate",
        "p",
        "p_ind",
        "p_cc",
        "vt_vol",
        "share_gt3",
    ]
    out = [
        f"# Risk translation: {meta['horizon']}, sample {meta['sample']} (ADR-013, secondary)",
        "",
    ]
    for lv in LEVELS:
        for dist in ("normal", "t5"):
            out += [f"## VaR {int(lv * 100)} %, {dist}", ""]
            t = v[(v["level"] == lv) & (v["dist"] == dist)][cols] if len(v) else v
            out += [
                _md_table(t.rename(columns={"p": "kupiec_p", "rate": "viol_rate"}) if len(t) else t)
            ]
    out += ["## Quantile calibration (TSFM log-RV)", ""]
    out += [meta["msg"] or _md_table(tables["calib"])]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="volarena.risk")
    ap.add_argument("--dir", default="results/v1")
    ap.add_argument("--data", default=str(DATA_DIR))
    ap.add_argument("--sample", default="PR", choices=["PR", "LV", "BT"])
    ap.add_argument("--horizon", default="1d", choices=list(HORIZON_HOURS))
    ap.add_argument("--assets", nargs="+", default=["BTC", "ETH", "SOL"])
    ap.add_argument("--live", default=None, help="live/scores.csv (required for LV)")
    ap.add_argument("--state", default=None, help="state dir holding live/ for quantile records")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    state = Path(a.state) / "live" if a.state else None
    t = analyze_risk(a.dir, a.data, a.sample, a.horizon, a.assets, a.live, state)
    md = to_markdown(t)
    if a.out:
        Path(a.out).write_text(md)
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
