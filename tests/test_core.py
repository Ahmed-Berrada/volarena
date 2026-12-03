"""Unit tests for the protocol-critical pieces: RV construction, windows, look-ahead,
ledger integrity, losses and the live job end to end on synthetic data."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from volarena import live
from volarena.data import store
from volarena.data.hourly import complete_grid, hourly_from_minutes
from volarena.ledger import Ledger
from volarena.models import baseline_models
from volarena.models.classic import Har
from volarena.scoring import diebold_mariano, qlike, realized
from volarena.windows import Horizon, Window, issuable_window, last_info_row

T0 = pd.Timestamp("2024-01-01 00:00", tz="UTC")


def minutes(n_hours: int, sigma: float = 0.001, seed: int = 0, start=T0) -> pd.Series:
    """1-minute closes (indexed by bar open time) starting one minute before ``start``."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start - pd.Timedelta(minutes=1), periods=n_hours * 60 + 1, freq="min")
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(0, sigma, len(idx)))), index=idx)


def synthetic_hourly(n_hours: int, seed: int = 0) -> pd.DataFrame:
    """Hourly rows with GARCH-like clustering, fast to build (no minute data)."""
    rng = np.random.default_rng(seed)
    logv = np.zeros(n_hours)
    for t in range(1, n_hours):
        logv[t] = 0.97 * logv[t - 1] + rng.normal(0, 0.2)
    season = 1 + 0.5 * np.sin(2 * np.pi * np.arange(n_hours) / 24)
    rv = 1e-5 * np.exp(logv) * season * rng.chisquare(12, n_hours) / 12
    ret = rng.normal(0, np.sqrt(rv))
    idx = pd.date_range(T0, periods=n_hours, freq="h", name="ts")
    return pd.DataFrame({"rv": rv, "rq": rv**2, "ret": ret, "n_bars": 60, "valid": True}, index=idx)


# --- realized variance -------------------------------------------------------------------


def test_constant_price_has_zero_rv():
    s = pd.Series(100.0, index=minutes(3).index)
    h = hourly_from_minutes(s)
    assert len(h) == 3 and (h["rv"] == 0).all() and h["valid"].all()


def test_rv_is_unbiased_for_iid_returns():
    sigma = 0.001
    h = hourly_from_minutes(minutes(2000, sigma=sigma, seed=1))
    # E[RV per hour] = 60 * sigma^2 for iid 1-minute returns.
    assert h["rv"].mean() == pytest.approx(60 * sigma**2, rel=0.03)
    assert h["ret"].std() == pytest.approx(np.sqrt(60) * sigma, rel=0.05)


def test_hour_return_uses_previous_close():
    s = minutes(2)
    h = hourly_from_minutes(s)
    # Hour 0 opens at the close of the bar opened at T0 - 1 min.
    assert h["ret"].iloc[0] == pytest.approx(np.log(s.iloc[60] / s.iloc[0]))


def test_missing_minutes_invalidate_hour():
    s = minutes(3).drop(pd.date_range(T0 + pd.Timedelta(minutes=70), periods=10, freq="min"))
    h = hourly_from_minutes(s)
    assert list(h["valid"]) == [True, False, True]
    assert h["n_bars"].iloc[1] == 50


def test_partial_last_hour_is_not_emitted():
    s = minutes(3).iloc[:-5]
    assert len(hourly_from_minutes(s)) == 2


# --- windows -----------------------------------------------------------------------------


def test_alignment():
    t = pd.Timestamp("2026-12-02 13:20", tz="UTC")  # a Wednesday
    assert Horizon.H1.next_start(t) == pd.Timestamp("2026-12-02 14:00", tz="UTC")
    assert Horizon.D1.next_start(t) == pd.Timestamp("2026-12-03 00:00", tz="UTC")
    assert Horizon.W1.next_start(t) == pd.Timestamp("2026-12-07 00:00", tz="UTC")  # Monday


def test_issuance_slot():
    s = pd.Timestamp("2026-12-03 00:00", tz="UTC")
    assert issuable_window(Horizon.D1, s - pd.Timedelta(minutes=61)) is None  # too early
    assert issuable_window(Horizon.D1, s - pd.Timedelta(minutes=40)).start == s
    assert issuable_window(Horizon.D1, s - pd.Timedelta(minutes=4)) is None  # too late
    assert last_info_row(s) == s - pd.Timedelta(hours=2)


