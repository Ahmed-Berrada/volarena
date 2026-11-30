"""Statistical analysis exactly as pre-registered (PREREGISTRATION.md §§ 2, 5; ADR-011/012).

Pure functions (``dm_test``, ``tost_equivalence``, ``holm``, ``pooled_dm``, robustness
helpers, ``samples``, stress flags) and one orchestrator (``analyze``) that returns pandas
tables, rendered by ``to_markdown``.

Run: ``uv run python -m volarena.analysis --dir results/v1 --sample PR --out docs/results-v1.md``
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from volarena.report import benchmark, gap_did
from volarena.scoring import model_confidence_set

SEED = 20261130
MARGIN = 0.05
ALPHA = 0.05
LIVE_START = pd.Timestamp("2026-11-29", tz="UTC")
BT_START = pd.Timestamp("2021-01-01", tz="UTC")
PLACEBO_SPLIT = pd.Timestamp("2024-01-01", tz="UTC")
HORIZON_HOURS = {"1h": 1, "1d": 24, "1w": 168}
# Fallback if the optional tsfm module cannot be imported (kept equal to models/tsfm.py).
_RELEASES = {
    "chronos-2": "2025-10-30",
    "timesfm-2.5": "2025-10-01",
    "tirex": "2025-05-26",
    "moirai-2": "2025-11-04",
    "ttm": "2024-10-08",
}


def base_name(model: str) -> str:
    return model.split("@")[0]


def release_date(model: str) -> pd.Timestamp:
    """Release date (UTC) of a TSFM, read from ``volarena.models.tsfm`` classes."""
    name = base_name(model)
    date = None
    try:
        from volarena.models import legacy, tsfm

        for mod in (tsfm, legacy):
            for obj in vars(mod).values():
                if isinstance(obj, type) and getattr(obj, "name", None) == name:
                    date = getattr(obj, "released", None) or date
    except Exception:  # noqa: BLE001 - optional heavy deps
        date = None
    date = date or _RELEASES.get(name)
    if date is None:
        raise KeyError(f"no release date for {model}")
    return pd.Timestamp(date, tz="UTC")


# ----------------------------------------------------------------------------- DM


def hac_lag(n: int, horizon_hours: int, step: float = 1) -> int:
    """Newey-West lag: max(floor(4 (n/100)^(2/9)), h - 1, floor24) where h is the horizon in
    observations (ceil(horizon_hours / step)) and floor24 = ceil(24 / step) at 1h, else 0.
    ``step`` is the spacing between kept windows in hours."""
    h_obs = max(1, math.ceil(horizon_hours / step))
    floor24 = math.ceil(24 / step) if horizon_hours == 1 else 0
    return max(int(np.floor(4 * (n / 100) ** (2 / 9))), h_obs - 1, floor24)


@dataclass(frozen=True)
class DM:
    mean_diff: float  # mean(la - lb); negative = a better
    stat: float
    p_value: float
    n: int
    lag: int


def dm_test(la, lb, horizon_hours: int, step: float = 1) -> DM:
    """Two-sided DM test with Newey-West (Bartlett) variance, HLN correction, t(n-1)."""
    d = np.asarray(la, float) - np.asarray(lb, float)
    d = d[~np.isnan(d)]
    n = len(d)
    lag = hac_lag(n, horizon_hours, step) if n else 0
    if n < 10:
        return DM(float(d.mean()) if n else np.nan, np.nan, np.nan, n, lag)
    lag = min(lag, n - 1)
    dc = d - d.mean()
    lrv = dc @ dc / n
    for k in range(1, lag + 1):
        lrv += 2 * (1 - k / (lag + 1)) * (dc[k:] @ dc[:-k]) / n
    if lrv <= 0:
        return DM(float(d.mean()), np.nan, np.nan, n, lag)
    h = max(1, math.ceil(horizon_hours / step))
    hln = math.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    stat = d.mean() / math.sqrt(lrv / n) * hln
    return DM(float(d.mean()), float(stat), float(2 * stats.t.sf(abs(stat), n - 1)), n, lag)


def _sb_means(cols: list[np.ndarray], reps: int, rng, mean_block: float, chunk: int = 200):
    """Stationary-bootstrap means (Politis-Romano, geometric blocks, circular) of aligned
    columns, with the same resampled indices for every column. Shape (len(cols), reps)."""
    n = len(cols[0])
    p = 1.0 / max(mean_block, 1.0)
    ar = np.arange(n)
    out = np.empty((len(cols), reps))
    for s in range(0, reps, chunk):
        r = min(chunk, reps - s)
        new = rng.random((r, n)) < p
        new[:, 0] = True
        starts = rng.integers(0, n, size=(r, n))
        last = np.maximum.accumulate(np.where(new, ar, 0), axis=1)
        idx = (np.take_along_axis(starts, last, axis=1) + ar - last) % n
        for j, c in enumerate(cols):
            out[j, s : s + r] = c[idx].mean(axis=1)
    return out


def dm_bootstrap_p(la, lb, reps: int = 2000, seed: int = SEED) -> float:
    """Robustness: stationary block-bootstrap p-value (mean block n^(1/3)) for mean(la-lb)=0."""
    d = np.asarray(la, float) - np.asarray(lb, float)
    d = d[~np.isnan(d)]
    n = len(d)
    if n < 10:
        return float("nan")
    rng = np.random.default_rng(seed)
    m = _sb_means([d], reps, rng, n ** (1 / 3))[0] - d.mean()
    return float((np.sum(np.abs(m) >= abs(d.mean())) + 1) / (reps + 1))


# ----------------------------------------------------------------------------- TOST


def tost_equivalence(la, lb, margin: float = MARGIN, reps: int = 2000, seed: int = SEED) -> dict:
    """Equivalence of mean losses on theta = log(mean la / mean lb): 90 % stationary-bootstrap
    percentile CI (mean block n^(1/3)); equivalent iff CI is inside [-margin, margin].
    ``p`` = max of the two one-sided bootstrap p-values (equivalent at 5 % iff the 90 % CI
    is inside), usable for Holm."""
    a, b = np.asarray(la, float), np.asarray(lb, float)
    ok = ~(np.isnan(a) | np.isnan(b))
    a, b = a[ok], b[ok]
    n = len(a)
    if n < 10:
        return {
            "theta": np.nan,
            "ci_lo": np.nan,
            "ci_hi": np.nan,
            "p": np.nan,
            "equivalent": False,
            "n": n,
        }
    rng = np.random.default_rng(seed)
    ma, mb = _sb_means([a, b], reps, rng, n ** (1 / 3))
    th = np.log(ma / mb)
    lo, hi = np.percentile(th, [5, 95])
    p_lo = (np.sum(th <= -margin) + 1) / (reps + 1)
    p_hi = (np.sum(th >= margin) + 1) / (reps + 1)
    return {
        "theta": float(np.log(a.mean() / b.mean())),
        "ci_lo": float(lo),
        "ci_hi": float(hi),
        "p": float(max(p_lo, p_hi)),
        "equivalent": bool(lo > -margin and hi < margin),
        "n": n,
    }


PRIMARY_TSFMS = ("chronos-2", "timesfm-2.5", "tirex")  # H1 family (A4)


def holm(pvalues: dict) -> dict:
    """Holm step-down adjusted p-values. NaN entries are left NaN and not counted."""
    items = [(k, v) for k, v in pvalues.items() if v is not None and not np.isnan(v)]
    items.sort(key=lambda kv: kv[1])
    m = len(items)
    out = {k: float("nan") for k in pvalues}
    run = 0.0
    for i, (k, v) in enumerate(items):
        run = max(run, min(1.0, (m - i) * v))
        out[k] = run
    return out


# ----------------------------------------------------------------------------- pooled


def pool_losses(by_asset: dict) -> pd.Series:
    """Per-window average across assets on the windows common to all assets."""
    return pd.concat({k: v.dropna() for k, v in by_asset.items()}, axis=1, join="inner").mean(
        axis=1
    )


def pooled_dm(
    la_by_asset: dict,
    lb_by_asset: dict,
    horizon_hours: int,
    step: float = 1,
    reps: int = 2000,
    seed: int = SEED,
) -> dict:
    """Average the loss differential across assets per common window, then DM; the bootstrap
    variant resamples the common time blocks. Inputs: dict asset -> Series indexed by window."""
    da = {k: la_by_asset[k] - lb_by_asset[k] for k in la_by_asset}
    d = pool_losses(da)
    zero = np.zeros(len(d))
    dm = dm_test(d.to_numpy(), zero, horizon_hours, step)
    return {"dm": dm, "p_boot": dm_bootstrap_p(d.to_numpy(), zero, reps, seed), "n": len(d)}


# ----------------------------------------------------------------------------- robustness


def winsorize(x, lo: float = 1, hi: float = 99) -> np.ndarray:
    x = np.asarray(x, float)
    a, b = np.nanpercentile(x, [lo, hi])
    return np.clip(x, a, b)


def patton_loss(y, f, b: int) -> np.ndarray:
    """Patton (2011) family; b=-2 is QLIKE, b=0 is MSE/2; b=-1 is its limit."""
    y, f = np.asarray(y, float), np.asarray(f, float)
    if b == -2:
        return y / f - np.log(y / f) - 1
    if b == -1:
        return f - y + y * np.log(y / f)
    return (y ** (b + 2) - f ** (b + 2)) / ((b + 1) * (b + 2)) - f ** (b + 1) * (y - f) / (b + 1)


def robustness(pair: pd.DataFrame, horizon_hours: int, step: float, reps: int, seed: int) -> dict:
    """``pair`` columns: la, lb (QLIKE), fa, fb (forecasts), y (realized)."""
    la, lb = pair["la"].to_numpy(), pair["lb"].to_numpy()
    out = {
        "p_winsor": dm_test(winsorize(la), winsorize(lb), horizon_hours, step).p_value,
        "p_boot": dm_bootstrap_p(la, lb, reps, seed),
    }
    d = la - lb
    d = d[d != 0]
    out["p_wilcoxon"] = float(stats.wilcoxon(d).pvalue) if len(d) >= 10 else float("nan")
    ok = (pair[["fa", "fb", "y"]] > 0).all(axis=1).to_numpy()
    y = pair["y"].to_numpy()[ok]
    fa, fb = pair["fa"].to_numpy()[ok], pair["fb"].to_numpy()[ok]
    sc = y.mean() if len(y) else 1.0
    for b in (-1, 0):
        out[f"p_patton_b{b}"] = dm_test(
            patton_loss(y / sc, fa / sc, b), patton_loss(y / sc, fb / sc, b), horizon_hours, step
        ).p_value
    ea, eb = (np.log(y) - np.log(fa)) ** 2, (np.log(y) - np.log(fb)) ** 2
    out["logrv_mse_ratio"] = float(ea.mean() / eb.mean()) if len(y) else float("nan")
    return out


def rob_agreement(raw_p: float, rob: dict) -> str:
    keys = ["p_winsor", "p_boot", "p_wilcoxon", "p_patton_b-1", "p_patton_b0"]
    if np.isnan(raw_p):
        return ""
    sig = raw_p < ALPHA
    k = sum(1 for key in keys if not np.isnan(rob[key]) and (rob[key] < ALPHA) == sig)
    return f"{k}/5 agree with raw DM ({'sig' if sig else 'n.s.'})"


# ----------------------------------------------------------------------------- samples


def samples(df: pd.DataFrame, model: str, release=None, live_start=LIVE_START) -> dict:
    """Split windows (by window_start) into BT_m = [2021-01-01, release) and
    PR_m = [release, live_start). Samples never overlap."""
    rel = (
        pd.Timestamp(release, tz="UTC")
        if release is not None and not isinstance(release, pd.Timestamp)
        else release
    )
    rel = release_date(model) if rel is None else rel
    if rel.tzinfo is None:
        rel = rel.tz_localize("UTC")
    ws = pd.to_datetime(df["window_start"], utc=True)
    return {
        "BT": df[(ws >= BT_START) & (ws < rel)],
        "PR": df[(ws >= rel) & (ws < live_start)],
    }


def status_label(model: str, sample: str) -> str:
    name = base_name(model)
    secondary = name not in PRIMARY_TSFMS
    if sample == "LV":
        return "secondary family (A6)" if secondary else "confirmatory (primary family at 1h, A4)"
    if sample == "PR":
        if name == "chronos-2":
            return "exploratory (seen before freeze)"
        if name == "ttm":  # A8: its fixed S2 was estimated on 2020-2025, overlapping its PR
            return "exploratory (S2 fitted on data overlapping PR, A8)"
        return (
            "confirmatory-secondary, secondary family (A6)"
            if secondary
            else ("confirmatory-secondary")
        )
    return "descriptive (may overlap pretraining)"


# ----------------------------------------------------------------------------- loading


def _norm(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["window_start"] = pd.to_datetime(df["window_start"], utc=True)
    return df


def load_backtests(results_dir, horizons, assets) -> pd.DataFrame:
    """bt_<ASSET>_<H>.csv (and bt_tsfm/ if present) -> long frame with asset, horizon."""
    root = Path(results_dir)
    parts = []
    for sub in (root, root / "bt_tsfm"):
        for a in assets:
            for h in horizons:
                p = sub / f"bt_{a}_{h}.csv"
                if p.exists():
                    d = _norm(pd.read_csv(p))
                    d["asset"], d["horizon"] = a, h
                    parts.append(d)
    if not parts:
        return pd.DataFrame()
    out = pd.concat(parts, ignore_index=True)
    return out.drop_duplicates(["asset", "horizon", "window_start", "model"], keep="first")


def load_live(path) -> pd.DataFrame:
    """Live scores restricted to status == 'ok' and final == True (PREREGISTRATION § 7)."""
    d = pd.read_csv(path)
    fin = d["final"].astype(str).str.lower().isin(["true", "1"])
    d = d[(d["status"] == "ok") & fin]
    return _norm(d)


def _step_hours(idx: pd.Index) -> float:
    # as_unit("ns"): pandas 3 infers the resolution (s/us) when parsing strings, so raw
    # asi8 values are not nanoseconds unless forced (this bug once made weekly windows look
    # hourly and inflated the 1d/1w DM statistics).
    ix = pd.DatetimeIndex(sorted(set(idx))).as_unit("ns")
    if len(ix) < 2:
        return 1.0
    return max(1.0, float(np.median(np.diff(ix.asi8)) / 3.6e12))


def _pair(df: pd.DataFrame, model: str, bench: str) -> pd.DataFrame:
    """Paired losses of ``model`` and ``bench`` on common windows; empty if either model has
    no forecast in ``df`` (e.g. a model that does not cover this asset or horizon)."""
    sub = df[df["model"].isin([model, bench])]
    if not {model, bench} <= set(sub["model"]):
        return pd.DataFrame(columns=["la", "lb", "fa", "fb", "y"])
    w = sub.pivot_table(index="window_start", columns="model", values=["qlike", "forecast"])
    r = sub.drop_duplicates("window_start").set_index("window_start")["realized"]
    out = pd.DataFrame(
        {
            "la": w["qlike"][model],
            "lb": w["qlike"][bench],
            "fa": w["forecast"][model],
            "fb": w["forecast"][bench],
        }
    )
    out["y"] = r.reindex(out.index)
    return out.dropna().sort_index()


# ----------------------------------------------------------------------------- stress (H4)


def stress_flags(
    bench_rows: pd.DataFrame,
    horizon_hours: int,
    sample_index,
    lookback_days: int = 365,
    q: float = 0.9,
    min_obs: int = 30,
) -> pd.DataFrame:
    """Ex-ante stress: benchmark forecast at S > p90 of realized RV of same-horizon windows
    closed (end <= S) in the preceding ``lookback_days``. ``bench_rows`` is the full history of
    the benchmark (columns window_start, forecast, realized). Returns forecast, threshold,
    stress (bool) and valid (False when fewer than ``min_obs`` closed windows)."""
    h = bench_rows.drop_duplicates("window_start").sort_values("window_start")
    starts = pd.DatetimeIndex(h["window_start"]).as_unit("ns")
    ends = (starts + pd.Timedelta(hours=horizon_hours)).asi8
    real = h["realized"].to_numpy(float)
    fc = pd.Series(h["forecast"].to_numpy(float), index=starts)
    look = pd.Timedelta(days=lookback_days).value
    thr = []
    for s in pd.DatetimeIndex(sample_index).as_unit("ns"):
        hi = np.searchsorted(ends, s.value, side="right")
        lo = np.searchsorted(ends, s.value - look, side="right")
        v = real[lo:hi]
        v = v[~np.isnan(v)]
        thr.append(np.quantile(v, q) if len(v) >= min_obs else np.nan)
    out = pd.DataFrame({"threshold": thr}, index=pd.DatetimeIndex(sample_index))
    out["forecast"] = fc.reindex(out.index)
    out["stress"] = out["forecast"] > out["threshold"]
    out["valid"] = out["threshold"].notna()
    return out


def _mbb_idx(n: int, block: int, reps: int, rng) -> np.ndarray:
    block = max(1, min(block, n))
    k = int(np.ceil(n / block))
    starts = rng.integers(0, n - block + 1, size=(reps, k))
    return (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(reps, -1)[:, :n]


def stress_did(la, lb, stress, block: int, reps: int = 2000, seed: int = SEED) -> dict:
    """DiD of log(mean QLIKE stress / mean QLIKE normal): TSFM minus benchmark; positive =
    TSFM degrades more in stress. Moving-block bootstrap of the stress and normal windows
    independently (95 % CI)."""
    la, lb, stress = np.asarray(la, float), np.asarray(lb, float), np.asarray(stress, bool)
    sa, sb, na, nb = la[stress], lb[stress], la[~stress], lb[~stress]
    if min(len(sa), len(na)) < 5:
        return {
            "n_stress": len(sa),
            "n_normal": len(na),
            "lr_a": np.nan,
            "lr_b": np.nan,
            "did": np.nan,
            "ci_lo": np.nan,
            "ci_hi": np.nan,
        }
    lr_a, lr_b = np.log(sa.mean() / na.mean()), np.log(sb.mean() / nb.mean())
    rng = np.random.default_rng(seed)
    i_s = _mbb_idx(len(sa), block, reps, rng)
    i_n = _mbb_idx(len(na), block, reps, rng)
    draws = np.log(sa[i_s].mean(1) / na[i_n].mean(1)) - np.log(sb[i_s].mean(1) / nb[i_n].mean(1))
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {
        "n_stress": len(sa),
        "n_normal": len(na),
        "lr_a": lr_a,
        "lr_b": lr_b,
        "did": lr_a - lr_b,
        "ci_lo": lo,
        "ci_hi": hi,
    }


# ----------------------------------------------------------------------------- orchestrator


def _block(n: int, horizon: str, step: float) -> int:
    b = max(2, int(round(n ** (1 / 3))))
    if horizon == "1h":
        b = max(b, math.ceil(24 / step))
    return b


def _frames(bt, live, sample, tsfm, asset, horizon):
    """Rows of one (asset, horizon) for TSFM ``tsfm``: dict BT / clean / hist."""
    b = bt[(bt["asset"] == asset) & (bt["horizon"] == horizon)] if len(bt) else bt
    lv = pd.DataFrame()
    if live is not None and len(live):
        lv = live[(live["asset"] == asset) & (live["horizon"] == horizon)]
    rel = release_date(tsfm)
    sp = samples(b, tsfm, rel) if len(b) else {"BT": b, "PR": b}
    clean = lv if sample == "LV" else sp["PR"]
    return sp["BT"], clean, pd.concat([b, lv], ignore_index=True) if len(lv) else b


def analyze(
    results_dir,
    horizons=("1h", "1d", "1w"),
    assets=("BTC", "ETH", "SOL"),
    sample="PR",
    live_path=None,
    reps: int = 2000,
    seed: int = SEED,
    mcs: bool = True,
) -> dict:
    """Run the pre-registered analysis. ``sample``: PR, LV or BT. Returns a dict of tables:
    main, did (H3), stress (H4), mcs, meta."""
    if sample not in ("PR", "LV", "BT"):
        raise ValueError("sample must be PR, LV or BT")
    horizons, assets = list(horizons), list(assets)
    bt = load_backtests(results_dir, horizons, assets)
    live = None
    if sample == "LV" or live_path:
        live = load_live(live_path or Path("live/scores.csv"))
    src = live if sample == "LV" else bt
    if src is None or not len(src):
        raise FileNotFoundError("no data for the requested sample")
    tsfms = sorted(src.loc[src["family"] == "tsfm-zero-shot", "model"].unique())
    classic = set(src.loc[src["family"].isin(["naive", "econometric"]), "model"].unique())

    main_rows, did_rows, stress_rows, mcs_rows = [], [], [], []
    for h in horizons:
        hh, bench = HORIZON_HOURS[h], benchmark(h)
        pooled_inputs: dict[str, dict] = {}
        for m in tsfms:
            la_by, lb_by, steps = {}, {}, []
            for a in assets:
                btf, clean, hist = _frames(bt, live, sample, m, a, h)
                frame = btf if sample == "BT" else clean
                if not len(frame):
                    continue
                pr = _pair(frame, m, bench)
                if not len(pr):
                    continue
                step = _step_hours(pr.index)
                steps.append(step)
                dm = dm_test(pr["la"], pr["lb"], hh, step)
                tost = tost_equivalence(pr["la"], pr["lb"], reps=reps, seed=seed)
                rob = robustness(pr, hh, step, reps, seed)
                main_rows.append(
                    {
                        "horizon": h,
                        "tsfm": m,
                        "asset": a,
                        "n": len(pr),
                        "qlike_ratio": pr["la"].mean() / pr["lb"].mean(),
                        "dm_stat": dm.stat,
                        "dm_p": dm.p_value,
                        "hac_lag": dm.lag,
                        "tost_lo": tost["ci_lo"],
                        "tost_hi": tost["ci_hi"],
                        "tost_p": tost["p"],
                        "equivalent": tost["equivalent"],
                        **{
                            k: rob[k]
                            for k in (
                                "p_winsor",
                                "p_boot",
                                "p_wilcoxon",
                                "p_patton_b-1",
                                "p_patton_b0",
                                "logrv_mse_ratio",
                            )
                        },
                        "robustness": rob_agreement(dm.p_value, rob),
                        "status": status_label(m, sample),
                    }
                )
                la_by[a], lb_by[a] = pr["la"], pr["lb"]

                if mcs:
                    sub = frame.pivot_table(index="window_start", columns="model", values="qlike")
                    # Benchmarks of the MCS: naive and econometric models only. The implied
                    # model (dvol, missing before 2021-03) and fine-tuned models would change
                    # the paired sample through their coverage.
                    keep = [c for c in sub.columns if c == m or c in classic]
                    p = model_confidence_set(sub[keep], reps=reps, seed=seed)
                    for mod, pv in p.items():
                        mcs_rows.append(
                            {
                                "horizon": h,
                                "asset": a,
                                "tsfm_sample": m,
                                "model": mod,
                                "n": len(sub[keep].dropna()),
                                "mcs_p": pv,
                                "in_set": bool(pv >= 0.10),
                            }
                        )

                if sample != "BT" and h in ("1h", "1d"):
                    did_rows.append(_h3_row(btf, clean, m, bench, a, h, step, sample, reps, seed))
                    stress_rows.append(_h4_row(hist, clean, m, bench, a, h, hh, step, reps, seed))
            if len(la_by) >= 2 and len(la_by) == len(assets):
                pool = pooled_dm(la_by, lb_by, hh, float(np.min(steps)), reps, seed)
                ma, mb = pool_losses(la_by), pool_losses(lb_by)
                tost = tost_equivalence(ma, mb, reps=reps, seed=seed)
                pooled_inputs[m] = {
                    "horizon": h,
                    "tsfm": m,
                    "asset": "pooled",
                    "n": pool["n"],
                    "qlike_ratio": ma.mean() / mb.mean(),
                    "dm_stat": pool["dm"].stat,
                    "dm_p": pool["dm"].p_value,
                    "hac_lag": pool["dm"].lag,
                    "tost_lo": tost["ci_lo"],
                    "tost_hi": tost["ci_hi"],
                    "tost_p": tost["p"],
                    "equivalent": tost["equivalent"],
                    "p_boot": pool["p_boot"],
                    "status": status_label(m, sample),
                }
        main_rows.extend(pooled_inputs.values())

    main = pd.DataFrame(main_rows)
    if len(main):
        main["dm_p_holm"] = np.nan
        main["tost_p_holm"] = np.nan
        # Holm families (amendments A4 and A6): the primary TSFMs and the secondary ones
        # (Moirai-2, TTM) are corrected separately, per horizon, per-asset vs pooled.
        primary = main["tsfm"].str.split("@").str[0].isin(PRIMARY_TSFMS)
        fam = (
            main["horizon"]
            + "|"
            + (main["asset"] == "pooled").astype(str)
            + "|"
            + primary.map({True: "primary", False: "secondary"})
        )
        for idx in main.groupby(fam).groups.values():
            sub = main.loc[idx]
            for col, out in (("dm_p", "dm_p_holm"), ("tost_p", "tost_p_holm")):
                for i, v in holm({i: sub.at[i, col] for i in sub.index}).items():
                    main.at[i, out] = v
        main["equivalent_holm"] = main["tost_p_holm"] < ALPHA
        main["verdict"] = np.where(
            main["equivalent_holm"],
            "equivalent",
            np.where(main["dm_p_holm"] < ALPHA, "differs", "inconclusive"),
        )
        main = main.sort_values(["horizon", "tsfm", "asset"]).reset_index(drop=True)
    main.attrs["sample"] = sample
    return {
        "main": main,
        "did": pd.DataFrame([r for r in did_rows if r]),
        "stress": pd.DataFrame([r for r in stress_rows if r]),
        "mcs": pd.DataFrame(mcs_rows),
        "meta": pd.DataFrame(
            [
                {
                    "sample": sample,
                    "reps": reps,
                    "seed": seed,
                    "assets": ",".join(assets),
                    "horizons": ",".join(horizons),
                }
            ]
        ),
    }


def _h3_row(btf, clean, m, bench, a, h, step, sample, reps, seed):
    try:
        n = min(len(_pair(btf, m, bench)), len(_pair(clean, m, bench)))
        blk = min(_block(n, h, step), n)
        g = gap_did(btf, clean, m, bench, blk, reps, seed)
    except (ValueError, KeyError):
        return None
    row = {
        "horizon": h,
        "tsfm": m,
        "asset": a,
        "clean": sample,
        **{k: g[k] for k in ("n_bt", "n_clean", "rel_bt", "rel_clean", "did", "ci_lo", "ci_hi")},
    }
    se = (g["ci_hi"] - g["ci_lo"]) / (2 * 1.96)
    row["mde"] = (1.96 + 0.8416) * se
    try:
        ws = pd.to_datetime(btf["window_start"], utc=True)
        pa, pb = btf[ws < PLACEBO_SPLIT], btf[ws >= PLACEBO_SPLIT]
        n2 = min(len(_pair(pa, m, bench)), len(_pair(pb, m, bench)))
        pg = gap_did(pa, pb, m, bench, min(_block(n2, h, step), n2), reps, seed)
        row.update(placebo_did=pg["did"], placebo_lo=pg["ci_lo"], placebo_hi=pg["ci_hi"])
        row["placebo_covers_0"] = bool(pg["ci_lo"] <= 0 <= pg["ci_hi"])
    except (ValueError, KeyError):
        pass
    return row


def _h4_row(hist, clean, m, bench, a, h, hh, step, reps, seed):
    pr = _pair(clean, m, bench)
    brows = hist[hist["model"] == bench][["window_start", "forecast", "realized"]]
    if len(pr) < 10 or not len(brows):
        return None
    fl = stress_flags(brows, hh, pr.index)
    ok = fl["valid"].to_numpy()
    pr, st = pr[ok], fl["stress"][ok].astype(bool).to_numpy()
    if len(pr) < 10:
        return None
    blk = _block(max(2, min(st.sum(), (~st).sum())), h, step)
    r = stress_did(pr["la"], pr["lb"], st, blk, reps, seed)
    post = (pr["y"] > np.nanquantile(brows["realized"], 0.9)).to_numpy()  # descriptive only
    wk = (pr.index.day_of_week >= 5) if h in ("1h", "1d") else np.zeros(len(pr), bool)
    row = {"horizon": h, "tsfm": m, "asset": a, **r}
    for name, mask in (("expost", post), ("weekend", wk)):
        if mask.sum() >= 5 and (~mask).sum() >= 5:
            row[f"did_{name}"] = float(
                np.log(pr["la"][mask].mean() / pr["la"][~mask].mean())
                - np.log(pr["lb"][mask].mean() / pr["lb"][~mask].mean())
            )
    return row


# ----------------------------------------------------------------------------- markdown


def _fmt(v) -> str:
    if isinstance(v, (bool, np.bool_)):
        return "yes" if v else "no"
    if isinstance(v, (float, np.floating)):
        return "–" if np.isnan(v) else f"{v:.4g}"
    return "" if v is None else str(v)


def _md_table(df: pd.DataFrame) -> str:
    if df is None or not len(df):
        return "_no data_\n"
    lines = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(_fmt(v) for v in r) + " |")
    return "\n".join(lines) + "\n"


def to_markdown(tables: dict) -> str:
    sample = tables["main"].attrs.get("sample", "?")
    meta = tables["meta"].iloc[0]
    main = tables["main"]
    cols = [
        "horizon",
        "tsfm",
        "asset",
        "n",
        "qlike_ratio",
        "dm_p",
        "dm_p_holm",
        "tost_lo",
        "tost_hi",
        "equivalent",
        "equivalent_holm",
        "verdict",
        "robustness",
        "status",
    ]
    out = [
        f"# VolArena analysis, sample {sample}",
        "",
        f"Pre-registered tests (PREREGISTRATION § 5), reps {meta['reps']}, seed {meta['seed']}. "
        "`qlike_ratio` = mean QLIKE TSFM / benchmark (<1 favours the TSFM). `dm_p` two-sided "
        "DM (HAC, HLN, t(n-1)); `dm_p_holm` Holm within TSFMs x assets per horizon (pooled "
        "rows: within TSFMs). `tost_lo/hi` 90 % bootstrap CI of the log ratio, margin ±0.05; "
        "`equivalent_holm` Holm-adjusted one-sided bootstrap p < 0.05. Power: differences "
        "below the MDE are 'not detectable', not 'no difference'.",
        "",
        "## Main: TSFM vs benchmark (H1 / H1e, per asset and pooled)",
        "",
        _md_table(main[[c for c in cols if c in main.columns]] if len(main) else main),
        "## Robustness (per asset)",
        "",
    ]
    rc = [
        "horizon",
        "tsfm",
        "asset",
        "p_winsor",
        "p_boot",
        "p_wilcoxon",
        "p_patton_b-1",
        "p_patton_b0",
        "logrv_mse_ratio",
    ]
    out.append(_md_table(main[main["asset"] != "pooled"][rc] if len(main) else main))
    out += [
        "## H3 contamination gap (DiD on log QLIKE ratio; placebo inside BT)",
        "",
        _md_table(tables["did"]),
        "## H4 stress (ex ante), TSFM minus benchmark in log(stress/normal) QLIKE",
        "",
        _md_table(tables["stress"]),
        "## Model Confidence Set (10 %, T_max)",
        "",
        _md_table(tables["mcs"]),
    ]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="volarena.analysis")
    ap.add_argument("--dir", default="results/v1")
    ap.add_argument("--sample", default="PR", choices=["PR", "LV", "BT"])
    ap.add_argument("--horizons", nargs="+", default=["1h", "1d", "1w"])
    ap.add_argument("--assets", nargs="+", default=["BTC", "ETH", "SOL"])
    ap.add_argument("--live", default=None, help="live/scores.csv (required for LV)")
    ap.add_argument("--reps", type=int, default=2000)
    ap.add_argument("--no-mcs", action="store_true")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    t = analyze(a.dir, a.horizons, a.assets, a.sample, a.live, a.reps, mcs=not a.no_mcs)
    md = to_markdown(t)
    if a.out:
        Path(a.out).write_text(md)
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
