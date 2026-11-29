"""The live job: update data, issue forecasts, score closed windows.

Run three times an hour by .github/workflows/live.yml. Each step is idempotent: running it
twice, or after a missed run, never issues a second forecast for the same window and never
rescores a window.
"""

from __future__ import annotations

import contextlib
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
    "final",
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


def update(now: pd.Timestamp, data_dir: Path = config.DATA_DIR) -> dict[str, int | str]:
    """Fetch closed 1-minute bars and upsert the hourly rows, per asset.

    The fetch starts at the earliest of (last stored hour - 2 h) and the first invalid hour
    of the last 3 days, so hours that arrived incomplete are retried while their windows
    can still be scored (GIVE_UP_AFTER). One asset failing does not stop the others: its
    entry in the returned dict is the error message.
    """
    out: dict[str, int | str] = {}
    for a in config.ASSETS:
        try:
            out[a.name] = _update_asset(a, now, data_dir)
        except Exception as exc:
            log.error("update %s failed: %r", a.name, exc)
            out[a.name] = f"error: {exc!r}"
    # Implied-volatility inputs (dvol model). A failure here only affects that model.
    from volarena.data import deribit

    for cur in ("BTC", "ETH"):
        try:
            deribit.upsert(cur, deribit.recent(cur, hours=72, now=now))
        except Exception as exc:
            log.warning("DVOL %s update failed: %r", cur, exc)
    return out


def _update_asset(a: config.Asset, now: pd.Timestamp, data_dir: Path) -> int:
    try:
        stored = store.load(a.name, data_dir)
        start = stored.index[-1] - pd.Timedelta(hours=2)
        recent_rows = stored.loc[now - GIVE_UP_AFTER :]
        bad = recent_rows.index[~recent_rows["valid"].to_numpy(dtype=bool)]
        if len(bad):
            start = min(start, bad[0])
        start = max(start, now - pd.Timedelta(days=31))
    except FileNotFoundError:
        start = now.floor("h") - pd.Timedelta(days=3)
    closes = binance.recent(a.symbol, start - pd.Timedelta(minutes=1), now)
    return store.upsert(a.name, hourly_from_minutes(closes), data_dir)


def reconcile(
    now: pd.Timestamp,
    data_dir: Path = config.DATA_DIR,
    live_dir: Path = config.LIVE_DIR,
    days: int = 3,
) -> int:
    """Overwrite live-computed hours with the daily archive (authoritative, ADR-002).

    For each of the last ``days`` complete UTC days whose archive file is published, the
    hours are recomputed from the archive and replace the stored rows; every change in RV
    or bar count is appended to ``live/reconcile.csv``. Returns the number of rows changed.
    """
    log_rows = []
    for a in config.ASSETS:
        try:
            stored = store.load(a.name, data_dir, complete=False)
        except FileNotFoundError:
            continue
        for k in range(days, 0, -1):
            day = (now.normalize() - pd.Timedelta(days=k)).tz_localize(None)
            try:
                closes = binance.archive_day(a.symbol, day.strftime("%Y-%m-%d"))
                prev = binance.archive_day(
                    a.symbol, (day - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
                )
            except Exception as exc:
                log.warning("reconcile %s %s: %r", a.name, day.date(), exc)
                continue
            if closes is None:
                continue
            if prev is not None:
                closes = pd.concat([prev.iloc[-1:], closes])
            rows = hourly_from_minutes(closes)
            rows = rows.loc[str(day.date())]
            old = stored.reindex(rows.index)
            changed = rows.index[
                (old["n_bars"].fillna(-1) != rows["n_bars"])
                | ~np.isclose(old["rv"].fillna(-1), rows["rv"].fillna(-1), rtol=1e-9, atol=0)
            ]
            for t in changed:
                log_rows.append(
                    {
                        "asset": a.name,
                        "ts": _iso(t),
                        "reconciled_at": _iso(now),
                        "rv_live": old.at[t, "rv"],
                        "rv_archive": rows.at[t, "rv"],
                        "bars_live": old.at[t, "n_bars"],
                        "bars_archive": rows.at[t, "n_bars"],
                    }
                )
            if len(changed):
                store.upsert(a.name, rows.loc[changed], data_dir, force=True)
    if log_rows:
        path = live_dir / "reconcile.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(log_rows).to_csv(
            path, mode="a", header=not path.exists(), index=False, lineterminator="\n"
        )
    return len(log_rows)


# --- 2. forecasts --------------------------------------------------------------------------

PREDICT_ROWS = 45_000  # rows handed to predict(); covers every model's lookback (1w TSFM)
FIT_ROWS = 2 * 365 * 24 + 720 + 48 + 30_000  # rows handed to fit()


def _key(r: dict) -> tuple:
    return (r["model"], r["asset"], r["horizon"], r["window_start"])


