"""Binance spot 1-minute bars: public archive (history) and public market-data API (live).

Archive: https://data.binance.vision (monthly and daily zip files). From 2025-01-01 the
spot archive switched its timestamps from milliseconds to microseconds; ``_to_utc`` handles
both. Live: ``data-api.binance.vision``, the market-data-only endpoint (no key needed).
"""

from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path

import pandas as pd
import requests

from volarena.config import BINANCE_API, BINANCE_ARCHIVE, RAW_DIR

TIMEOUT = 30
UA = {"User-Agent": "volarena-research-benchmark"}


class SourceUnavailable(RuntimeError):
    """The data source refused the request (for example a geo-block, HTTP 451/403)."""


def _to_utc(open_time: pd.Series) -> pd.DatetimeIndex:
    t = open_time.astype("int64")
    unit = "us" if t.iloc[0] > 10**14 else "ms"
    return pd.DatetimeIndex(pd.to_datetime(t, unit=unit, utc=True))


def _parse_csv(raw: bytes) -> pd.Series:
    df = pd.read_csv(io.BytesIO(raw), header=None, usecols=[0, 4])
    if not str(df.iloc[0, 0]).isdigit():  # some archives carry a header line
        df = df.iloc[1:]
    return pd.Series(df[4].astype(float).to_numpy(), index=_to_utc(df[0]), name="close")


def _get(url: str, **params) -> requests.Response:
    for attempt in range(4):
        try:
            r = requests.get(url, params=params or None, timeout=TIMEOUT, headers=UA)
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2**attempt)
            continue
        if r.status_code in (403, 451):
            raise SourceUnavailable(f"{url} answered HTTP {r.status_code}: {r.text[:200]}")
        if (r.status_code == 429 or r.status_code >= 500) and attempt < 3:
            time.sleep(2**attempt * 5)
            continue
        return r
    r.raise_for_status()
    return r


def archive_month(symbol: str, month: str, raw_dir: Path = RAW_DIR) -> pd.Series | None:
    """Closes for one month (``YYYY-MM``) from the archive, cached under ``raw_dir``.
    Returns None if the archive has no file for that month."""
    return _archive("monthly", symbol, month, raw_dir)


def archive_day(symbol: str, day: str, raw_dir: Path = RAW_DIR) -> pd.Series | None:
    return _archive("daily", symbol, day, raw_dir)


def _archive(kind: str, symbol: str, period: str, raw_dir: Path) -> pd.Series | None:
    name = f"{symbol}-1m-{period}.zip"
    cache = raw_dir / symbol / kind / name
    if not cache.exists():
        r = _get(f"{BINANCE_ARCHIVE}/{kind}/klines/{symbol}/1m/{name}")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(r.content)
    with zipfile.ZipFile(cache) as z:
        return _parse_csv(z.read(z.namelist()[0]))


def recent(symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """Closes of the 1-minute bars that opened in [start, end), from the live API.
    Only *closed* bars are returned (a bar is closed once its close time has passed)."""
    now_ms = int(time.time() * 1000)
    out: list[pd.Series] = []
    cursor = int(start.timestamp() * 1000)
    end_ms = int(end.timestamp() * 1000)
    while cursor < end_ms:
        r = _get(
            f"{BINANCE_API}/klines",
            symbol=symbol,
            interval="1m",
            startTime=cursor,
            endTime=end_ms - 1,
            limit=1000,
        )
        r.raise_for_status()
        rows = [k for k in r.json() if int(k[6]) < now_ms]  # k[6] = close time
        if not rows:
            break
        s = pd.Series(
            [float(k[4]) for k in rows],
            index=_to_utc(pd.Series([int(k[0]) for k in rows])),
            name="close",
        )
        out.append(s)
        cursor = int(rows[-1][0]) + 60_000
        if len(rows) < 1000:
            break
    if not out:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"), name="close")
    s = pd.concat(out)
    return s[~s.index.duplicated(keep="last")].sort_index()
