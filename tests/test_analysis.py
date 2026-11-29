import numpy as np
import pandas as pd
import pytest

from volarena import analysis as A
from volarena.report import gap_did


def _losses(n=400, seed=0, shift=0.0):
    rng = np.random.default_rng(seed)
    base = rng.gamma(2.0, 0.5, n)
    return base * (1 + shift), base


def test_dm_detects_clear_difference():
    rng = np.random.default_rng(1)
    lb = rng.gamma(2.0, 0.5, 300)
    la = lb + 0.3 + rng.normal(0, 0.05, 300)
    r = A.dm_test(la, lb, 24, step=24)
    assert r.p_value < 1e-6 and r.mean_diff > 0


def test_dm_null_not_rejected():
    rng = np.random.default_rng(2)
    r = A.dm_test(rng.normal(size=300), rng.normal(size=300), 24, step=24)
    assert r.p_value > 0.01


def test_hac_floor_at_1h():
    assert A.hac_lag(100, 1, 1) == 24
    assert A.hac_lag(100, 1, 7) == 4  # ceil(24/7); plain rule gives 4 too
    assert A.hac_lag(100, 1, 24) == 4
    assert A.hac_lag(10000, 1, 1) == max(int(4 * 100 ** (2 / 9)), 24)
    assert A.hac_lag(100, 24, 24) == 4  # plain rule at 1d
    assert A.hac_lag(100, 24, 1) == 23  # overlapping windows: h-1
    assert A.hac_lag(100, 168, 24) == 6


def test_tost_identical_and_gap():
    la, lb = _losses()
    same = A.tost_equivalence(lb, lb, reps=500)
    assert same["equivalent"]
    gap = A.tost_equivalence(la * 1.2 / 1.0, lb, reps=500)  # 20 % gap, la = lb * 1.2
    assert not gap["equivalent"] and gap["ci_lo"] > 0.05
    near = A.tost_equivalence(lb * 1.01, lb, reps=500)
    assert near["equivalent"] and near["p"] < 0.05


def test_holm_hand_computation():
    adj = A.holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": float("nan")})
    assert adj["a"] == pytest.approx(0.03)  # 3 * 0.01
    assert adj["c"] == pytest.approx(0.06)  # 2 * 0.03
    assert adj["b"] == pytest.approx(0.06)  # max(0.06, 0.04)
    assert np.isnan(adj["d"])
    assert A.holm({"x": 0.9, "y": 0.8}) == {"x": 1.0, "y": 1.0}


def test_pooled_dm_averages_differential():
    rng = np.random.default_rng(3)
    idx = pd.date_range("2025-01-01", periods=200, freq="D", tz="UTC")
    la = {a: pd.Series(rng.gamma(2, 1, 200), idx) for a in "XYZ"}
    lb = {a: pd.Series(rng.gamma(2, 1, 200), idx) for a in "XYZ"}
    lb["Z"] = lb["Z"].iloc[10:]  # common windows only
    out = A.pooled_dm(la, lb, 24, 24, reps=200)
    d = pd.concat({a: (la[a] - lb[a]).dropna() for a in "XYZ"}, axis=1, join="inner").mean(axis=1)
    assert out["n"] == 190
    ref = A.dm_test(d.to_numpy(), np.zeros(len(d)), 24, 24)
    assert out["dm"].stat == pytest.approx(ref.stat)


def test_patton_family_zero_at_perfect_forecast():
    y = np.array([1.0, 2.0, 3.0])
    for b in (-2, -1, 0):
        assert np.allclose(A.patton_loss(y, y, b), 0)
        assert (A.patton_loss(y, y * 1.5, b) > 0).all()
    assert np.allclose(A.patton_loss(y, y * 2, 0), 0.5 * (y - 2 * y) ** 2)


def test_samples_boundaries():
    ws = pd.to_datetime(
        ["2020-12-31", "2021-01-01", "2025-10-29", "2025-10-30", "2026-11-28", "2026-11-29"],
        utc=True,
    )
    df = pd.DataFrame({"window_start": ws, "v": range(6)})
    s = A.samples(df, "chronos-2@1", "2025-10-30")
    assert list(s["BT"]["v"]) == [1, 2]
    assert list(s["PR"]["v"]) == [3, 4]
    assert A.release_date("chronos-2@1") == pd.Timestamp("2025-10-30", tz="UTC")
    assert A.release_date("timesfm-2.5") == pd.Timestamp("2025-10-01", tz="UTC")
    assert A.release_date("tirex@1") == pd.Timestamp("2025-05-26", tz="UTC")


