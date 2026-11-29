import math

import numpy as np
import pandas as pd

from volarena import risk


def test_kupiec_hand_computed():
    hits = [1] * 5 + [0] * 95
    lr = -2 * (95 * math.log(0.99) + 5 * math.log(0.01) - 95 * math.log(0.95) - 5 * math.log(0.05))
    k = risk.kupiec_pof(hits, 0.01)
    assert abs(k["lr"] - lr) < 1e-9
    assert abs(k["lr"] - 8.258) < 0.01
    assert k["p"] < 0.01 and k["x"] == 5 and k["n"] == 100


def test_christoffersen_hand_computed():
    h = [0, 0, 1, 1, 0, 0, 0, 1, 0, 0]
    # transitions: 00:4 01:2 10:2 11:1 -> pi01=2/6, pi11=1/3, pi=3/9
    n00, n01, n10, n11 = 4, 2, 2, 1
    pi01, pi11, pi = 2 / 6, 1 / 3, 3 / 9
    ll0 = (n00 + n10) * math.log(1 - pi) + (n01 + n11) * math.log(pi)
    ll1 = (
        n00 * math.log(1 - pi01)
        + n01 * math.log(pi01)
        + n10 * math.log(1 - pi11)
        + n11 * math.log(pi11)
    )
    c = risk.christoffersen(h, 0.2)
    assert abs(c["lr_ind"] - (-2 * (ll0 - ll1))) < 1e-9
    assert abs(c["lr_cc"] - (c["lr_ind"] + risk.kupiec_pof(h, 0.2)["lr"])) < 1e-12


def test_z_values():
    assert abs(risk.z_value(0.99, "normal") - 2.3263) < 1e-3
    assert abs(risk.z_value(0.99, "t5") - 3.3649 * math.sqrt(3 / 5)) < 1e-3


def test_gaussian_calibrated_and_halved_rejected():
    rng = np.random.default_rng(1)
    n = 20000
    f = np.full(n, 4e-4)
    r = rng.normal(0, np.sqrt(f))
    ok = risk.var_backtest(r, f, 0.99, "normal")
    assert abs(ok["rate"] - 0.01) < 0.004
    assert ok["p"] > 0.01 and ok["p_ind"] > 0.01
    assert abs(ok["vt_vol"] - 1) < 0.03
    bad = risk.var_backtest(r, f / 2, 0.99, "normal")
    assert bad["p"] < 1e-6
    assert bad["vt_vol"] > 1.3


def test_window_returns_uses_exactly_24_hours():
    idx = pd.date_range("2024-01-01", periods=72, freq="h", tz="UTC")
    h = pd.DataFrame({"ret": np.arange(72, dtype=float), "valid": True}, index=idx)
    s = idx[10]
    r = risk.window_returns(h, [s])
    assert r.iloc[0] == sum(range(10, 34))
    h.loc[idx[33], "valid"] = False  # last hour of window invalid -> NaN
    assert np.isnan(risk.window_returns(h, [s]).iloc[0])
    h.loc[idx[34], "valid"] = False  # hour after window: irrelevant
    h.loc[idx[33], "valid"] = True
    assert risk.window_returns(h, [s]).iloc[0] == sum(range(10, 34))
    assert np.isnan(risk.window_returns(h, [idx[60]]).iloc[0])  # runs past the data


def test_quantile_calibration():
    rng = np.random.default_rng(2)
    n = 5000
    taus = risk.QUANTILE_LEVELS
    from scipy import stats

    q = [list(stats.norm.ppf(taus)) for _ in range(n)]
    realized = np.exp(rng.normal(size=n))
    c = risk.quantile_calibration(pd.DataFrame({"q": q, "realized": realized}))
    assert (abs(c["coverage"] - c["tau"]) < 0.03).all()
    assert len(risk.quantile_calibration(pd.DataFrame({"q": [], "realized": []}))) == 0
