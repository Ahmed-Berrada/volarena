"""Implied-volatility benchmark (ADR-014): Deribit DVOL, BTC and ETH only.

F = (DVOL / 100)^2 * H / 8760: annualised % -> variance over H hours (365-day year, 24/7).

DVOL is not in the hourly RV frame, so the model reads it from the store
(``data/dvol/<CUR>/<YYYY-MM>.csv`` under VOLARENA_ROOT) through ``load_dvol``. Which asset to
use is read from ``hist.attrs["asset"]`` (set with ``tag``) or the constructor ``asset``.

Information rule: the cutoff is ``hist.index[-1] + 1 h`` (= S - 1 h). An hourly row ``ts`` is
known at ``ts + 1 h``, so only rows with ``ts + 1 h <= cutoff`` are used. ``predict`` raises if
the last usable print is more than STALE_MAX_HOURS older than the cutoff.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from volarena.config import STALE_MAX_HOURS
from volarena.data import deribit
from volarena.models.base import Model
from volarena.windows import Horizon

HOUR = pd.Timedelta(hours=1)
HOURS_PER_YEAR = 8760
SUPPORTED = ("BTC", "ETH")

_cache: dict = {}


def load_dvol(currency: str, root=None) -> pd.DataFrame:
    """DVOL hourly table from the store; cached, reloaded when the files change."""
    d = deribit.currency_dir(currency, root)
    sig = tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(d.glob("*.csv")))
    key = (currency, str(d))
    hit = _cache.get(key)
    if hit is None or hit[0] != sig:
        _cache[key] = (sig, deribit.load(currency, root))
    return _cache[key][1]


def tag(hist: pd.DataFrame, asset: str) -> pd.DataFrame:
    hist.attrs["asset"] = asset
    return hist


def implied_variance(dvol_pct, hours: int):
    return (np.asarray(dvol_pct, dtype=float) / 100.0) ** 2 * hours / HOURS_PER_YEAR


def last_print(table: pd.DataFrame, cutoff: pd.Timestamp) -> tuple[pd.Timestamp, float]:
    """Last DVOL row known at ``cutoff`` (row ``ts`` is known at ``ts + 1 h``) and when it was
    known. Raises if nothing is known or the print is older than STALE_MAX_HOURS."""
    known = table.loc[: cutoff - HOUR, "dvol"].dropna()
    if known.empty:
        raise ValueError(f"no DVOL print known at {cutoff}")
    known_at = known.index[-1] + HOUR
    age = (cutoff - known_at) / HOUR
    if age > STALE_MAX_HOURS:
        raise ValueError(f"DVOL stale: last print at {known_at}, cutoff {cutoff} ({age:.0f} h)")
    return known_at, float(known.iloc[-1])


class Dvol(Model):
    name = "dvol"
    family = "implied"
    version = "1"
    horizons = (Horizon.H1, Horizon.D1, Horizon.W1)
    assets = ("BTC", "ETH")  # Deribit publishes DVOL for these two only

    def __init__(self, asset: str | None = None, root=None):
        self.asset = asset
        self.root = root

    def predict(self, hist: pd.DataFrame, state, horizon: Horizon) -> float:
        asset = self.asset or hist.attrs.get("asset")
        if asset is None:
            raise ValueError("dvol needs the asset: hist.attrs['asset'] or Dvol(asset=...)")
        if asset not in SUPPORTED:
            raise NotImplementedError(f"no DVOL for {asset}")
        cutoff = hist.index[-1] + HOUR
        _, value = last_print(load_dvol(asset, self.root), cutoff)
        return float(implied_variance(value, horizon.hours))


def vrp_sign_hit(df: pd.DataFrame, forecast: str = "forecast", realized: str = "realized") -> float:
    """Share of windows where the DVOL-implied variance exceeds the realized one (positive
    volatility risk premium). ``df`` has one row per window; NaN rows are ignored."""
    d = df[[forecast, realized]].dropna()
    return float((d[forecast] > d[realized]).mean()) if len(d) else float("nan")
