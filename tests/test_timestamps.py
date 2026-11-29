import os
import shutil
from pathlib import Path

import pandas as pd
import pytest

from volarena import timestamps as ts

FIX = Path(__file__).parent / "fixtures" / "tsa"
DIGEST = "96f687521c17d8e9e09f64e50c299b924fc51bd3f93fdabd0ec1dc643487788e"
OTHER = "0" * 64


@pytest.mark.parametrize("tsa", ["freetsa", "digicert"])
def test_fixture_verifies_and_parses(tsa):
    p = FIX / f"fixture.{tsa}.tsr"
    assert ts.verify_token(p, DIGEST, tsa)
    g = ts.gen_time(p.read_bytes())
    assert g.tzinfo is not None and g.year == 2026


@pytest.mark.parametrize("tsa", ["freetsa", "digicert"])
def test_token_for_other_digest_fails(tsa):
    assert not ts.verify_token(FIX / f"fixture.{tsa}.tsr", OTHER, tsa)


def test_wrong_ca_fails():
    assert not ts.verify_token(FIX / "fixture.digicert.tsr", DIGEST, "freetsa")


def test_garbage_token_rejected(tmp_path):
    with pytest.raises(ValueError):
        ts.gen_time(b"not a token")
    bad = tmp_path / "x.tsr"
    bad.write_bytes(b"junk")
    assert not ts.verify_token(bad, DIGEST, "freetsa")


def test_proof_time_earliest_and_ignores_mismatch(tmp_path):
    d = tmp_path / "tsa"
    d.mkdir()
    for tsa in ts.TSAS:
        shutil.copy(FIX / f"fixture.{tsa}.tsr", d / f"7.{tsa}.tsr")
    entry = {"seq": 7, "hash": DIGEST}
    expected = min(ts.gen_time((d / f"7.{t}.tsr").read_bytes()) for t in ts.TSAS)
    assert ts.proof_time(tmp_path, entry) == expected
    assert ts.proof_time(tmp_path, {"seq": 7, "hash": OTHER}) is None
    assert ts.proof_time(tmp_path, {"seq": 8, "hash": DIGEST}) is None


def test_bad_digest_rejected():
    with pytest.raises(ValueError):
        ts.build_query("abc")


@pytest.mark.skipif(os.environ.get("VOLARENA_NET_TESTS") != "1", reason="network test")
def test_live_stamp_entry(tmp_path):
    entry = {"seq": 1, "hash": "ab" * 32}
    res = ts.stamp_entry(tmp_path, entry)
    assert not all(v.startswith("error") for v in res.values()), res
    t = ts.proof_time(tmp_path, entry)
    assert t is not None
    assert abs(pd.Timestamp.now(tz="UTC") - t) < pd.Timedelta(minutes=5)
