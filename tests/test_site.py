"""Static site: empty state, populated state, upcoming panel, API index, no external loads."""

from __future__ import annotations

import json
import re

import pandas as pd
import pytest
from test_core import synthetic_hourly

from volarena import live, site
from volarena.data import store
from volarena.ledger import Ledger
from volarena.models import baseline_models
from volarena.windows import Horizon


def _no_external_loads(page: str) -> None:
    assert "<script" not in page
    assert not re.search(r"<link[^>]+href=['\"]?https?:", page)
    assert not re.search(r"<img[^>]+src=['\"]?https?:", page)
    assert not re.search(r"url\(\s*['\"]?https?:", page)
    assert "@import" not in page


def test_empty_state(tmp_path):
    live_dir, site_dir = tmp_path / "live", tmp_path / "site"
    site.build(pd.Timestamp("2026-11-29 12:00", tz="UTC"), live_dir, site_dir)
    page = (site_dir / "index.html").read_text()
    assert "<title>VolArena</title>" in page
    assert "No scored windows yet" in page
    assert "Committed, not yet scored" in page
    assert "How to verify" in page and "openssl ts -verify" in page
    _no_external_loads(page)
    api = json.loads((site_dir / "api.json").read_text())
    assert api["schema_version"] == site.API_SCHEMA_VERSION
    assert api["ledger_entries"] == 0 and api["chain_head"] is None
    assert set(api["files"]) >= {
        "hourly",
        "forecasts",
        "ledger",
        "tsa",
        "proofs",
        "scores",
        "reconcile",
    }
    assert json.loads((site_dir / "leaderboard.json").read_text())["rows"] == []


@pytest.fixture
def populated(tmp_path, monkeypatch):
    """40 hourly windows issued and scored for BTC, plus one committed window still open."""
    data_dir, live_dir = tmp_path / "data", tmp_path / "live"
    monkeypatch.setattr(live.config, "ASSETS", live.config.ASSETS[:1])
    full = synthetic_hourly(24 * 40)
    store.upsert("BTC", full, data_dir)
    start = full.index[-1] - pd.Timedelta(hours=60)
    for k in range(40):
        s = Horizon.H1.floor(start + pd.Timedelta(hours=k))
        live.issue(s - pd.Timedelta(minutes=30), live_dir, data_dir, baseline_models()[:3])
    now = full.index[-1] + pd.Timedelta(hours=1)
    live.score(now, live_dir, data_dir)
    # A window that opens after ``now``: committed, not yet scored.
    nxt = Horizon.H1.floor(now) + pd.Timedelta(hours=1)
    live.issue(nxt - pd.Timedelta(minutes=30), live_dir, data_dir, baseline_models()[:3])
    entries = Ledger(live_dir).entries()
    pd.DataFrame(
        {"seq": [e["seq"] for e in entries], "proof_time": [e["issued_at"] for e in entries]}
    ).to_csv(live_dir / "proofs.csv", index=False)
    return live_dir, now, nxt


def test_populated_state(populated, tmp_path):
    live_dir, now, nxt = populated
    site_dir = tmp_path / "site"
    site.build(nxt - pd.Timedelta(minutes=20), live_dir, site_dir)
    page = (site_dir / "index.html").read_text()
    _no_external_loads(page)
    # Leaderboard table with ranks and families.
    assert "BTC · 1h" in page and "har@1" in page and "<table>" in page
    assert "fam-econometric" in page and "fam-naive" in page
    # Chart once there are at least 10 common windows.
    assert "<svg" in page and "Cumulative mean QLIKE" in page
    # Upcoming panel shows the committed window and annualised vol values.
    assert "opens in" in page and f"{nxt:%H:%M}" in page and "Timestamped" in page
    rec = next(
        r for r in Ledger(live_dir).records() if r["window_start"].startswith(f"{nxt:%Y-%m-%dT%H}")
    )
    assert f"{site.annualised_vol(rec['forecast'], '1h'):.1f}" in page
    assert len(page.encode()) < 200_000

    lb = json.loads((site_dir / "leaderboard.json").read_text())["rows"]
    assert {r["model"] for r in lb} == {"rw@1", "ewma@1", "har@1"}
    assert all(r["n"] >= 10 for r in lb if r["horizon"] == "1h")
    api = json.loads((site_dir / "api.json").read_text())
    assert api["ledger_entries"] == len(Ledger(live_dir).entries())
    assert api["files"]["ledger"]["url"].startswith("https://raw.githubusercontent.com/")


def test_chart_needs_ten_windows(populated):
    live_dir, _, _ = populated
    scores = pd.read_csv(live_dir / "scores.csv")
    few = scores[scores["window_start"].isin(sorted(scores["window_start"].unique())[:5])]
    lb = site.leaderboard(few).query("horizon == '1h'")
    assert site.chart(few, lb, "BTC", "1h") == ""
    lb_all = site.leaderboard(scores).query("horizon == '1h'")
    assert site.chart(scores, lb_all, "BTC", "1h").startswith("<figure")


def test_annualised_vol():
    # 1 % hourly vol -> 0.01 * sqrt(8760) = 93.6 % a year.
    assert site.annualised_vol(1e-4, "1h") == pytest.approx(93.59, abs=0.01)
    assert site.annualised_vol(24e-4, "1d") == pytest.approx(93.59, abs=0.01)


def test_results_link(tmp_path, monkeypatch):
    doc = tmp_path / "results-v1.md"
    monkeypatch.setattr(site, "RESULTS_V1", doc)
    assert "results-v1.md" not in site._results_html()
    doc.write_text("# results")
    assert "blob/main/docs/results-v1.md" in site._results_html()
