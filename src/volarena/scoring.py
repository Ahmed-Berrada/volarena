"""Realized targets, losses and forecast-comparison statistics.

- QLIKE (primary) and MSE, both robust to noise in the RV proxy in the sense of
  Patton (2011, J. Econometrics): they rank forecasts as the true variance would.
- Diebold-Mariano with a Newey-West long-run variance and the Harvey-Leybourne-Newbold
  small-sample correction.
- Model Confidence Set (Hansen, Lunde, Nason 2011) from the ``arch`` package.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

from volarena.windows import Window


def realized(hourly: pd.DataFrame, window: Window) -> float | None:
    """Sum of hourly RV over the window, or None (window void) if any hour is invalid or
    not yet available. A void window is excluded for *every* model (paired comparison)."""
    idx = pd.date_range(window.start, window.end, freq="h", inclusive="left")
    rows = hourly.reindex(idx)
    if rows["valid"].isna().any() or not rows["valid"].astype(bool).all():
        return None
    return float(rows["rv"].sum())


def qlike(rv, f):
    """QLIKE normalised to 0 at a perfect forecast: rv/f - log(rv/f) - 1."""
    x = np.asarray(rv, float) / np.asarray(f, float)
    return x - np.log(x) - 1.0


def mse(rv, f):
    return (np.asarray(rv, float) - np.asarray(f, float)) ** 2


LOSSES = {"qlike": qlike, "mse": mse}


@dataclass(frozen=True)
class DmResult:
    mean_diff: float  # mean of L_a - L_b; negative means a is better
    stat: float
    p_value: float
    n: int


def diebold_mariano(la: np.ndarray, lb: np.ndarray, h: int = 1) -> DmResult:
    """Two-sided DM test of equal predictive accuracy, HLN-corrected, Student-t(n-1).

    ``h`` is the forecast horizon in units of the loss series (1 for non-overlapping
    windows). The Newey-West lag is max(h - 1, floor(4 (n/100)^(2/9))).
    """
    d = np.asarray(la, float) - np.asarray(lb, float)
    d = d[~np.isnan(d)]
    n = len(d)
    if n < 10:
        return DmResult(float(np.mean(d)) if n else np.nan, np.nan, np.nan, n)
    lag = max(h - 1, int(np.floor(4 * (n / 100) ** (2 / 9))))
    dc = d - d.mean()
    lrv = dc @ dc / n
    for k in range(1, lag + 1):
        w = 1 - k / (lag + 1)
        lrv += 2 * w * (dc[k:] @ dc[:-k]) / n
    if lrv <= 0:
        return DmResult(float(d.mean()), np.nan, np.nan, n)
    dm = d.mean() / np.sqrt(lrv / n)
    hln = np.sqrt((n + 1 - 2 * h + h * (h - 1) / n) / n)
    stat = dm * hln
    p = 2 * stats.t.sf(abs(stat), df=n - 1)
    return DmResult(float(d.mean()), float(stat), float(p), n)


def model_confidence_set(
    losses: pd.DataFrame,
    size: float = 0.10,
    reps: int = 2000,
    block: int | None = None,
    seed: int = 20261130,
) -> pd.Series:
    """MCS p-values per model (column). Models with p >= size are in the set.
    Rows with any NaN are dropped first so the comparison stays paired."""
    from arch.bootstrap import MCS

    clean = losses.dropna()
    if len(clean) < 20 or clean.shape[1] < 2:
        return pd.Series(np.nan, index=losses.columns, name="mcs_pvalue")
    block = block or max(2, int(round(len(clean) ** (1 / 3))))
    mcs = MCS(
        clean,
        size=size,
        reps=reps,
        block_size=block,
        method="max",
        bootstrap="stationary",
        seed=seed,
    )
    mcs.compute()
    return mcs.pvalues["Pvalue"].reindex(losses.columns).rename("mcs_pvalue")