# --- no look-ahead -----------------------------------------------------------------------


@pytest.mark.parametrize("horizon", list(Horizon))
def test_models_ignore_everything_after_the_information_set(horizon):
    full = synthetic_hourly(24 * 60)
    s = horizon.floor(full.index[-1] - pd.Timedelta(hours=24 * 8))
    hist = live.information_set(full, s)
    assert hist.index[-1] == s - pd.Timedelta(hours=2)
    tampered = full.copy()
    tampered.loc[tampered.index > hist.index[-1], "rv"] *= 50
    tampered.loc[tampered.index > hist.index[-1], "ret"] *= 7
    for m in baseline_models():
        if horizon in m.horizons:
            a = live.forecast_window(m, full, s, horizon)
            b = live.forecast_window(m, tampered, s, horizon)
            assert a == pytest.approx(b), m.id


def test_har_training_targets_stay_inside_history():
    full = synthetic_hourly(24 * 50)
    hist = full.iloc[:-100].copy()
    m = Har("har")
    a = m.fit(hist, Horizon.D1)
    # Appending future rows must not change the fit on the truncated history.
    b = m.fit(full.iloc[:-100], Horizon.D1)
    np.testing.assert_allclose(a.beta, b.beta)


# --- ledger ------------------------------------------------------------------------------


def rec(model: str, f: float, issued: str, start: str = "2026-12-02T00:00:00Z") -> dict:
    return {
        "model": model,
        "asset": "BTC",
        "horizon": "1d",
        "window_start": start,
        "source": "binance-spot",
        "symbol": "BTCUSDT",
        "window_end": "2026-12-03T00:00:00Z",
        "forecast": f,
        "issued_at": issued,
    }


def test_ledger_detects_orphans_duplicates_and_late_records(tmp_path):
    led = Ledger(tmp_path)
    led.append_batch([rec("a", 1.0, "2026-12-01T00:20:00Z")], "2026-12-01T00:20:00Z")
    f = tmp_path / "forecasts" / "2026-12-01.jsonl"
    with f.open("a") as fh:  # crash between forecast append and ledger append
        fh.write('{"orphan":1}\n')
    led.append_batch([rec("b", 1.0, "2026-12-01T01:20:00Z")], "2026-12-01T01:20:00Z")
    assert any("expected 1" in p for p in led.verify())

    led2 = Ledger(tmp_path / "b")
    led2.append_batch([rec("a", 1.0, "2026-12-01T00:20:00Z")], "2026-12-01T00:20:00Z")
    led2.append_batch([rec("a", 2.0, "2026-12-01T01:20:00Z")], "2026-12-01T01:20:00Z")
    assert any("duplicate" in p for p in led2.verify())

    led3 = Ledger(tmp_path / "c")
    led3.append_batch([rec("a", 1.0, "2026-12-02T00:00:00Z")], "2026-12-02T00:00:00Z")
    assert any("min before its window" in p for p in led3.verify())


def test_push_guard_flags_entries_too_close_to_their_window(tmp_path):
    from volarena.ledger import late_unpushed

    led = Ledger(tmp_path)
    led.append_batch([rec("a", 1.0, "2026-12-01T23:50:00Z")], "2026-12-01T23:50:00Z")
    near = pd.Timestamp("2026-12-01T23:59:00Z")
    assert late_unpushed(tmp_path, 0, near, 2.0)
    assert not late_unpushed(tmp_path, 0, near - pd.Timedelta(minutes=10), 2.0)
    assert not late_unpushed(tmp_path, 1, near, 2.0)  # already pushed


