"""Backtest report: mean losses, DM against the pre-registered benchmark, MCS membership.

Reads ``results/bt_<ASSET>_<HORIZON>.csv`` files written by ``volarena backtest`` and
writes a Markdown table per (asset, horizon).
"""

from __future__ import annotations

from pathlib import Path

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
