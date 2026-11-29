"""Hourly table storage: one CSV per asset and month, ``data/hourly/<ASSET>/<YYYY-MM>.csv``.

CSV (not Parquet) on purpose: the live job appends a few rows every hour, and text files
keep each git commit to a small diff instead of rewriting a binary blob.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from volarena.config import DATA_DIR
from volarena.data.hourly import COLUMNS, complete_grid


def asset_dir(asset: str, root: Path = DATA_DIR) -> Path:
    return root / asset


def load(asset: str, root: Path = DATA_DIR, complete: bool = True) -> pd.DataFrame:
    files = sorted(asset_dir(asset, root).glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"no hourly data for {asset} under {asset_dir(asset, root)}")
    df = pd.concat([_read(f) for f in files]).sort_index()
    df = df[~df.index.duplicated(keep="last")]
    return complete_grid(df) if complete else df


def _read(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["ts"], index_col="ts")
    df.index = pd.DatetimeIndex(df.index, tz="UTC") if df.index.tz is None else df.index
    df["valid"] = df["valid"].astype(bool)
    return df[COLUMNS]


def upsert(asset: str, rows: pd.DataFrame, root: Path = DATA_DIR, force: bool = False) -> int:
    """Merge ``rows`` into the monthly files. Existing hours are overwritten only if the
    new row has more bars (a late fill) or turns an invalid hour valid, never with a worse
    one, unless ``force`` (archive reconciliation, which is authoritative). Returns rows
    written."""
    if rows.empty:
        return 0
    d = asset_dir(asset, root)
    d.mkdir(parents=True, exist_ok=True)
    written = 0
    for month, part in rows.groupby(rows.index.strftime("%Y-%m")):
        path = d / f"{month}.csv"
        if path.exists():
            old = _read(path)
            keep_new = part.index.difference(old.index)
            better = [
                t
                for t in part.index.intersection(old.index)
                if force
                or part.at[t, "n_bars"] > old.at[t, "n_bars"]
                or (bool(part.at[t, "valid"]) and not bool(old.at[t, "valid"]))
            ]
            merged = pd.concat([old.drop(index=better), part.loc[keep_new.union(better)]])
            written += len(keep_new) + len(better)
        else:
            merged = part
            written += len(part)
        _write(merged.sort_index(), path)
    return written


def _write(df: pd.DataFrame, path: Path) -> None:
    out = df[COLUMNS].copy()
    out.index = out.index.strftime("%Y-%m-%dT%H:%M:%SZ")
    out.index.name = "ts"
    out.to_csv(path, float_format="%.10e", lineterminator="\n")
