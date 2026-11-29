"""Naive and econometric baselines: RW, EWMA, HAR, Log-HAR, Log-HAR-S, HARQ, GARCH, GJR.

Every specification here is frozen by docs/PREREGISTRATION.md (section "Models").
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd

from volarena.models.base import (
    Model,
    Rolling,
    forecast_origin,
    origin_features,
    rv_array,
    training_origins,
)
from volarena.windows import Horizon

TRAIN_HOURS = 2 * 365 * 24  # rolling estimation sample: the last 2 years of origins


def _har_lags(h: Horizon) -> tuple[int, ...]:
    # Hours. H1 adds the last hour; D1/W1 use Corsi's day / week / month (crypto: 24/168/720).
    return (1, 24, 168, 720) if h is Horizon.H1 else (24, 168, 720)


def _fallback(rv: np.ndarray, h: Horizon) -> float:
    """Insanity filter target: the mean hourly RV of the last 30 days, times H."""
    m = Rolling(rv).mean(np.array([len(rv)]), 720, min_frac=0.5)[0]
    return float(m * h.hours)


# --- naive ---------------------------------------------------------------------------------


class RandomWalk(Model):
    """Tomorrow looks like today: the mean hourly RV over the last H hours, times H."""

    name, family = "rw", "naive"

    def predict(self, hist, state, horizon):
        rv = rv_array(hist)
        return float(Rolling(rv).mean(np.array([len(rv)]), horizon.hours, 0.5)[0] * horizon.hours)


class Ewma(Model):
    """Exponentially weighted mean of hourly RV. Half-life 24 h (H1, D1) or 168 h (W1)."""

    name, family = "ewma", "naive"

    def predict(self, hist, state, horizon):
        hl = 168 if horizon is Horizon.W1 else 24
        rv = pd.Series(rv_array(hist)).iloc[-20 * hl :]
        return float(rv.ewm(halflife=hl, ignore_na=True).mean().iloc[-1] * horizon.hours)


# --- HAR family ----------------------------------------------------------------------------


@dataclass(frozen=True)
class OlsState:
    beta: np.ndarray
    resid_var: float
    y_min: float
    y_max: float


def _ols(x: np.ndarray, y: np.ndarray) -> OlsState | None:
    ok = ~np.isnan(x).any(axis=1) & ~np.isnan(y)
    x, y = x[ok], y[ok]
    if len(y) < 10 * (x.shape[1] + 1):
        return None
    xx = np.column_stack([np.ones(len(y)), x])
    beta, *_ = np.linalg.lstsq(xx, y, rcond=None)
    resid = y - xx @ beta
    return OlsState(beta, float(resid.var()), float(y.min()), float(y.max()))


class Har(Model):
    """Direct HAR: mean hourly RV over the target window regressed on HAR components.

    ``log`` fits in logs (forecast = exp(fit + s2/2)); ``quarticity`` adds the HARQ term
    RV_1 * sqrt(RQ_1); ``seasonal`` adds hour-of-day dummies of the target hour (H1 only).
    Level models go through the insanity filter: a forecast outside the range of the
    training targets is replaced by the 30-day mean.
    """

    family = "econometric"

    def __init__(self, name: str, log=False, quarticity=False, seasonal=False):
        self.name, self.log, self.quarticity, self.seasonal = name, log, quarticity, seasonal
        if seasonal:
            self.horizons = (Horizon.H1,)

    def _design(self, hist: pd.DataFrame, origins: np.ndarray, horizon: Horizon) -> np.ndarray:
        rv = rv_array(hist)
        rq = rv_array(hist, "rq") if self.quarticity else None
        f = origin_features(rv, origins, _har_lags(horizon), rq)
        if self.quarticity:
            f = np.column_stack([f[:, :-1], f[:, 0] * f[:, -1]])
        if self.log:
            with np.errstate(divide="ignore", invalid="ignore"):
                f = np.log(np.where(f > 0, f, np.nan))
        if self.seasonal:
            ts0 = hist.index[0]
            hours = ((ts0 + pd.to_timedelta(origins, unit="h")).hour).to_numpy()
            f = np.column_stack([f, (hours[:, None] == np.arange(1, 24)[None, :]).astype(float)])
        return f

    def fit(self, hist, horizon):
        rv = rv_array(hist)
        lags = _har_lags(horizon)
        origins = training_origins(len(hist), horizon, max(lags), TRAIN_HOURS)
        if len(origins) == 0:
            return None
        y = Rolling(rv).full_mean(origins, horizon.hours)
        if self.log:
            with np.errstate(divide="ignore"):
                y = np.log(np.where(y > 0, y, np.nan))
        return _ols(self._design(hist, origins, horizon), y)

    def predict(self, hist, state: OlsState | None, horizon):
        rv = rv_array(hist)
        if state is None:
            return _fallback(rv, horizon)
        x = self._design(hist, np.array([forecast_origin(hist)]), horizon)[0]
        if np.isnan(x).any():
            return _fallback(rv, horizon)
        yhat = float(state.beta[0] + x @ state.beta[1:])
        if self.log:
            return float(np.exp(yhat + 0.5 * state.resid_var) * horizon.hours)
        if not (state.y_min <= yhat <= state.y_max) or yhat <= 0:
            return _fallback(rv, horizon)
        return yhat * horizon.hours


# --- GARCH family --------------------------------------------------------------------------

SCALE = 100.0  # returns in percent for numerical stability


class Garch(Model):
    """GARCH(1,1) or GJR-GARCH(1,1,1), zero mean, Gaussian QMLE (``arch`` package).

    H1: fitted on the last 2160 hourly returns; the target hour is 2 steps ahead (one gap
    hour). D1 / W1: fitted on the last 1000 non-overlapping 24 h returns ending at the
    information cutoff; forecast = 1-step (D1) or the sum of 7 steps (W1).
    """

    family = "econometric"

    def __init__(self, name: str, gjr: bool = False):
        self.name, self.gjr = name, gjr

    @staticmethod
    def _returns(hist: pd.DataFrame, horizon: Horizon) -> np.ndarray:
        ret = hist["ret"].to_numpy(dtype=float).copy()
        ret[~hist["valid"].to_numpy(dtype=bool)] = np.nan  # forward-filled zeros are not data
        if horizon is Horizon.H1:
            r = ret[-2160:]
        else:
            n = (len(ret) // 24) * 24
            blocks = ret[len(ret) - n :].reshape(-1, 24)
            r = blocks.sum(axis=1)  # NaN if any hour missing
            r = r[-1000:]
        return r[~np.isnan(r)] * SCALE

    def _model(self, r: np.ndarray):
        from arch import arch_model

        return arch_model(
            r,
            mean="Zero",
            vol="GARCH",
            p=1,
            o=1 if self.gjr else 0,
            q=1,
            dist="normal",
            rescale=False,
        )

    def fit(self, hist, horizon):
        r = self._returns(hist, horizon)
        if len(r) < 200:
            return None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            res = self._model(r).fit(disp="off", show_warning=False)
        return res.params.to_numpy()

    def predict(self, hist, state, horizon):
        if state is None:
            return _fallback(rv_array(hist), horizon)
        r = self._returns(hist, horizon)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fc = (
                self._model(r)
                .fix(state)
                .forecast(horizon=7 if horizon is Horizon.W1 else 2, reindex=False)
            )
        v = fc.variance.to_numpy()[-1]
        if horizon is Horizon.H1:
            out = v[1]
        elif horizon is Horizon.D1:
            out = v[0]
        else:
            out = v.sum()
        return float(out / SCALE**2)
