"""Deribit DVOL index (30-day implied volatility, annualised %), public REST API.

Endpoint: ``public/get_volatility_index_data`` (no key). Response ``result.data`` is a list of
``[open_time_ms, open, high, low, close]`` candles, newest page first: a request returns the
last <= 1000 candles ending at ``end_timestamp``; ``result.continuation`` is the ``end_timestamp``
for the next older page, or null at the start of history.

Hourly table: ``ts`` = hour start (UTC); ``dvol`` = the close of that hour's candle, i.e. the
last print at or before the END of the hour, known at ``ts + 1 h``. Stored one CSV per currency
and month under ``data/dvol/<CUR>/<YYYY-MM>.csv``.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pandas as pd
import requests

TIMEOUT = 30
UA = {"User-Agent": "volarena-research-benchmark"}
API = "https://www.deribit.com/api/v2/public/get_volatility_index_data"
CURRENCIES = ("BTC", "ETH")
RESOLUTION = 3600
PAGE = 1000
HOUR_MS = 3_600_000
# The DVOL series is never published (Deribit terms unverified, ADR-014): the live job points
# VOLARENA_DVOL_DIR at a temporary directory; locally it defaults to <root>/data/dvol.
DVOL_ROOT = Path(
    os.environ.get(
        "VOLARENA_DVOL_DIR",
        Path(os.environ.get("VOLARENA_ROOT", Path(__file__).resolve().parents[3]))
        / "data"
        / "dvol",
    )
)


class DeribitError(RuntimeError):
    pass


def _ms(t) -> int:
    t = pd.Timestamp(t)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    return int(t.timestamp() * 1000)


def _get(**params) -> dict:
    """GET with retries (4 attempts, backoff), like binance._get. Returns ``result``."""
    last: Exception | None = None
    for attempt in range(4):
        try:
            r = requests.get(API, params=params, timeout=TIMEOUT, headers=UA)
            if r.status_code == 429 or r.status_code >= 500:
                raise DeribitError(f"HTTP {r.status_code}")
            body = r.json()
            if "result" not in body:
                raise DeribitError(f"no result: {str(body)[:200]}")
            return body["result"]
        except (requests.RequestException, ValueError, DeribitError) as exc:
            last = exc
            if attempt < 3:
                time.sleep(2**attempt * 2)
    raise DeribitError(f"Deribit request failed: {last!r}")


def parse(result: dict) -> pd.DataFrame:
    """``result`` of one response -> frame indexed by hour start (UTC) with column ``dvol``
    (candle close)."""
    data = result.get("data") or []
    if not data:
        return pd.DataFrame(
            {"dvol": pd.Series(dtype=float)}, index=pd.DatetimeIndex([], tz="UTC", name="ts")
        )
    idx = pd.DatetimeIndex(pd.to_datetime([row[0] for row in data], unit="ms", utc=True), name="ts")
    df = pd.DataFrame({"dvol": [float(row[4]) for row in data]}, index=idx)
    return df[~df.index.duplicated(keep="last")].sort_index()


def hourly_table(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise to the hourly table: floor to the hour, keep the last print of each hour,
    drop non-finite and non-positive values."""
    out = df[["dvol"]].copy()
    out.index = pd.DatetimeIndex(out.index).floor("h")
    out.index.name = "ts"
    out = out[~out.index.duplicated(keep="last")].sort_index()
    return out[out["dvol"].notna() & (out["dvol"] > 0)]


def backfill(currency: str, start, end) -> pd.DataFrame:
    """Hourly DVOL for hours starting in [start, end], paging backwards via ``continuation``."""
    if currency not in CURRENCIES:
        raise ValueError(f"no DVOL for {currency}")
    lo, hi = _ms(start), _ms(end)
    frames, cursor = [], hi
    while cursor >= lo:
        res = _get(
            currency=currency, resolution=RESOLUTION, start_timestamp=lo, end_timestamp=cursor
        )
        frames.append(parse(res))
        nxt = res.get("continuation")
        if not nxt or int(nxt) >= cursor:
            break
        cursor = int(nxt)
        time.sleep(0.2)
    if not frames:
        return parse({})
    df = hourly_table(pd.concat(frames))
    df = df[df.index + pd.Timedelta(hours=1) <= pd.Timestamp.now(tz="UTC")]  # drop running hour
    return df.loc[pd.Timestamp(lo, unit="ms", tz="UTC") : pd.Timestamp(hi, unit="ms", tz="UTC")]


def recent(currency: str, hours: int = 72, now=None) -> pd.DataFrame:
    """Last ``hours`` COMPLETE hours (the running hour's candle is not final and is dropped)."""
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    end = now.floor("h") - pd.Timedelta(hours=1)  # last complete hour's start
    return backfill(currency, end - pd.Timedelta(hours=hours - 1), end)


# --- store ---------------------------------------------------------------------------------


def currency_dir(currency: str, root: Path | None = None) -> Path:
    return (DVOL_ROOT if root is None else Path(root)) / currency


def _read(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["ts"], index_col="ts")
    df.index = pd.DatetimeIndex(df.index, tz="UTC") if df.index.tz is None else df.index
    return df[["dvol"]].astype(float)


def load(currency: str, root: Path | None = None) -> pd.DataFrame:
    files = sorted(currency_dir(currency, root).glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"no DVOL data for {currency} under {currency_dir(currency, root)}")
    df = pd.concat([_read(f) for f in files]).sort_index()
    return df[~df.index.duplicated(keep="last")]


def upsert(currency: str, rows: pd.DataFrame, root: Path | None = None) -> int:
    """Merge ``rows`` into the monthly files (new values win). Returns rows written."""
    if rows.empty:
        return 0
    d = currency_dir(currency, root)
    d.mkdir(parents=True, exist_ok=True)
    written = 0
    for month, part in rows.groupby(rows.index.strftime("%Y-%m")):
        path = d / f"{month}.csv"
        merged = pd.concat([_read(path), part[["dvol"]]]) if path.exists() else part[["dvol"]]
        merged = merged[~merged.index.duplicated(keep="last")].sort_index()
        out = merged.copy()
        out.index = out.index.strftime("%Y-%m-%dT%H:%M:%SZ")
        out.index.name = "ts"
        out.to_csv(path, float_format="%.4f", lineterminator="\n")
        written += len(part)
    return written
