"""Descriptive robustness for results-v1 (not a pre-registered test).

1. Common windows: every zero-shot TSFM against the benchmark on the SAME windows, from the
   latest release date among the TSFMs present to the live start. Per-model PR samples
   start at different dates, so their ratios are not comparable across models.
2. Tail sensitivity: how much the mean QLIKE ratio moves when the single worst window (or
   the worst 1 %) of the loss differential is removed, with the date of the worst window.

    uv run python scripts/common_windows.py results/v1 > common.md
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

BENCH = {"1h": "log-har-s@1", "1d": "log-har@1", "1w": "log-har@1"}
RELEASE = {
    "chronos-2": "2025-10-30",
    "timesfm-2.5": "2025-10-01",
    "tirex": "2025-05-26",
    "moirai-2": "2025-11-04",
    "ttm": "2024-10-08",
}
LIVE_START = "2026-11-29"  # = volarena.analysis.LIVE_START


def load(d: Path, asset: str, h: str) -> pd.DataFrame:
    parts = [
        pd.read_csv(f)
        for f in (d / f"bt_{asset}_{h}.csv", d / "bt_tsfm" / f"bt_{asset}_{h}.csv")
        if f.exists()
    ]
    df = pd.concat(parts).drop_duplicates(["window_start", "model"])
    return df.pivot_table(index="window_start", columns="model", values="qlike")


def main(root: str) -> None:
    d = Path(root)
    print("## Common-window comparison (descriptive)\n")
    print(
        "Every zero-shot TSFM present, from the latest of their release dates to the live start, "
        "on windows where all of them and the benchmark have a score. `ratio` = mean QLIKE "
        "TSFM / benchmark; `median diff` = median of the per-window loss difference (negative "
        "favours the TSFM); `share better` = share of windows where the TSFM loses less.\n"
    )
    print("| horizon | asset | from | n | model | ratio | median diff | share better |")
    print("|---|---|---|---|---|---:|---:|---:|")
    tail_rows = []
    for h in ("1h", "1d", "1w"):
        for a in ("BTC", "ETH", "SOL"):
            try:
                q = load(d, a, h)
            except (FileNotFoundError, ValueError):
                continue
            tsfms = [c for c in q.columns if c.split("@")[0] in RELEASE]
            if not tsfms or BENCH[h] not in q:
                continue
            start = max(RELEASE[c.split("@")[0]] for c in tsfms)
            sub = q.loc[(q.index >= start) & (q.index < LIVE_START), tsfms + [BENCH[h]]].dropna()
            if h == "1h" and "log-har@1" in q:
                # The non-seasonal benchmark on the same windows (shortcut 1 of the paper).
                ns = q.loc[sub.index, "log-har@1"]
                diff = ns - sub[BENCH[h]]
                print(
                    f"| {h} | {a} | {start} | {len(sub)} | log-har@1 (no seasonality) | "
                    f"{ns.mean() / sub[BENCH[h]].mean():.3f} | {diff.median():+.4f} | "
                    f"{(diff < 0).mean():.2f} |"
                )
                for m in sorted(tsfms):
                    print(
                        f"| {h} | {a} | {start} | {len(sub)} | {m} vs log-har@1 | "
                        f"{sub[m].mean() / ns.mean():.3f} | {(sub[m] - ns).median():+.4f} | "
                        f"{(sub[m] < ns).mean():.2f} |"
                    )
            for m in sorted(tsfms):
                diff = sub[m] - sub[BENCH[h]]
                print(
                    f"| {h} | {a} | {start} | {len(sub)} | {m} | "
                    f"{sub[m].mean() / sub[BENCH[h]].mean():.3f} | {diff.median():+.4f} | "
                    f"{(diff < 0).mean():.2f} |"
                )
                # Tail sensitivity on the model's own PR sample (the pre-registered one).
                own = q.loc[
                    (q.index >= RELEASE[m.split("@")[0]]) & (q.index < LIVE_START), [m, BENCH[h]]
                ].dropna()
                od = own[m] - own[BENCH[h]]
                if len(od) < 20:
                    continue
                order = od.abs().sort_values(ascending=False).index
                k = max(1, int(round(0.01 * len(od))))

                def ratio(x: pd.DataFrame, m: str = m, h: str = h) -> float:
                    return x[m].mean() / x[BENCH[h]].mean()

                tail_rows.append(
                    (
                        h,
                        a,
                        m,
                        len(od),
                        ratio(own),
                        ratio(own.drop(order[:1])),
                        ratio(own.drop(order[:k])),
                        order[0][:16],
                        od[order[0]],
                    )
                )
    print("\n## Tail sensitivity of the pre-registered PR ratios (descriptive)\n")
    print(
        "Mean QLIKE ratio on each model's own PR sample, then without its single most extreme "
        "window and without the top 1 % (by |loss difference|). QLIKE = RV/F − log(RV/F) − 1 "
        "explodes when RV is many times F, so one crash hour can decide a ranking.\n"
    )
    print(
        "| horizon | asset | model | n | ratio | w/o worst window | w/o top 1 % | worst window "
        "(UTC) | its loss diff |"
    )
    print("|---|---|---|---:|---:|---:|---:|---|---:|")
    for h, a, m, n, r0, r1, rk, w, v in tail_rows:
        print(f"| {h} | {a} | {m} | {n} | {r0:.3f} | {r1:.3f} | {rk:.3f} | {w} | {v:+.1f} |")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "results/v1")
