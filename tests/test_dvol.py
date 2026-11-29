"""Offline tests for the DVOL benchmark (ADR-014)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from volarena.data import deribit
from volarena.models import dvol as dv
from volarena.models.dvol import Dvol, vrp_sign_hit
from volarena.windows import Horizon

FIX = Path(__file__).parent / "fixtures" / "deribit" / "vol_index_eth_3600.json"
S = pd.Timestamp("2024-03-10 00:00", tz="UTC")


def table(start: str, values) -> pd.DataFrame:
    idx = pd.date_range(start, periods=len(values), freq="h", tz="UTC", name="ts")
    return pd.DataFrame({"dvol": values}, index=idx)


def hist_for(s: pd.Timestamp, asset="BTC") -> pd.DataFrame:
    idx = pd.date_range(end=s - pd.Timedelta(hours=2), periods=48, freq="h", tz="UTC")
    h = pd.DataFrame({"rv": 1e-4}, index=idx)
    h.attrs["asset"] = asset
    return h


@pytest.fixture
def root(tmp_path):
    return tmp_path


def test_conversion_formula():
    assert dv.implied_variance(60.0, 24) == pytest.approx(0.36 * 24 / 8760)
    assert dv.implied_variance(50.0, 168) == pytest.approx(0.25 * 168 / 8760)
    assert dv.implied_variance(80.0, 1) == pytest.approx(0.64 / 8760)


def test_predict_uses_last_print_at_cutoff_not_later(root):
    # hours up to S-2h hold 50; the hour S-1h (known at S) and later hold 200
    t = table("2024-03-01", [50.0] * (24 * 9 + 22) + [200.0] * 40)
    assert t.index[23 + 24 * 8 - 1] < S
    deribit.upsert("BTC", t, root)
    cutoff = S - pd.Timedelta(hours=1)
    last_ok = t.loc[: cutoff - pd.Timedelta(hours=1)]
    assert last_ok["dvol"].iloc[-1] == 50.0  # row S-2h is the last known at S-1h
    f = Dvol(root=root).predict(hist_for(S), None, Horizon.D1)
    assert f == pytest.approx(dv.implied_variance(50.0, 24))


def test_print_after_cutoff_is_ignored(root):
    # rows up to S-2h (known at the cutoff S-1h) are usable; S-1h and S are not
    t = table("2024-03-09", [50.0] * 22 + [90.0])  # last row 03-09 22:00 = S-2h
    later = table(str(S - pd.Timedelta(hours=1)), [999.0, 999.0])
    deribit.upsert("BTC", pd.concat([t, later]), root)
    f = Dvol(root=root).predict(hist_for(S), None, Horizon.H1)
    assert f == pytest.approx(dv.implied_variance(90.0, 1))  # row S-2h, not the 999 rows


def test_staleness_raises(root):
    # cutoff S-1h; last row S-6h is known at S-5h: age 4 h > 3 h -> raise
    deribit.upsert("BTC", table("2024-03-09", [50.0] * 19), root)  # last ts 18:00 = S-6h
    with pytest.raises(ValueError, match="stale"):
        Dvol(root=root).predict(hist_for(S), None, Horizon.D1)
    deribit.upsert("BTC", table("2024-03-09 19:00", [50.0]), root)  # last ts S-5h: age 3 h, ok
    assert Dvol(root=root).predict(hist_for(S), None, Horizon.D1) > 0


def test_last_print_boundary(root):
    deribit.upsert("BTC", table("2024-03-09", [50.0] * 20 + [51.0]), root)  # last ts S-4h
    cutoff = S - pd.Timedelta(hours=1)
    when, val = dv.last_print(deribit.load("BTC", root), cutoff)
    assert val == 51.0 and when == S - pd.Timedelta(hours=3)


def test_sol_not_implemented_and_missing_asset(root):
    with pytest.raises(NotImplementedError):
        Dvol(root=root).predict(hist_for(S, "SOL"), None, Horizon.D1)
    h = hist_for(S)
    h.attrs.clear()
    with pytest.raises(ValueError):
        Dvol(root=root).predict(h, None, Horizon.D1)


def test_model_metadata():
    m = Dvol()
    assert (m.name, m.family, m.version, m.id) == ("dvol", "implied", "1", "dvol@1")
    assert set(m.horizons) == set(Horizon)


def test_monthly_store_round_trip(root):
    t = table("2024-01-31 22:00", [40.5, 41.25, 42.0, 43.125, 44.0])  # spans a month end
    assert deribit.upsert("ETH", t, root) == 5
    assert sorted(p.name for p in (root / "ETH").glob("*.csv")) == ["2024-01.csv", "2024-02.csv"]
    back = deribit.load("ETH", root)
    pd.testing.assert_frame_equal(back, t, check_freq=False)
    # overwrite wins, idempotent
    deribit.upsert("ETH", table("2024-02-01", [99.0]), root)
    assert deribit.load("ETH", root).loc["2024-02-01 00:00", "dvol"] == 99.0
    assert len(deribit.load("ETH", root)) == 5


def test_parse_recorded_response():
    res = json.loads(FIX.read_text())["result"]
    df = deribit.parse(res)
    assert list(df.columns) == ["dvol"]
    assert df.index[0] == pd.Timestamp("2023-11-14 22:00", tz="UTC")
    assert df["dvol"].iloc[0] == pytest.approx(61.56)  # candle close
    assert df["dvol"].iloc[-1] == pytest.approx(58.43)
    assert len(df) == 6 and df.index.is_monotonic_increasing
    assert deribit.hourly_table(df).equals(df)


def test_backfill_paginates(monkeypatch):
    calls = []
    t0 = int(pd.Timestamp("2024-01-01", tz="UTC").timestamp() * 1000)
    h = deribit.HOUR_MS

    def fake_get(**p):
        calls.append(p["end_timestamp"])
        end = p["end_timestamp"]
        n = 5 if len(calls) == 1 else 3
        data = [[end - i * h, 1, 1, 1, 50.0 + i] for i in range(n)][::-1]
        return {"data": data, "continuation": end - n * h if len(calls) == 1 else None}

    monkeypatch.setattr(deribit, "_get", fake_get)
    monkeypatch.setattr(deribit.time, "sleep", lambda s: None)
    start = pd.Timestamp(t0, unit="ms", tz="UTC")
    df = deribit.backfill("BTC", start, start + pd.Timedelta(hours=10))
    assert len(calls) == 2 and calls[1] == calls[0] - 5 * h
    assert len(df) == 8 and df.index.is_monotonic_increasing
    with pytest.raises(ValueError):
        deribit.backfill("SOL", "2024-01-01", "2024-01-02")


def test_vrp_sign_hit():
    df = pd.DataFrame({"forecast": [2.0, 1.0, 3.0, np.nan], "realized": [1.0, 2.0, 1.0, 1.0]})
    assert vrp_sign_hit(df) == pytest.approx(2 / 3)
