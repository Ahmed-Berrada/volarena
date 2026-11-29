import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from volarena import sequential as S

ROOT = Path(__file__).resolve().parents[1]
START = pd.Timestamp("2026-11-29", tz="UTC")


def _power_study():
    spec = importlib.util.spec_from_file_location("power_study", ROOT / "scripts/power_study.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write(path, days, effect=0.0, seed=0, noise=0.15, extra_rows=False):
    """Hourly 1h scores for 3 TSFMs + benchmark on 3 assets; TSFM loss = bench * exp(effect)
    * lognormal noise."""
    rng = np.random.default_rng(seed)
    n = 24 * days
    ws = pd.date_range(START, periods=n, freq="1h")
    rows = []
    for asset in S.ASSETS:
        base = rng.gamma(2.0, 0.5, n)
        series = {"log-har-s@1": base}
        for ts in S.TSFMS:
            series[f"{ts}@1"] = base * np.exp(
                effect - noise**2 / 2 + noise * rng.standard_normal(n)
            )
        for m, q in series.items():
            rows.append(
                pd.DataFrame(
                    {
                        "model": m,
                        "asset": asset,
                        "horizon": "1h",
                        "window_start": ws.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "window_end": (ws + pd.Timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "qlike": q,
                        "status": "ok",
                        "final": True,
                    }
                )
            )
    df = pd.concat(rows)
    if extra_rows:
        junk = df.sample(frac=0.3, random_state=1).copy()
        junk["qlike"] = 1e3
        a = junk.copy()
        a["status"] = "missing"
        b = junk.copy()
        b["final"] = False
        c = junk.copy()
        c["horizon"] = "1d"
        df = pd.concat([df, a, b, c])
    df.to_csv(path, index=False)
    return path


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(S, "NSIM", 100_000)


def test_boundaries_match_power_study():
    ps = _power_study()
    dl = ps.look_days(365)
    assert dl == S.look_days(365) == [90, 120, 150, 180, 210, 240, 270, 300, 330, 365]
    al = 0.05 / 9
    c, e = S.boundaries(dl, 365, al, nsim=200_000)
    c_ref, _ = ps.ld_obf(np.array(dl) / 365, al, 200_000)
    e_ref, _ = ps.ld_obf(np.array(dl) / 365, 2 * al, 200_000)
    assert np.allclose(c, c_ref) and np.allclose(e, e_ref)


def test_boundaries_match_documented_table():
    dl = S.look_days(365)
    c, _ = S.boundaries(dl, 365, 0.05 / 9, nsim=1_000_000)
    assert c[0] == pytest.approx(5.58, abs=0.03)
    assert c[-1] == pytest.approx(2.87, abs=0.03)


def test_no_confirmatory_decision_before_day_90(tmp_path):
    f = _write(tmp_path / "s.csv", 60, effect=-0.5)
    r = S.look(f, "2027-01-20T00:00:00Z")
    assert r["status"] == "no confirmatory look before 2027-02-27"
    assert "rows" not in r and r["descriptive"]
    assert "NON-CONFIRMATORY" in S.to_markdown(r)
    assert S.look(f, "2027-02-26T23:00:00Z")["status"].startswith("no confirmatory")


def test_large_effect_rejects_early(tmp_path):
    f = _write(tmp_path / "s.csv", 125, effect=-0.3)
    r = S.look(f, "2027-04-05T00:00:00Z")
    assert r["look_day"] == 120
    assert r["status"] == "confirmatory look"
    assert {x["decision"] for x in r["rows"]} == {"reject (TSFM better)"}
    assert all(x["rejected_day"] == 90 for x in r["rows"] if not x["pooled"])
    assert r["n_rejected"] == 9
    assert "reject (TSFM better)" in S.to_markdown(r)
    assert S.to_json(r)


def test_equivalence_at_zero_effect(tmp_path):
    f = _write(tmp_path / "s.csv", 125, effect=0.0, seed=3)
    r = S.look(f, "2027-04-05T00:00:00Z")
    assert {x["decision"] for x in r["rows"]} <= {"equivalent at 0.10", "equivalent at 0.05"}
    assert any(x["decision"].startswith("equivalent") for x in r["rows"])


def test_continue_when_noisy(tmp_path):
    f = _write(tmp_path / "s.csv", 95, effect=0.0, seed=4, noise=1.5)
    r = S.look(f, "2027-03-01T00:00:00Z")
    assert r["look_day"] == 90
    assert {x["decision"] for x in r["rows"]} == {"continue"}


def test_only_final_ok_1h_rows_used(tmp_path):
    clean = _write(tmp_path / "a.csv", 95, effect=0.0, seed=5)
    dirty = _write(tmp_path / "b.csv", 95, effect=0.0, seed=5, extra_rows=True)
    a, b = S.look(clean, "2027-03-01T00:00:00Z"), S.look(dirty, "2027-03-01T00:00:00Z")
    assert [x["n"] for x in a["rows"]] == [x["n"] for x in b["rows"]]
    assert [x["theta"] for x in a["rows"]] == [x["theta"] for x in b["rows"]]
    assert a["rows"][0]["n"] == 24 * 90  # only windows ended by the look date


def test_holm_passing_three_hypotheses():
    p = {"a": 0.01, "b": 0.02, "c": 0.04}

    def test(h, level):
        return p[h] <= level

    rej, level = S.holm_pass(p, test, 0.05)
    # a at 0.05/3, then b at 0.05/2 = 0.025, then c at 0.05 is 0.04 <= 0.05
    assert rej == {"a", "b", "c"} and level == 0.05
    q = {"a": 0.01, "b": 0.024, "c": 0.2}
    rej, level = S.holm_pass(q, lambda h, lv: q[h] <= lv, 0.05)
    assert rej == {"a", "b"} and level == 0.05  # c = 0.2 never passes
    q = {"a": 0.02, "b": 0.03, "c": 0.04}
    rej, _ = S.holm_pass(q, lambda h, lv: q[h] <= lv, 0.05)
    assert rej == set()
