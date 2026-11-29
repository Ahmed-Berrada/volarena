"""Pseudo-out-of-sample backtest under the *live* information rule.

For each aligned window start S in [start, end], every model sees exactly
``live.information_set(full, S)`` (rows up to S - 2h), is refitted every ``refit_hours``
on that information only, and forecasts the window. This is what makes the
backtest -> live gap (hypothesis H3) a like-for-like comparison.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from volarena.live import information_set
from volarena.models.base import Model
from volarena.scoring import mse, qlike, realized
from volarena.windows import Horizon, Window

log = logging.getLogger("volarena.backtest")

PREDICT_ROWS = 30_000  # rows handed to predict(); covers every model's lookback
BATCH = 64
FIT_ROWS = 2 * 365 * 24 + 720 + 48 + 30_000


def run(
    full: pd.DataFrame,
    horizon: Horizon,
    models: list[Model],
    start,
    end,
    refit_hours: int = 168,
    step: int = 1,
) -> pd.DataFrame:
    """Forecasts, realized values and losses for every (origin, model).

    ``step`` keeps every step-th window (H1 only; pick a step coprime with 24, e.g. 7,
    so every hour of the day stays represented).
    """
    starts = horizon.starts(start, end)[::step]
    pos = full.index.get_indexer(starts.map(lambda s: s - pd.Timedelta(hours=2)))
    rows = []
    states: dict[str, object] = {}
    last_fit: dict[str, pd.Timestamp] = {}
    models = [m for m in models if horizon in m.horizons]
    batched = [m for m in models if getattr(m, "batched", False)]
    pending: list[tuple[pd.Timestamp, float | None, np.ndarray]] = []

    def flush() -> None:
        # Zero-shot batched models (TSFMs): one inference call for many origins.
        for m in batched:
            try:
                fs = m.predict_many([c for _, _, c in pending], horizon)
            except Exception as exc:
                log.warning("batch predict failed %s: %r", m.id, exc)
                fs = [np.nan] * len(pending)
            rows.extend(
                (s_, m.id, m.family, f, rv_) for (s_, rv_, _), f in zip(pending, fs, strict=True)
            )
        pending.clear()

    for s, p in zip(starts, pos, strict=True):
        if p < 0:
            continue
        rv = realized(full, Window(horizon, s))
        if batched:
            from volarena.models.tsfm import context

            pending.append(
                (s, rv, context(full.iloc[max(0, p + 1 - PREDICT_ROWS) : p + 1], horizon))
            )
            if len(pending) >= BATCH:
                flush()
        for m in models:
            if m in batched:
                continue
            if m.id not in last_fit or (s - last_fit[m.id]) >= pd.Timedelta(hours=refit_hours):
                hist_fit = information_set(full, s).iloc[-FIT_ROWS:]
                try:
                    states[m.id] = m.fit(hist_fit, horizon)
                except Exception as exc:
                    log.warning("fit failed %s %s: %r", m.id, s, exc)
                    states[m.id] = None
                last_fit[m.id] = s
            hist = full.iloc[max(0, p + 1 - PREDICT_ROWS) : p + 1]
            try:
                f = float(m.predict(hist, states[m.id], horizon))
            except Exception as exc:
                log.warning("predict failed %s %s: %r", m.id, s, exc)
                f = np.nan
            rows.append((s, m.id, m.family, f, rv))
    if pending:
        flush()
    out = pd.DataFrame(rows, columns=["window_start", "model", "family", "forecast", "realized"])
    ok = out["realized"].notna() & (out["realized"] > 0) & (out["forecast"] > 0)
    out["qlike"] = np.where(
        ok, qlike(out["realized"].where(ok, 1), out["forecast"].where(ok, 1)), np.nan
    )
    out["mse"] = np.where(
        ok, mse(out["realized"].where(ok, 1), out["forecast"].where(ok, 1)), np.nan
    )
    return out
