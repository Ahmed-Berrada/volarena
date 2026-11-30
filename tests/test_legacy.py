import numpy as np
import pytest

from volarena.models import legacy
from volarena.windows import Horizon


def test_serialization_round_trip(monkeypatch):
    seen = {}

    def fake_run(cmd, env, capture_output, text, timeout=None):
        z = np.load(cmd[-2])
        seen["lens"], seen["flat"] = z["lens"], z["flat"]
        seen["steps"], seen["meta"] = int(z["steps"]), str(z["meta"])
        np.savez(cmd[-1], mu=np.zeros((len(z["lens"]), int(z["steps"]))))

        class R:
            returncode = 0
            stderr = ""

        return R()

    monkeypatch.setattr(legacy.subprocess, "run", fake_run)
    cs = [np.arange(5, dtype=np.float32), np.arange(3, dtype=np.float32)]
    out = legacy.run_infer("ttm", cs, 2, {"a": 1})
    assert out["mu"].shape == (2, 2)
    assert seen["lens"].tolist() == [5, 3] and seen["steps"] == 2
    parts = np.split(seen["flat"], np.cumsum(seen["lens"])[:-1])
    assert all(np.array_equal(a, b) for a, b in zip(parts, cs, strict=True))
    assert '"a": 1' in seen["meta"]


def test_ttm_mean_handling(monkeypatch):
    t = legacy.TTM()
    monkeypatch.setattr(t, "_mu", lambda c, h: np.array([0.0, 1.0]))
    res = t.predict_many_with_q([np.zeros(3), np.zeros(3)], Horizon.D1)
    assert res[0][1] is None
    assert res[0][0] == pytest.approx(np.exp(legacy.TTM.S2[Horizon.D1] / 2))
    assert res[1][0] == pytest.approx(np.exp(1 + legacy.TTM.S2[Horizon.D1] / 2))
    assert t.predict_many([np.zeros(3)], Horizon.W1)[0] > 0


def test_metadata():
    assert legacy.Moirai2.family == legacy.TTM.family == "tsfm-zero-shot"
    assert len(legacy.Moirai2.revision) == 40
    assert all(len(v) == 40 for v in legacy.TTM.revisions.values())


@pytest.mark.skipif(not legacy.env_ready("moirai"), reason="legacy/moirai env missing")
def test_moirai_integration():
    c = np.log(np.abs(np.random.default_rng(0).normal(1, 0.2, 300)) + 0.1).astype(np.float32)
    f = legacy.Moirai2().predict_many([c], Horizon.D1)[0]
    assert np.isfinite(f) and f > 0


@pytest.mark.skipif(not legacy.env_ready("ttm"), reason="legacy/ttm env missing")
def test_ttm_integration():
    c = np.log(np.abs(np.random.default_rng(0).normal(1, 0.2, 300)) + 0.1).astype(np.float32)
    f = legacy.TTM().predict_many([c], Horizon.W1)[0]
    assert np.isfinite(f) and f > 0


def test_a_timeout_trips_the_breaker(monkeypatch):
    import subprocess

    import pytest

    from volarena.models import legacy

    calls = []

    def hang(*a, **k):
        calls.append(1)
        raise subprocess.TimeoutExpired(cmd="infer", timeout=1)

    monkeypatch.setattr(legacy, "_TRIPPED", set())
    monkeypatch.setattr(legacy.subprocess, "run", hang)
    ctx = [np.zeros(10, dtype=np.float32)]
    with pytest.raises(RuntimeError, match="timed out"):
        legacy.run_infer("moirai", ctx, 1, {})
    with pytest.raises(RuntimeError, match="skipped"):
        legacy.run_infer("moirai", ctx, 1, {})
    assert len(calls) == 1  # the second call never reached subprocess
