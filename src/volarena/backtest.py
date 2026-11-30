"""Pseudo-out-of-sample backtest under the *live* rules.

For each aligned window start S in [start, end], every model is handled exactly as the
live job handles it (``volarena.live``): it is fitted on ``live.fit_view`` (the information
set of the refit-grid origin <= S, ADR-008), it predicts on ``live.predict_view`` (rows up
to S - 2 h), and a failed fit or a non-positive forecast means no forecast. This is what
makes the backtest -> live gap (hypothesis H3) a like-for-like comparison.
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from volarena.live import fit_view, predict_view, refit_origin
from volarena.models.base import Model
from volarena.scoring import mse, qlike, realized
from volarena.windows import Horizon, Window

log = logging.getLogger("volarena.backtest")

BATCH = 64
PROGRESS_EVERY = 500
FIT_FAILED = object()


def run(
    full: pd.DataFrame, horizon: Horizon, models: list[Model], start, end, step: int = 1
) -> pd.DataFrame:
    """Forecasts, realized values and losses for every (origin, model).

    ``step`` keeps every step-th window (H1 only; pick a step coprime with 24, e.g. 7,
    so every hour of the day stays represented).
    """
    starts = horizon.starts(start, end)[::step]
    starts = starts[starts - pd.Timedelta(hours=2) >= full.index[0]]
    asset = full.attrs.get("asset")
    models = [
        m
        for m in models
        if horizon in m.horizons
        and (getattr(m, "assets", None) is None or asset is None or asset in m.assets)
    ]
    batched = [m for m in models if getattr(m, "batched", False)]
    rows: list[tuple] = []
    states: dict[str, object] = {}
    fitted_at: dict[str, pd.Timestamp] = {}
    pending: list[tuple[pd.Timestamp, float | None, np.ndarray | None]] = []

    def flush() -> None:
        # Zero-shot batched models (TSFMs): one inference call for many origins. An origin
        # whose context cannot be built (too little history) gets no forecast, as live.
        ok_idx = [i for i, (_, _, c) in enumerate(pending) if c is not None]
        for m in batched:
            fs = [np.nan] * len(pending)
            if ok_idx:
                try:
                    out = m.predict_many([pending[i][2] for i in ok_idx], horizon)
                    for i, f in zip(ok_idx, out, strict=True):
                        fs[i] = f
                except Exception as exc:
                    log.warning("batch predict failed %s: %r", m.id, exc)
            for (s_, rv_, _), f in zip(pending, fs, strict=True):
                ok = np.isfinite(f) and f > 0
                rows.append((s_, m.id, m.family, f if ok else np.nan, rv_))
        pending.clear()

    import time

    t0, total = time.monotonic(), len(starts)
    for i, s in enumerate(starts, 1):
        if i % PROGRESS_EVERY == 0:
            el = time.monotonic() - t0
            log.info(
                "%s %s: %d/%d origins, %.0f min elapsed, ~%.0f min left",
                full.attrs.get("asset", "?"),
                horizon.value,
                i,
                total,
                el / 60,
                el / i * (total - i) / 60,
            )
        rv = realized(full, Window(horizon, s))
        hist = predict_view(full, s)
        if batched:
            from volarena.models.tsfm import context

            try:
                ctx = context(hist, horizon)
            except ValueError as exc:  # e.g. fewer than 52 weekly blocks for 1w
                log.debug("no context %s: %r", s, exc)
                ctx = None
            pending.append((s, rv, ctx))
            if len(pending) >= BATCH:
                flush()
        origin = refit_origin(s)
        for m in models:
            if m in batched:
                continue
            if fitted_at.get(m.id) != origin:
                try:
                    states[m.id] = m.fit(fit_view(full, s), horizon)
                except Exception as exc:  # live excludes the model: do the same
                    log.warning("fit failed %s %s: %r", m.id, s, exc)
                    states[m.id] = FIT_FAILED
                fitted_at[m.id] = origin
            try:
                if states[m.id] is FIT_FAILED:
                    raise RuntimeError("fit failed")
                f = float(m.predict(hist, states[m.id], horizon))
                if not np.isfinite(f) or f <= 0:
                    raise ValueError(f"non-positive forecast {f}")
            except Exception as exc:
                log.debug("predict failed %s %s: %r", m.id, s, exc)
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
