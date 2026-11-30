"""Robustness of the results to the RV estimator (ADR-003, robustness target `rv1`).

The primary target is a subsampled 5-minute RV (12 returns per hour). This script rebuilds
the hourly target from 1-minute returns (60 per hour, sum of squares), re-scores the SAME
frozen backtest forecasts against it, and reports the common-window QLIKE ratios at 1h and
1d next to the primary ones. No forecast is recomputed.

    VOLARENA_RAW_DIR=/srv/backups/volarena/raw uv run python scripts/rv1_robustness.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from volarena.data import binance

ASSETS = {"BTC": "BTCUSDT", "ETH": "ETHUSDT", "SOL": "SOLUSDT"}
BENCH = {"1h": "log-har-s@1", "1d": "log-har@1"}
TSFMS = ("chronos-2@1", "timesfm-2.5@1", "tirex@1", "moirai-2@1", "ttm@1")
START, END = "2025-11-04", "2026-11-29"  # common window of results-v1
CACHE = Path("results/rv1")


def hourly_rv1(asset: str) -> pd.Series:
    """Hourly sum of squared 1-minute log returns (price at t = close of bar t - 1 min)."""
    path = CACHE / f"{asset}.parquet"
    if path.exists():
        return pd.read_parquet(path)["rv1"]
    parts = []
    for m in pd.period_range("2025-10", "2026-10", freq="M"):
        s = binance.archive_month(ASSETS[asset], str(m))
        if s is not None:
            parts.append(s)
    day = pd.Timestamp("2026-11-01")
    while day <= pd.Timestamp("2026-11-28"):
        s = binance.archive_day(ASSETS[asset], day.strftime("%Y-%m-%d"))
        if s is not None:
            parts.append(s)
        day += pd.Timedelta(days=1)
    closes = pd.concat(parts).sort_index()
    closes = closes[~closes.index.duplicated(keep="last")]
    grid = pd.date_range(closes.index[0], closes.index[-1], freq="min")
    logp = np.log(closes.reindex(grid).ffill())
    r = logp.diff()
    # the return of bar t (close_t - close_{t-1}) belongs to the hour containing t + 1 min
    r.index = r.index + pd.Timedelta(minutes=1)
    rv1 = (r**2).groupby(r.index.floor("h")).sum(min_count=55).rename("rv1")
    CACHE.mkdir(parents=True, exist_ok=True)
    rv1.to_frame().to_parquet(path)
    return rv1


def main(root: str = "results/v1") -> None:
    d = Path(root)
    print("## Robustness to the RV estimator: 1-minute RV target (descriptive)\n")
    print(
        f"Same frozen forecasts, re-scored against RV from 1-minute returns. Common window "
        f"{START} to {END}. `ratio` = mean QLIKE TSFM / benchmark; `ratio rv1` = the same "
        "against the 1-minute target. `share better` is against the 1-minute target.\n"
    )
    print(
        "| horizon | asset | model | n | ratio (5-min target) | ratio (1-min target) | "
        "share better (1-min) |"
    )
    print("|---|---|---|---:|---:|---:|---:|")
    for a in ASSETS:
        rv1 = hourly_rv1(a)
        for h, hours in (("1h", 1), ("1d", 24)):
            parts = [
                pd.read_csv(f)
                for f in (d / f"bt_{a}_{h}.csv", d / "bt_tsfm" / f"bt_{a}_{h}.csv")
                if f.exists()
            ]
            df = pd.concat(parts).drop_duplicates(["window_start", "model"])
            df["window_start"] = pd.to_datetime(df["window_start"], utc=True)
            df = df[(df["window_start"] >= START) & (df["window_start"] < END)]
            f = df.pivot_table(index="window_start", columns="model", values="forecast")
            q = df.pivot_table(index="window_start", columns="model", values="qlike")
            cols = [c for c in TSFMS if c in f] + [BENCH[h]]
            f, q = f[cols].dropna(), q[cols].dropna()
            idx = f.index.intersection(q.index)
            target = pd.Series(
                [
                    rv1.reindex(pd.date_range(s, periods=hours, freq="h")).sum(min_count=hours)
                    for s in idx
                ],
                index=idx,
            )
            ok = target.notna() & (target > 0)
            f, q, target = f.loc[ok], q.loc[ok], target[ok]
            ratio = target.to_numpy()[:, None] / f.to_numpy()
            q1 = pd.DataFrame(ratio - np.log(ratio) - 1, index=f.index, columns=f.columns)
            for m in cols[:-1]:
                print(
                    f"| {h} | {a} | {m} | {len(f)} | {q[m].mean() / q[BENCH[h]].mean():.3f} | "
                    f"{q1[m].mean() / q1[BENCH[h]].mean():.3f} | "
                    f"{(q1[m] < q1[BENCH[h]]).mean():.2f} |"
                )


if __name__ == "__main__":
    main(*sys.argv[1:])
