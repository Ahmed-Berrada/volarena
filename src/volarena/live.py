"""The live job: update data, issue forecasts, score closed windows.

Run every 30 minutes by .github/workflows/live.yml. Each step is idempotent: running it
twice, or after a missed run, never issues a second forecast for the same window and never
rescores a window.
"""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from volarena import config
from volarena.data import binance, store
from volarena.data.hourly import hourly_from_minutes
from volarena.ledger import Ledger
from volarena.models import all_models
from volarena.models.base import Model
from volarena.scoring import mse, qlike, realized
from volarena.windows import Horizon, Window, issuable_window, last_info_row, to_utc

log = logging.getLogger("volarena.live")

GIVE_UP_AFTER = pd.Timedelta(days=3)  # a window missing data this long after it closes is void

SCORE_COLUMNS = [
    "model",
    "family",
    "asset",
    "horizon",
    "window_start",
    "window_end",
    "issued_at",
    "forecast",
    "realized",
    "qlike",
    "mse",
    "status",
]


def now_utc() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def code_version() -> str:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha[:12]
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            capture_output=True,
            text=True,
            cwd=config.REPO_ROOT,
            check=True,
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


# --- 1. data -------------------------------------------------------------------------------


def update(now: pd.Timestamp, data_dir: Path = config.DATA_DIR) -> dict[str, int]:
    """Fetch closed 1-minute bars since the last stored hour and upsert the hourly rows."""
    written = {}
    for a in config.ASSETS:
        try:
            last = store.load(a.name, data_dir, complete=False).index[-1]
            start = max(last - pd.Timedelta(hours=2), now - pd.Timedelta(days=31))
        except FileNotFoundError:
            start = now.floor("h") - pd.Timedelta(days=3)
        closes = binance.recent(a.symbol, start - pd.Timedelta(minutes=1), now)
        written[a.name] = store.upsert(a.name, hourly_from_minutes(closes), data_dir)
    return written


# --- 2. forecasts --------------------------------------------------------------------------


def _key(r: dict) -> tuple:
    return (r["model"], r["asset"], r["horizon"], r["window_start"])


def information_set(full: pd.DataFrame, window_start: pd.Timestamp) -> pd.DataFrame:
    """Rows a model may see for a window opening at ``window_start`` (same rule live and in
    backtests)."""
    return full.loc[: last_info_row(window_start)]


def forecast_window(model: Model, hist: pd.DataFrame, horizon: Horizon) -> float:
    state = model.fit(hist, horizon)
    f = model.predict(hist, state, horizon)
    if not np.isfinite(f) or f <= 0:
        raise ValueError(f"non-positive or non-finite forecast {f}")
    return float(f)


def issue(
    now: pd.Timestamp,
    live_dir: Path = config.LIVE_DIR,
    data_dir: Path = config.DATA_DIR,
    models: list[Model] | None = None,
) -> dict | None:
    """Issue every forecast due at ``now`` that is not already in the ledger."""
    models = models if models is not None else all_models()
    ledger = Ledger(live_dir)
    done = {_key(r) for r in ledger.records()}
    windows = [w for h in Horizon if (w := issuable_window(h, now)) is not None]
    issued_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    records, errors = [], []
    for a in config.ASSETS:
        full = store.load(a.name, data_dir)
        for w in windows:
            hist = information_set(full, w.start)
            expected_last = last_info_row(w.start)
            stale_hours = int((expected_last - hist.index[-1]) / pd.Timedelta(hours=1))
            for m in models:
                if w.horizon not in m.horizons:
                    continue
                base = {
                    "model": m.id,
                    "asset": a.name,
                    "horizon": w.horizon.value,
                    "window_start": _iso(w.start),
                }
                if _key(base) in done:
                    continue
                try:
                    f = forecast_window(m, hist, w.horizon)
                except Exception as exc:  # a failing model must not block the others
                    errors.append(f"{m.id} {a.name} {w.horizon.value}: {exc!r}")
                    continue
                records.append(
                    base
                    | {
                        "family": m.family,
                        "window_end": _iso(w.end),
                        "info_last_row": _iso(hist.index[-1]),
                        "stale_hours": stale_hours,
                        "forecast": f,
                        "issued_at": issued_at,
                        "protocol": config.PROTOCOL_VERSION,
                        "code": code_version(),
                    }
                )
    for e in errors:
        log.warning("model failure: %s", e)
    if not records:
        return None
    return ledger.append_batch(records, issued_at)


def _iso(ts: pd.Timestamp) -> str:
    return to_utc(ts).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- 3. scoring ----------------------------------------------------------------------------


def score(
    now: pd.Timestamp,
    live_dir: Path = config.LIVE_DIR,
    data_dir: Path = config.DATA_DIR,
    give_up_after: pd.Timedelta = GIVE_UP_AFTER,
) -> int:
    """Score every forecast whose window has closed. A window still missing data is retried
    until ``give_up_after`` past its end, then recorded as void."""
    path = live_dir / "scores.csv"
    old = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=SCORE_COLUMNS)
    seen = set(zip(old["model"], old["asset"], old["horizon"], old["window_start"], strict=True))
    hourly = {a.name: store.load(a.name, data_dir) for a in config.ASSETS}
    rows = []
    for r in Ledger(live_dir).records():
        if _key(r) in seen:
            continue
        w = Window(Horizon(r["horizon"]), to_utc(r["window_start"]))
        if w.end > now:
            continue
        rv = realized(hourly[r["asset"]], w)
        late = to_utc(r["issued_at"]) >= w.start
        if rv is None and now - w.end < give_up_after:
            continue  # data may still arrive
        status = "late" if late else ("void" if rv is None or rv <= 0 else "ok")
        ok = status == "ok"
        rows.append(
            {
                "model": r["model"],
                "family": r["family"],
                "asset": r["asset"],
                "horizon": r["horizon"],
                "window_start": r["window_start"],
                "window_end": r["window_end"],
                "issued_at": r["issued_at"],
                "forecast": r["forecast"],
                "realized": rv,
                "qlike": float(qlike(rv, r["forecast"])) if ok else np.nan,
                "mse": float(mse(rv, r["forecast"])) if ok else np.nan,
                "status": status,
            }
        )
    if rows:
        new = pd.DataFrame(rows, columns=SCORE_COLUMNS)
        out = new if old.empty else pd.concat([old, new], ignore_index=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(path, index=False, float_format="%.10e", lineterminator="\n")
    return len(rows)