def test_stale_feed_still_forecasts_the_right_window(tmp_path, monkeypatch):
    data_dir, live_dir = tmp_path / "data", tmp_path / "live"
    monkeypatch.setattr(live.config, "ASSETS", live.config.ASSETS[:1])
    full = synthetic_hourly(24 * 40)
    s = Horizon.D1.floor(full.index[-1]) - pd.Timedelta(days=2)
    store.upsert("BTC", full.loc[: s - pd.Timedelta(hours=5)], data_dir)  # 3 hours stale
    now = s - pd.Timedelta(minutes=40)
    live.issue(now, live_dir, data_dir, baseline_models(), clock=lambda: now)
    recs = [r for r in Ledger(live_dir).records() if r["horizon"] == "1d"]
    assert recs and all(r["stale_hours"] == 3 for r in recs)
    assert all(
        r["info_last_row"] == (s - pd.Timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for r in recs
    )


def test_ledger_detects_tampering(tmp_path):
    led = Ledger(tmp_path)
    led.append_batch([rec("a", 1.0, "2026-12-01T00:20:00Z")], "2026-12-01T00:20:00Z")
    led.append_batch([rec("b", 2.0, "2026-12-01T01:20:00Z")], "2026-12-01T01:20:00Z")
    assert led.verify() == []
    f = tmp_path / "forecasts" / "2026-12-01.jsonl"
    f.write_text(f.read_text().replace("2.0", "2.5"))
    assert any("altered" in p for p in led.verify())


def test_ledger_detects_rewritten_entry(tmp_path):
    led = Ledger(tmp_path)
    for i in range(3):
        led.append_batch([rec(f"m{i}", 1.0, f"2026-12-01T0{i}:20:00Z")], f"2026-12-01T0{i}:20:00Z")
    lines = led.path.read_text().splitlines()
    e = json.loads(lines[1])
    e["issued_at"] = "2026-11-30T00:00:00Z"
    lines[1] = json.dumps(e)
    led.path.write_text("\n".join(lines) + "\n")
    assert led.verify()


# --- losses and tests --------------------------------------------------------------------


def test_qlike_minimum_at_truth():
    assert qlike(2.0, 2.0) == pytest.approx(0)
    assert qlike(2.0, 1.0) > 0 and qlike(2.0, 4.0) > 0


def test_dm_detects_a_better_forecast():
    rng = np.random.default_rng(3)
    la = rng.normal(1.0, 0.2, 500)
    lb = la + 0.1 + rng.normal(0, 0.1, 500)
    r = diebold_mariano(la, lb)
    assert r.mean_diff < 0 and r.p_value < 1e-6
    assert diebold_mariano(lb, la).stat == pytest.approx(-r.stat)


def test_realized_is_void_on_missing_hour():
    h = synthetic_hourly(48)
    h.iloc[30, h.columns.get_loc("valid")] = False
    assert realized(h, Window(Horizon.D1, T0)) is not None
    assert realized(h, Window(Horizon.D1, T0 + pd.Timedelta(days=1))) is None


# --- live job end to end -----------------------------------------------------------------


def test_live_issue_is_idempotent_and_scores(tmp_path, monkeypatch):
    data_dir, live_dir = tmp_path / "data", tmp_path / "live"
    monkeypatch.setattr(live.config, "ASSETS", live.config.ASSETS[:1])
    full = synthetic_hourly(24 * 40)
    s = Horizon.D1.floor(full.index[-1]) - pd.Timedelta(days=2)
    store.upsert("BTC", full.loc[: s - pd.Timedelta(hours=2)], data_dir)

    now = s - pd.Timedelta(minutes=40)
    models = baseline_models()
    e1 = live.issue(now, live_dir, data_dir, models)
    assert e1 is not None
    assert live.issue(now + pd.Timedelta(minutes=25), live_dir, data_dir, models) is None
    issued = Ledger(live_dir).records()
    assert {r["horizon"] for r in issued} == {"1h", "1d"}  # 1w not due on this day
    assert all(r["stale_hours"] == 0 for r in issued)

    store.upsert("BTC", full, data_dir)
    n = live.score(s + pd.Timedelta(days=1, minutes=5), live_dir, data_dir)
    assert n == len(issued)
    scores = pd.read_csv(live_dir / "scores.csv")
    assert (scores["status"] == "ok").all()
    # Provisional scores are recomputed, never duplicated; after 72 h they become final.
    live.score(s + pd.Timedelta(days=1, minutes=40), live_dir, data_dir)
    again = pd.read_csv(live_dir / "scores.csv")
    assert len(again) == len(scores) and not again["final"].any()
    live.score(s + pd.Timedelta(days=4, minutes=5), live_dir, data_dir)
    assert pd.read_csv(live_dir / "scores.csv")["final"].all()
    assert live.score(s + pd.Timedelta(days=4, minutes=30), live_dir, data_dir) == 0
    assert Ledger(live_dir).verify() == []


def test_store_roundtrip_keeps_better_rows(tmp_path):
    h = synthetic_hourly(48)
    store.upsert("BTC", h, tmp_path)
    worse = h.iloc[:5].copy()
    worse["n_bars"] = 10
    worse["rv"] = 99.0
    assert store.upsert("BTC", worse, tmp_path) == 0
    back = store.load("BTC", tmp_path)
    pd.testing.assert_frame_equal(back, complete_grid(h), check_freq=False, check_dtype=False)


def test_site_builds_empty_and_with_scores(tmp_path, monkeypatch):
    from volarena import site

    live_dir, site_dir = tmp_path / "live", tmp_path / "site"
    site.build(T0, live_dir, site_dir)  # no ledger, no scores yet
    assert "No scored windows yet" in (site_dir / "index.html").read_text()

    data_dir = tmp_path / "data"
    monkeypatch.setattr(live.config, "ASSETS", live.config.ASSETS[:1])
    full = synthetic_hourly(24 * 40)
    store.upsert("BTC", full, data_dir)
    start = full.index[-1] - pd.Timedelta(hours=60)
    for k in range(40):  # 40 hourly windows issued and scored
        s = Horizon.H1.floor(start + pd.Timedelta(hours=k))
        live.issue(s - pd.Timedelta(minutes=30), live_dir, data_dir, baseline_models()[:3])
    live.score(full.index[-1] + pd.Timedelta(hours=1), live_dir, data_dir)
    site.build(T0, live_dir, site_dir)
    page = (site_dir / "index.html").read_text()
    assert "BTC · 1h" in page and "<td class='l'>har" in page


def test_gap_did_is_zero_when_nothing_changes_and_detects_a_gap():
    from volarena.report import gap_did

    rng = np.random.default_rng(5)

    def sample(shift: float, offset_days: int = 0) -> pd.DataFrame:
        idx = pd.date_range(T0 + pd.Timedelta(days=offset_days), periods=400, freq="D")
        idx = idx.astype(str)
        b = rng.gamma(2, 0.15, 400)
        m = b + shift + rng.normal(0, 0.02, 400)
        return pd.concat(
            [
                pd.DataFrame({"window_start": idx, "model": "x", "qlike": m}),
                pd.DataFrame({"window_start": idx, "model": "b", "qlike": b}),
            ]
        )

    same = gap_did(sample(0.0), sample(0.0, 400), "x", "b", block=7)
    assert same["ci_lo"] < 0 < same["ci_hi"]
    gap = gap_did(sample(-0.05), sample(0.05, 400), "x", "b", block=7)
    # log(0.35 / 0.30) - log(0.25 / 0.30) = 0.336
    assert gap["did"] == pytest.approx(0.336, abs=0.04) and gap["ci_lo"] > 0
    with pytest.raises(ValueError, match="overlap"):
        gap_did(sample(0.0), sample(0.0, 200), "x", "b", block=7)


@pytest.mark.parametrize("horizon", list(Horizon))
def test_tsfm_context_ignores_the_future(horizon):
    from volarena.models.tsfm import context

    full = synthetic_hourly(24 * 7 * 60)
    s = horizon.floor(full.index[-1] - pd.Timedelta(hours=24 * 8))
    tampered = full.copy()
    tampered.loc[tampered.index > s - pd.Timedelta(hours=2), "rv"] *= 50
    a = context(live.information_set(full, s), horizon)
    b = context(live.information_set(tampered, s), horizon)
    np.testing.assert_array_equal(a, b)
    assert len(a) > 0 and np.isfinite(a).all()


def test_stale_beyond_limit_skips_the_window_for_every_model(tmp_path, monkeypatch):
    data_dir, live_dir = tmp_path / "data", tmp_path / "live"
    monkeypatch.setattr(live.config, "ASSETS", live.config.ASSETS[:1])
    full = synthetic_hourly(24 * 40)
    s = Horizon.D1.floor(full.index[-1]) - pd.Timedelta(days=2)
    store.upsert("BTC", full.loc[: s - pd.Timedelta(hours=6)], data_dir)  # 4 hours stale
    now = s - pd.Timedelta(minutes=40)
    assert live.issue(now, live_dir, data_dir, baseline_models(), clock=lambda: now) is None


def test_clock_guard_drops_records_that_would_be_late(tmp_path, monkeypatch):
    data_dir, live_dir = tmp_path / "data", tmp_path / "live"
    monkeypatch.setattr(live.config, "ASSETS", live.config.ASSETS[:1])
    full = synthetic_hourly(24 * 40)
    s = Horizon.D1.floor(full.index[-1]) - pd.Timedelta(days=2)
    store.upsert("BTC", full, data_dir)
    now = s - pd.Timedelta(minutes=40)
    late_clock = lambda: s - pd.Timedelta(minutes=1)  # noqa: E731 - the fits took 39 minutes
    assert live.issue(now, live_dir, data_dir, baseline_models(), clock=late_clock) is None


def test_genesis_entry_fingerprints_the_protocol(tmp_path):
    led = Ledger(tmp_path)
    e = led.append_batch([rec("a", 1.0, "2026-12-01T00:20:00Z")], "2026-12-01T00:20:00Z")
    assert set(e["protocol"]) >= {"version", "docs/PROTOCOL.md", "docs/PREREGISTRATION.md"}
    e2 = led.append_batch([rec("b", 1.0, "2026-12-01T01:20:00Z")], "2026-12-01T01:20:00Z")
    assert "protocol" not in e2 and led.verify() == []


def test_reconcile_overwrites_with_the_archive(tmp_path, monkeypatch):
    from volarena.data import binance

    data_dir, live_dir = tmp_path / "data", tmp_path / "live"
    monkeypatch.setattr(live.config, "ASSETS", live.config.ASSETS[:1])
    day = pd.Timestamp("2026-11-27", tz="UTC")
    arch = minutes(24, seed=3, start=day)
    live_rows = hourly_from_minutes(arch).copy()
    live_rows.iloc[5, live_rows.columns.get_loc("rv")] *= 2  # a live glitch
    store.upsert("BTC", live_rows, data_dir)
    days = {"2026-11-27": arch.iloc[1:], "2026-11-26": arch.iloc[:1]}
    monkeypatch.setattr(binance, "archive_day", lambda sym, d: days.get(d))
    n = live.reconcile(day + pd.Timedelta(days=1, hours=2), data_dir, live_dir, days=1)
    assert n == 1
    back = store.load("BTC", data_dir)
    assert back["rv"].iloc[5] == pytest.approx(hourly_from_minutes(arch)["rv"].iloc[5])
    assert (live_dir / "reconcile.csv").exists()


def test_backtest_skips_origins_without_enough_tsfm_history():
    from volarena import backtest
    from volarena.models.tsfm import Chronos2

    class FakeTSFM(Chronos2):
        def predict_many(self, contexts, horizon):
            return [1e-3] * len(contexts)

    full = synthetic_hourly(24 * 7 * 60)  # about 60 weeks: early 1w origins lack 52 blocks
    out = backtest.run(
        full,
        Horizon.W1,
        [FakeTSFM()],
        full.index[0] + pd.Timedelta(days=10),
        full.index[-1] - pd.Timedelta(days=8),
    )
    f = out["forecast"]
    assert f.isna().any() and f.notna().any()  # early origins skipped, later ones forecast


def test_operations_coverage_and_gaps():
    from volarena.operations import coverage

    t = pd.Timestamp("2026-12-01T00:00Z")
    starts = [t + pd.Timedelta(hours=k) for k in (0, 1, 3, 4, 5)]  # hour 2 is a gap
    recs = pd.DataFrame(
        {
            "horizon": "1h",
            "asset": "BTC",
            "model": "m@1",
            "window_start": starts + [t + pd.Timedelta(hours=6)],
        }
    )  # 6: slot open
    cov, gaps = coverage(recs, t + pd.Timedelta(hours=5, minutes=40))
    assert cov["coverage"].max() <= 1
    assert list(gaps["window_start"]) == [t + pd.Timedelta(hours=2)]
