"""Model interface and shared feature helpers.

Conventions (docs/PROTOCOL.md section 4):

- ``hist`` is the information set: a gap-free hourly frame (see ``data.hourly``) whose
  last row is ``windows.last_info_row(S)``. Invalid hours have NaN ``rv``.
- A forecast is the *total* variance of log returns over the window [S, S + H hours),
  i.e. the expected sum of the hourly ``rv`` values in the window.
- The window opens INFO_LAG_HOURS + 1 rows after the last row of ``hist``: with the
  frozen lag of 1 h, the last row is S - 2h, the gap hour is S - 1h, the window starts at S.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import numpy as np
import pandas as pd

from volarena.config import INFO_LAG_HOURS
from volarena.windows import Horizon

GAP = INFO_LAG_HOURS  # rows between the last information row and the window start, minus 1


class Model(ABC):
    """A forecasting model. ``fit`` may be expensive; ``predict`` must be cheap enough to be
    called at every backtest origin with the state returned by the last ``fit``."""

    name: str
    family: str  # naive | econometric | ml | tsfm-zero-shot | tsfm-finetuned
    version: str = "1"
    horizons: tuple[Horizon, ...] = (Horizon.H1, Horizon.D1, Horizon.W1)

    def fit(self, hist: pd.DataFrame, horizon: Horizon) -> Any:  # noqa: B027 - optional hook
        return None

    @abstractmethod
    def predict(self, hist: pd.DataFrame, state: Any, horizon: Horizon) -> float:
        """Total variance forecast for the window following ``hist``."""

    @property
    def id(self) -> str:
        return f"{self.name}@{self.version}"


# --- rolling helpers ----------------------------------------------------------------------


class Rolling:
    """O(1) NaN-aware rolling means over an hourly series, by absolute row index."""

    def __init__(self, x: np.ndarray):
        ok = ~np.isnan(x)
        self._s = np.concatenate([[0.0], np.cumsum(np.where(ok, x, 0.0))])
        self._c = np.concatenate([[0], np.cumsum(ok)])

    def mean(self, end: np.ndarray, k: int, min_frac: float = 0.8) -> np.ndarray:
        """Mean of x[end - k : end] (end exclusive), NaN if coverage < min_frac or end < k."""
        end = np.asarray(end)
        lo = end - k
        valid = lo >= 0
        lo_c = np.clip(lo, 0, None)
        s = self._s[end] - self._s[lo_c]
        c = self._c[end] - self._c[lo_c]
        with np.errstate(invalid="ignore", divide="ignore"):
            m = s / c
        return np.where(valid & (c >= min_frac * k), m, np.nan)

    def full_mean(self, start: np.ndarray, k: int) -> np.ndarray:
        """Mean of x[start : start + k], NaN unless every value is present (targets)."""
        start = np.asarray(start)
        end = start + k
        n = len(self._s) - 1
        valid = end <= n
        end_c = np.clip(end, None, n)
        s = self._s[end_c] - self._s[start]
        c = self._c[end_c] - self._c[start]
        with np.errstate(invalid="ignore", divide="ignore"):
            m = s / c
        return np.where(valid & (c == k), m, np.nan)


def origin_features(
    rv: np.ndarray, origins: np.ndarray, lags: tuple[int, ...], rq: np.ndarray | None = None
) -> np.ndarray:
    """Per-hour-average RV over the last k hours of the information set, for each origin.

    ``origins`` are row indices of window starts S in the full series. The information set
    for origin i ends at row i - GAP - 1 (inclusive), so the slice is rv[i-GAP-k : i-GAP].
    Columns: one per lag; if ``rq`` is given, one extra column sqrt(mean rq over lags[0]).
    """
    r = Rolling(rv)
    end = origins - GAP
    cols = [r.mean(end, k) for k in lags]
    if rq is not None:
        cols.append(np.sqrt(Rolling(rq).mean(end, lags[0])))
    return np.column_stack(cols)


def training_origins(n: int, horizon: Horizon, max_lag: int, max_samples: int) -> np.ndarray:
    """Origins whose features and full target window both lie inside a history of n rows.

    For a fit on ``hist`` (n rows, all information), the target window [i, i + H) must end
    at or before row n - 1: no target ever reaches beyond the information set.
    """
    h = horizon.hours
    hi = n - h  # last origin with its window inside the history
    lo = max(max_lag + GAP, hi - max_samples + 1)
    if hi < lo:
        return np.array([], dtype=int)
    return np.arange(lo, hi + 1)


def forecast_origin(hist: pd.DataFrame) -> int:
    """Row index the window start S would have if ``hist`` were extended past its end."""
    return len(hist) + GAP


def rv_array(hist: pd.DataFrame, col: str = "rv") -> np.ndarray:
    x = hist[col].to_numpy(dtype=float).copy()
    x[~hist["valid"].to_numpy(dtype=bool)] = np.nan
    return x
