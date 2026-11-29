import importlib.util
import os
from statistics import NormalDist

import numpy as np
import pandas as pd
import pytest

from volarena.models import tsfm
from volarena.models.tsfm import NATIVE_Q, context, mean_from_quantiles
from volarena.windows import Horizon

SLOW = os.environ.get("VOLARENA_TSFM_SLOW") == "1"


def frame(n, seed=0, nan_idx=()):
    rng = np.random.default_rng(seed)
    rv = np.exp(rng.normal(-9, 0.5, n))
    rv[list(nan_idx)] = np.nan
    idx = pd.date_range("2021-01-01", periods=n, freq="h", tz="UTC")
    return pd.DataFrame({"rv": rv, "valid": ~np.isnan(rv)}, index=idx)


@pytest.mark.parametrize("mu,sigma", [(-8.0, 0.2), (-8.0, 0.3), (-5.0, 0.5), (-5.0, 1.0)])
@pytest.mark.parametrize("levels", [tsfm.NATIVE_Q, [0.01, 0.05, *tsfm.NATIVE_Q, 0.95, 0.99]])
def test_mean_from_quantiles_lognormal(mu, sigma, levels):
    q = [mu + sigma * NormalDist().inv_cdf(u) for u in levels]
    truth = np.exp(mu + sigma**2 / 2)
    assert mean_from_quantiles(levels, q) == pytest.approx(truth, rel=0.005)


def test_mean_from_quantiles_wide_is_close():
    # Wide predictive spreads: linear interpolation of the convex normal quantile function
    # and the 0.05 % grid cut-off bias the mean by ~1-2 %. Inherent to ADR-009, bounded here.
    levels = [0.01, 0.05, *NATIVE_Q, 0.95, 0.99]
    q = [-5 + 0.8 * NormalDist().inv_cdf(u) for u in levels]
    assert mean_from_quantiles(levels, q) == pytest.approx(np.exp(-5 + 0.32), rel=0.005)


def test_context_1h():
    f = frame(5000)
    c = context(f, Horizon.H1)
    assert c.dtype == np.float32 and c.ndim == 1 and len(c) == 2048
    np.testing.assert_allclose(c, np.log(f["rv"].to_numpy()[-2048:]), rtol=1e-5)


def test_context_1d_blocks_end_at_cutoff():
    f = frame(24 * 1100 + 7)
    c = context(f, Horizon.D1)
    assert len(c) == 1024
    last = f["rv"].to_numpy()[-24:].sum()  # last block ends at the last row
    assert c[-1] == pytest.approx(np.log(last), rel=1e-5)


def test_context_1w_direct_168h_blocks():
    f = frame(168 * 300 + 50)
    c = context(f, Horizon.W1)
    assert len(c) == 256
    rv = f["rv"].to_numpy()
    assert c[-1] == pytest.approx(np.log(rv[-168:].sum()), rel=1e-5)
    assert c[-2] == pytest.approx(np.log(rv[-336:-168].sum()), rel=1e-5)
    assert tsfm.steps(Horizon.W1) == 1


def test_context_1w_minimum_blocks():
    assert len(context(frame(168 * 52), Horizon.W1)) == 52
    with pytest.raises(ValueError):
        context(frame(168 * 51 + 100), Horizon.W1)


def test_block_rescaling_and_nan():
    f = frame(24 * 40, nan_idx=[24 * 39 + 1, 24 * 39 + 2, 24 * 39 + 3])  # 21/24 valid
    rv = f["rv"].to_numpy()
    c = context(f, Horizon.D1)
    expect = np.nansum(rv[-24:]) * 24 / 21
    assert c[-1] == pytest.approx(np.log(expect), rel=1e-5)
    # 19/24 valid -> NaN -> interpolated between neighbours in log space
    nan_idx = [24 * 39 + k for k in range(5)]
    f = frame(24 * 40, nan_idx=nan_idx)
    c = context(f, Horizon.D1)
    assert np.isfinite(c).all()
    assert c[-1] == pytest.approx(c[-2])  # trailing invalid block held flat (no look-ahead)
    # 1w thresholds: 140 of 168 valid is kept, 139 is not
    g = frame(168 * 60, nan_idx=range(168 * 59, 168 * 59 + 28))
    assert context(g, Horizon.W1)[-1] == pytest.approx(
        np.log(np.nansum(g["rv"].to_numpy()[-168:]) * 168 / 140), rel=1e-5
    )
    g = frame(168 * 60, nan_idx=range(168 * 59, 168 * 59 + 29))
    assert context(g, Horizon.W1)[-1] == pytest.approx(context(g, Horizon.W1)[-2])


@pytest.mark.parametrize("h", list(Horizon))
def test_no_look_ahead(h):
    f = frame(168 * 300)
    cut = 168 * 280 + 5
    a = context(f.iloc[:cut], h)
    g = f.copy()
    g.iloc[cut:, 0] = 1e3  # change the future
    np.testing.assert_array_equal(a, context(g.iloc[:cut], h))


def test_model_attributes():
    for cls in (tsfm.Chronos2, tsfm.TimesFM25, tsfm.TiRex):
        m = cls()
        assert m.family == "tsfm-zero-shot" and m.version == "1" and m.batched
        assert m.revision and m.checkpoint and m.released
        assert set(m.horizons) == set(Horizon)


def _have(*mods):
    return all(importlib.util.find_spec(m) for m in mods)


@pytest.mark.skipif(not SLOW, reason="loads weights; set VOLARENA_TSFM_SLOW=1")
@pytest.mark.skipif(not _have("chronos", "timesfm", "tirex"), reason="tsfm group missing")
@pytest.mark.parametrize("cls", [tsfm.Chronos2, tsfm.TimesFM25, tsfm.TiRex])
def test_models_real(cls):
    f = frame(168 * 300)
    m = cls()
    ctx = [context(f, Horizon.D1)]
    before = ctx[0].copy()
    ((fc, q),) = m.predict_many_with_q(ctx, Horizon.D1)
    np.testing.assert_array_equal(ctx[0], before)  # input unchanged
    assert fc > 0 and len(q) == len(NATIVE_Q) and q == sorted(q)
    assert m.predict_many(ctx, Horizon.D1)[0] == pytest.approx(fc)