def _two_model_df(n, start, seed):
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=n, freq="D", tz="UTC")
    la, lb = rng.gamma(2, 0.5, n), rng.gamma(2, 0.5, n)
    rows = []
    for m, loss in (("tsfm@1", la), ("bench@1", lb)):
        rows.append(pd.DataFrame({"window_start": idx, "model": m, "qlike": loss}))
    return pd.concat(rows)


def test_placebo_near_zero_stationary():
    a = _two_model_df(1000, "2021-01-01", 4)
    b = _two_model_df(1000, "2024-01-01", 5)
    g = gap_did(a, b, "tsfm@1", "bench@1", block=10, reps=500)
    assert g["ci_lo"] < 0 < g["ci_hi"]
    assert abs(g["did"]) < 0.15


def test_stress_flags_ex_ante_uses_closed_windows_only():
    idx = pd.date_range("2025-01-01", periods=120, freq="D", tz="UTC")
    real = np.ones(120)
    real[60:] = 100.0  # shock from day 60
    fc = np.full(120, 2.0)
    fc[61] = 1000.0
    h = pd.DataFrame({"window_start": idx, "forecast": fc, "realized": real})
    fl = A.stress_flags(h, 24, idx)
    assert not fl["valid"].iloc[:30].any()
    assert bool(fl["stress"].iloc[61])  # forecast above p90 of the (all 1.0) past
    # window 60 closes at day 61 start: it is NOT in the threshold set for S=day 60
    assert fl["threshold"].iloc[60] == pytest.approx(1.0)


def test_stress_did_detects_degradation():
    rng = np.random.default_rng(6)
    n = 600
    st = rng.random(n) < 0.15
    lb = rng.gamma(4, 0.25, n)
    la = lb.copy() * 1.0
    la[st] *= 3.0
    r = A.stress_did(la, lb, st, block=5, reps=300)
    assert r["did"] > 0.5 and r["ci_lo"] > 0


def test_analyze_end_to_end(tmp_path):
    rng = np.random.default_rng(7)
    idx = pd.date_range("2025-09-01", periods=240, freq="D", tz="UTC")
    for asset in ("BTC", "ETH"):
        rows = []
        y = rng.gamma(4, 0.25, len(idx)) * 1e-3
        for m, fam, noise in (
            ("log-har@1", "econometric", 0.3),
            ("chronos-2@1", "tsfm-zero-shot", 0.3),
        ):
            f = y * np.exp(rng.normal(0, noise, len(idx)))
            x = y / f
            rows.append(
                pd.DataFrame(
                    {
                        "window_start": idx,
                        "model": m,
                        "family": fam,
                        "forecast": f,
                        "realized": y,
                        "qlike": x - np.log(x) - 1,
                        "mse": (y - f) ** 2,
                    }
                )
            )
        pd.concat(rows).to_csv(tmp_path / f"bt_{asset}_1d.csv", index=False)
    t = A.analyze(tmp_path, ["1d"], ["BTC", "ETH"], "PR", reps=100, mcs=False)
    main = t["main"]
    assert set(main["asset"]) == {"BTC", "ETH", "pooled"}
    assert (main["status"] == "exploratory (seen before freeze)").all()
    assert main["dm_p_holm"].ge(main["dm_p"]).all()
    assert "Main" in A.to_markdown(t)


def test_pair_is_empty_when_a_model_is_missing_for_an_asset():
    import pandas as pd

    from volarena.analysis import _pair

    df = pd.DataFrame(
        {
            "window_start": ["a", "b"],
            "model": ["log-har@1"] * 2,
            "qlike": [0.1, 0.2],
            "forecast": [1.0, 1.0],
            "realized": [1.0, 1.0],
        }
    )
    assert _pair(df, "moirai-2@1", "log-har@1").empty


def test_step_hours_is_resolution_independent():
    import pandas as pd

    from volarena.analysis import _step_hours

    weekly = pd.date_range("2025-11-03", periods=10, freq="7D", tz="UTC")
    for idx in (weekly, weekly.astype(str), weekly.as_unit("s"), weekly.as_unit("us")):
        assert _step_hours(pd.Index(idx)) == 168.0
    daily = pd.date_range("2025-11-01", periods=10, freq="D", tz="UTC").astype(str)
    assert _step_hours(pd.Index(daily)) == 24.0