def information_set(full: pd.DataFrame, window_start: pd.Timestamp) -> pd.DataFrame:
    """Rows a model may see for a window opening at ``window_start`` (same rule live and in
    backtests). The result always ends exactly at ``last_info_row(window_start)``: if the
    data stop earlier (stale feed), the missing hours are appended as invalid NaN rows, so
    every model still forecasts the right window and treats those hours as missing."""
    last = last_info_row(window_start)
    hist = full.loc[:last]
    if hist.empty:
        raise ValueError(f"no data before {last}")
    if hist.index[-1] < last:
        grid = pd.date_range(hist.index[0], last, freq="h", name="ts")
        hist = hist.reindex(grid)
        hist["n_bars"] = hist["n_bars"].fillna(0).astype(int)
        hist["valid"] = hist["valid"].fillna(False).astype(bool)
    return hist


def stale_hours(hist: pd.DataFrame) -> int:
    """Trailing invalid hours of an information set."""
    valid = hist["valid"].to_numpy(dtype=bool)
    idx = np.flatnonzero(valid)
    return len(valid) if len(idx) == 0 else int(len(valid) - 1 - idx[-1])


def refit_origin(window_start: pd.Timestamp) -> pd.Timestamp:
    """Latest refit-grid origin <= window_start (ADR-008)."""
    anchor = to_utc(config.REFIT_ANCHOR)
    step = pd.Timedelta(hours=config.REFIT_HOURS)
    k = (to_utc(window_start) - anchor) // step
    return anchor + k * step


def fit_view(full: pd.DataFrame, window_start: pd.Timestamp) -> pd.DataFrame:
    return information_set(full, refit_origin(window_start)).iloc[-FIT_ROWS:]


def predict_view(full: pd.DataFrame, window_start: pd.Timestamp) -> pd.DataFrame:
    view = information_set(full, window_start).iloc[-PREDICT_ROWS:]
    view.attrs = dict(full.attrs)  # carries "asset" for models that need it (dvol)
    return view


def forecast_window(
    model: Model,
    full: pd.DataFrame,
    window_start: pd.Timestamp,
    horizon: Horizon,
    state=None,
    fitted: bool = False,
) -> float:
    """One forecast under the shared rule: fit on the refit-grid origin's information set,
    predict on the window's information set. Raises on failure or a non-positive value."""
    if not fitted:
        state = model.fit(fit_view(full, window_start), horizon)
    f = model.predict(predict_view(full, window_start), state, horizon)
    if not np.isfinite(f) or f <= 0:
        raise ValueError(f"non-positive or non-finite forecast {f}")
    return float(f)


def issue(
    now: pd.Timestamp,
    live_dir: Path = config.LIVE_DIR,
    data_dir: Path = config.DATA_DIR,
    models: list[Model] | None = None,
    clock=None,
) -> dict | None:
    """Issue every forecast due at ``now`` that is not already in the ledger.

    ``clock`` returns the current time right before the ledger append (default: the real
    clock when ``now`` is the real time, else ``now``); records whose window opens within
    APPEND_GUARD_MINUTES of it are dropped (ADR-004).
    """
    models = models if models is not None else all_models()
    ledger = Ledger(live_dir)
    done = {_key(r) for r in ledger.records()}
    windows = [w for h in Horizon if (w := issuable_window(h, now)) is not None]
    issued_at = _iso(now)
    records, errors = [], []
    for a in config.ASSETS:
        try:
            full = store.load(a.name, data_dir)
        except FileNotFoundError as exc:
            errors.append(f"{a.name}: {exc}")
            continue
        full.attrs["asset"] = a.name
        for w in windows:
            try:
                hist = predict_view(full, w.start)
            except ValueError as exc:
                errors.append(f"{a.name} {w.horizon.value}: {exc}")
                continue
            stale = stale_hours(hist)
            if stale > config.STALE_MAX_HOURS:
                errors.append(f"{a.name} {w.horizon.value}: {stale} h stale, window skipped")
                continue
            batched = [m for m in models if getattr(m, "batched", False)]
            for m in models:
                if w.horizon not in m.horizons:
                    continue
                if getattr(m, "assets", None) is not None and a.name not in m.assets:
                    continue
                base = {
                    "model": m.id,
                    "asset": a.name,
                    "horizon": w.horizon.value,
                    "window_start": _iso(w.start),
                }
                if _key(base) in done:
                    continue
                extra = {}
                try:
                    if m in batched and hasattr(m, "predict_many_with_q"):
                        from volarena.models.tsfm import context

                        f, q = m.predict_many_with_q([context(hist, w.horizon)], w.horizon)[0]
                        if not np.isfinite(f) or f <= 0:
                            raise ValueError(f"non-positive forecast {f}")
                        if q is not None:  # TTM gives point forecasts only
                            extra["q"] = [float(x) for x in q]
                    else:
                        f = forecast_window(m, full, w.start, w.horizon)
                except Exception as exc:  # a failing model must not block the others
                    errors.append(f"{m.id} {a.name} {w.horizon.value}: {exc!r}")
                    continue
                records.append(
                    base
                    | extra
                    | {
                        "family": m.family,
                        "window_end": _iso(w.end),
                        "info_last_row": _iso(hist.index[-1]),
                        "stale_hours": stale,
                        "forecast": float(f),
                        "issued_at": issued_at,
                        "source": config.SOURCE,
                        "symbol": a.symbol,
                        "protocol": config.PROTOCOL_VERSION,
                        "code": code_version(),
                    }
                )
    for e in errors:
        log.warning("not issued: %s", e)
    clock = clock or (now_utc if abs(now_utc() - now) < pd.Timedelta(minutes=5) else lambda: now)
    t = clock()
    guard = pd.Timedelta(minutes=config.APPEND_GUARD_MINUTES)
    kept = [r for r in records if to_utc(r["window_start"]) - t > guard]
    if len(kept) < len(records):
        log.warning("clock guard dropped %d late records", len(records) - len(kept))
    if not kept:
        return None
    return ledger.append_batch(kept, issued_at)


