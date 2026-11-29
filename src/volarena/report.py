"""Backtest report: mean losses, DM against the pre-registered benchmark, MCS membership.

Reads ``results/bt_<ASSET>_<HORIZON>.csv`` files written by ``volarena backtest`` and
writes a Markdown table per (asset, horizon).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from volarena.scoring import diebold_mariano, model_confidence_set


def benchmark(horizon: str) -> str:
    return "log-har-s@1" if horizon == "1h" else "log-har@1"


def summarize(path: Path, horizon: str) -> pd.DataFrame:
    bt = pd.read_csv(path)
    wide = bt.pivot_table(index="window_start", columns="model", values="qlike").dropna()
    mse = bt.pivot_table(index="window_start", columns="model", values="mse").loc[wide.index]
    bench = benchmark(horizon)
    mcs = model_confidence_set(wide)
    rows = []
    for m in wide.columns:
        dm = diebold_mariano(wide[m], wide[bench]) if m != bench else None
        rows.append(
            {
                "model": m,
                "qlike": wide[m].mean(),
                "rel_to_bench": wide[m].mean() / wide[bench].mean(),
                "mse": mse[m].mean(),
                "dm_p": dm.p_value if dm else float("nan"),
                "mcs_p": mcs[m],
            }
        )
    out = pd.DataFrame(rows).sort_values("qlike").reset_index(drop=True)
    out.attrs["n"] = len(wide)
    return out


def to_markdown(results: dict[tuple[str, str], pd.DataFrame]) -> str:
    lines = [
        "# Backtest results (BT sample, live information rule)",
        "",
        "Lower QLIKE is better. `rel` = QLIKE / benchmark QLIKE. `DM p` = two-sided "
        "Diebold-Mariano p-value against the pre-registered benchmark (log-har-s at 1h, "
        "log-har at 1d and 1w). `MCS p` >= 0.10 means the model is in the 90 % Model "
        "Confidence Set.",
        "",
    ]
    for (asset, horizon), df in sorted(results.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        lines += [
            f"## {asset} · {horizon} ({df.attrs['n']} windows)",
            "",
            "| Model | QLIKE | rel | MSE | DM p | MCS p |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for _, r in df.iterrows():
            dm = "bench" if pd.isna(r["dm_p"]) else f"{r['dm_p']:.3f}"
            lines.append(
                f"| {r['model']} | {r['qlike']:.4f} | {r['rel_to_bench']:.3f} | "
                f"{r['mse']:.3e} | {dm} | {r['mcs_p']:.3f} |"
            )
        lines.append("")
    return "\n".join(lines)


def _paired(df: pd.DataFrame, model: str, bench: str) -> pd.DataFrame:
    w = df.pivot_table(index="window_start", columns="model", values="qlike")
    return w[[model, bench]].dropna()


def gap_did(
    bt: pd.DataFrame,
    clean: pd.DataFrame,
    model: str,
    bench: str,
    block: int,
    reps: int = 2000,
    seed: int = 20261130,
) -> dict:
    """H3 statistic: (model_clean - model_bt) - (bench_clean - bench_bt), mean QLIKE.

    Positive = the model loses more accuracy than the benchmark when moving from the
    backtest to a clean sample. 95 % CI from a moving-block bootstrap applied to each
    sample independently (the two samples do not overlap in time)."""
    a, b = _paired(bt, model, bench), _paired(clean, model, bench)
    da = (a[model] - a[bench]).to_numpy()
    db = (b[model] - b[bench]).to_numpy()
    stat = db.mean() - da.mean()
    rng = np.random.default_rng(seed)

    def boot(x: np.ndarray) -> np.ndarray:
        n = len(x)
        k = int(np.ceil(n / block))
        starts = rng.integers(0, n - block + 1, size=(reps, k))
        idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(reps, -1)[:, :n]
        return x[idx].mean(axis=1)

    draws = boot(db) - boot(da)
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {
        "model": model,
        "bench": bench,
        "n_bt": len(da),
        "n_clean": len(db),
        "rel_bt": a[model].mean() / a[bench].mean(),
        "rel_clean": b[model].mean() / b[bench].mean(),
        "did": stat,
        "ci_lo": lo,
        "ci_hi": hi,
    }
