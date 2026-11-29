"""Zero-shot time-series foundation models (optional group: ``uv sync --group tsfm``).

Input representation (frozen in PREREGISTRATION.md, section 3):

- 1h: log hourly RV, the last 2048 hours of the information set. Predict 2 steps (the gap
  hour, then the target hour); use step 2.
- 1d / 1w: log of non-overlapping 24 h RV sums ending at the information cutoff, the last
  1024 days. Predict 1 step (1d) or 7 steps (1w, summed).

From the predictive quantiles of log RV, each step's forecast is the lognormal mean
median * exp(s^2 / 2), with s = (q90 - q10) / 2.5631: QLIKE is minimised by the conditional
*mean*, and the plain median would be biased low. Invalid hours are linearly interpolated
in log space before being passed to the model (TSFMs do not take NaN uniformly).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from volarena.models.base import Model, rv_array
from volarena.windows import Horizon

Z90 = 2.5631  # q90 - q10 of a standard normal
QUANTILES = [0.1, 0.5, 0.9]


def context(hist: pd.DataFrame, horizon: Horizon) -> np.ndarray:
    rv = rv_array(hist)
    if horizon is Horizon.H1:
        x = rv[-2048:]
    else:
        n = (len(rv) // 24) * 24
        blocks = rv[len(rv) - n :].reshape(-1, 24)
        ok = ~np.isnan(blocks)
        # A day with a few missing hours: rescale the observed sum (>= 20 valid hours).
        sums = np.where(
            ok.sum(1) >= 20, np.nansum(blocks, 1) * 24 / np.maximum(ok.sum(1), 1), np.nan
        )
        x = sums[-1024:]
    with np.errstate(divide="ignore"):
        lx = np.log(np.where(x > 0, x, np.nan))
    s = pd.Series(lx).interpolate(limit_direction="both")
    return s.to_numpy(dtype=np.float32)


def steps(horizon: Horizon) -> int:
    return {Horizon.H1: 2, Horizon.D1: 1, Horizon.W1: 7}[horizon]


def combine(q: np.ndarray, horizon: Horizon) -> float:
    """q: (prediction_length, 3) quantiles of log RV at levels 0.1, 0.5, 0.9."""
    s = (q[:, 2] - q[:, 0]) / Z90
    mean = np.exp(q[:, 1] + 0.5 * s**2)
    if horizon is Horizon.H1:
        return float(mean[1])
    return float(mean.sum())


class Chronos2(Model):
    name, family = "chronos-2", "tsfm-zero-shot"
    checkpoint = "amazon/chronos-2"
    # Weights added 2025-10-30 (commit 95a9710e); later commits only touch docs. Pinned.
    revision = "29ec3766d36d6f73f0696f85560a422f50e8498c"
    released = "2025-10-30"
    batched = True

    def __init__(self):
        self._pipe = None

    @property
    def pipe(self):
        if self._pipe is None:
            import torch
            from chronos import Chronos2Pipeline

            torch.set_num_threads(max(1, torch.get_num_threads()))
            self._pipe = Chronos2Pipeline.from_pretrained(
                self.checkpoint, revision=self.revision, device_map="cpu"
            )
        return self._pipe

    def predict_many(self, contexts: list[np.ndarray], horizon: Horizon) -> list[float]:
        import torch

        with torch.inference_mode():
            qs, _ = self.pipe.predict_quantiles(
                [torch.from_numpy(c) for c in contexts],
                prediction_length=steps(horizon),
                quantile_levels=QUANTILES,
            )
        return [combine(q[0].float().numpy(), horizon) for q in qs]

    def predict(self, hist, state, horizon):
        return self.predict_many([context(hist, horizon)], horizon)[0]


def tsfm_models() -> list[Model]:
    import chronos  # noqa: F401 - fail fast if the optional group is not installed

    return [Chronos2()]