def _iso(ts: pd.Timestamp) -> str:
    return to_utc(ts).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- 3. scoring ----------------------------------------------------------------------------


def score(
    now: pd.Timestamp,
    live_dir: Path = config.LIVE_DIR,
    data_dir: Path = config.DATA_DIR,
    give_up_after: pd.Timedelta = GIVE_UP_AFTER,
    proof=None,
) -> int:
    """Score every forecast whose window has closed.

    A score is *provisional* until FINAL_AFTER_HOURS after the window closes (data may still
    be reconciled against the archive); provisional rows are recomputed on every run, final
    rows never change. A window still missing data is retried until ``give_up_after``, then
    void. ``proof(record) -> Timestamp | None`` returns the verified timestamp of the
    record's ledger entry; a record whose proof is missing or not before the window start
    is ``unproven`` (scored, published, excluded from tests).
    """
    path = live_dir / "scores.csv"
    old = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=SCORE_COLUMNS)
    if "final" not in old.columns:
        old["final"] = True if len(old) else pd.Series(dtype=bool)
    final = old[old["final"].astype(bool)]
    seen = set(
        zip(final["model"], final["asset"], final["horizon"], final["window_start"], strict=True)
    )
    hourly = {}
    for a in config.ASSETS:
        with contextlib.suppress(FileNotFoundError):
            hourly[a.name] = store.load(a.name, data_dir)
    rows = []
    for r in Ledger(live_dir).records():
        k = _key(r)
        if k in seen or r["asset"] not in hourly:
            continue
        w = Window(Horizon(r["horizon"]), to_utc(r["window_start"]))
        if w.end > now:
            continue
        rv = realized(hourly[r["asset"]], w)
        if rv is None and now - w.end < give_up_after:
            continue  # data may still arrive
        seen.add(k)
        if to_utc(r["issued_at"]) >= w.start:
            status = "late"
        elif rv is None or rv < config.RV_FLOOR:
            status = "void"
        elif proof is not None and not ((p := proof(r)) is not None and p < w.start):
            status = "unproven"
        else:
            status = "ok"
        scored = status in ("ok", "unproven")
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
                "qlike": float(qlike(rv, r["forecast"])) if scored else np.nan,
                "mse": float(mse(rv, r["forecast"])) if scored else np.nan,
                "status": status,
                "final": bool(now - w.end >= pd.Timedelta(hours=config.FINAL_AFTER_HOURS)),
            }
        )
    if rows:
        new = pd.DataFrame(rows, columns=SCORE_COLUMNS)
        out = pd.concat([final, new], ignore_index=True) if len(final) else new
        out = out.sort_values(["window_start", "horizon", "asset", "model"], kind="stable")
        path.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(path, index=False, float_format="%.10e", lineterminator="\n")
    return len(rows)


# --- 4. proof of timing (ADR-005) ---------------------------------------------------------


def stamp(entry: dict, live_dir: Path = config.LIVE_DIR) -> dict[str, str]:
    """Request RFC 3161 tokens for a ledger entry from every TSA (failures are logged)."""
    from volarena import timestamps

    out = timestamps.stamp_entry(live_dir, entry)
    for tsa, res in out.items():
        if str(res).startswith("error"):
            log.warning("timestamp %s for entry %s: %s", tsa, entry["seq"], res)
    return out


def proofs(live_dir: Path = config.LIVE_DIR) -> dict[tuple, pd.Timestamp | None]:
    """Map each forecast key to the verified proof time of its ledger entry.

    Verified times are cached in ``live/proofs.csv`` (seq, proof_time) so each token is
    checked with openssl once; entries without a verified token are re-checked every run
    (a token may arrive late, but only a genTime before S counts).
    """
    from volarena import timestamps

    path = live_dir / "proofs.csv"
    cache: dict[int, str] = {}
    if path.exists():
        df = pd.read_csv(path)
        cache = dict(zip(df["seq"], df["proof_time"], strict=True))
    new = {}
    out: dict[tuple, pd.Timestamp | None] = {}
    for e, recs in Ledger(live_dir).batches():
        t = cache.get(e["seq"])
        if t is None:
            p = timestamps.proof_time(live_dir, e)
            if p is not None:
                t = new[e["seq"]] = _iso(p)
        for r in recs:
            out[_key(r)] = to_utc(t) if t is not None else None
    if new:
        rows = pd.DataFrame({"seq": list(new), "proof_time": list(new.values())})
        rows.to_csv(path, mode="a", header=not path.exists(), index=False, lineterminator="\n")
    return out
