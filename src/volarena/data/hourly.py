"""1-minute closes -> hourly derived table.

One row per UTC hour (``ts`` = hour start) with:

- ``rv``: realized variance of log prices over the hour, from 5-minute returns,
  subsampled over the 5 possible grid offsets and averaged (docs/PROTOCOL.md 2.2).
- ``rq``: realized quarticity, (M/3) * sum r^4 on the offset-0 grid (for HARQ).
- ``ret``: close-to-close log return of the hour.
- ``n_bars``: number of 1-minute bars actually received in the hour.
- ``valid``: ``n_bars >= MIN_BARS_PER_HOUR``.

Only derived statistics are stored; prices are never written to the repository.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from volarena.config import MIN_BARS_PER_HOUR, SUBSAMPLE_STEP_MIN

COLUMNS = ["rv", "rq", "ret", "n_bars", "valid"]


def hourly_from_minutes(closes: pd.Series) -> pd.DataFrame:
    """Build hourly rows from 1-minute close prices.

    ``closes`` is indexed by the *open time* of each 1-minute bar (UTC). The close of
    bar m is the price at m + 1 min. The price at the start of hour h is the close of
    the bar that opened at h - 1 min, so an hour is computed only if that previous bar
    (or an earlier one, forward-filled) is available. Missing minutes are forward-filled
    (zero return) and counted in ``n_bars``.
    """
    if closes.empty:
        return _empty()
    closes = closes.sort_index()
    closes = closes[~closes.index.duplicated(keep="last")]
    logp = np.log(closes.astype(float))

    first_hour = logp.index[0].floor("h") + pd.Timedelta(hours=1)  # needs prior close
    last_hour = (logp.index[-1] + pd.Timedelta(minutes=1)).floor("h") - pd.Timedelta(hours=1)
    if last_hour < first_hour:
        return _empty()

    # Price at instant t (t on the minute grid) = close of bar opened at t - 1 min.
    grid = pd.date_range(first_hour, last_hour + pd.Timedelta(hours=1), freq="min")
    received = logp.reindex(grid - pd.Timedelta(minutes=1))
    bars = received.notna().to_numpy()
    price = received.ffill().to_numpy()

    n_hours = len(pd.date_range(first_hour, last_hour, freq="h"))
    # Points per hour: 61 instants 0..60, the last shared with the next hour.
    idx = np.arange(n_hours)[:, None] * 60 + np.arange(61)[None, :]
    p = price[idx]  # (n_hours, 61)
    # Bars inside hour h are the closes at instants 1..60.
    n_bars = bars[idx[:, 1:]].sum(axis=1)

    step = SUBSAMPLE_STEP_MIN
    rvs = []
    for k in range(step):
        pts = p[:, k::step]
        r = np.diff(pts, axis=1)
        span = (pts.shape[1] - 1) * step  # minutes covered by this grid
        rvs.append(np.sum(r * r, axis=1) * (60.0 / span))
    rv = np.mean(rvs, axis=0)

    r0 = np.diff(p[:, ::step], axis=1)
    m = r0.shape[1]
    rq = (m / 3.0) * np.sum(r0**4, axis=1)
    ret = p[:, 60] - p[:, 0]

    out = pd.DataFrame(
        {"rv": rv, "rq": rq, "ret": ret, "n_bars": n_bars.astype(int)},
        index=pd.date_range(first_hour, last_hour, freq="h", name="ts"),
    )
    # An hour whose opening price is unknown cannot be computed at all.
    out.loc[np.isnan(p[:, 0]), ["rv", "rq", "ret"]] = np.nan
    out["valid"] = (out["n_bars"] >= MIN_BARS_PER_HOUR) & out["rv"].notna()
    return out


def _empty() -> pd.DataFrame:
    df = pd.DataFrame(columns=COLUMNS)
    df.index = pd.DatetimeIndex([], tz="UTC", name="ts")
    return df


def complete_grid(df: pd.DataFrame) -> pd.DataFrame:
    """Reindex on a gap-free hourly grid; missing hours become invalid NaN rows."""
    if df.empty:
        return df
    grid = pd.date_range(df.index[0], df.index[-1], freq="h", name="ts")
    out = df.reindex(grid)
    out["n_bars"] = out["n_bars"].fillna(0).astype(int)
    out["valid"] = out["valid"].fillna(False).astype(bool)
    return out
