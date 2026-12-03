"""Static site: empty state, populated state, upcoming panel, API index, no external loads."""

from __future__ import annotations

import json
import re

import numpy as np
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
    for tag in re.findall(r"<link[^>]+>", page):  # rel=canonical names a URL, loads nothing
        if "rel='canonical'" not in tag:
            assert not re.search(r"href=['\"]?https?:", tag), tag
    assert not re.search(r"<img[^>]+src=['\"]?https?:", page)
    assert not re.search(r"url\(\s*['\"]?https?:", page)
    assert "@import" not in page


def test_empty_state(tmp_path):
    live_dir, site_dir = tmp_path / "live", tmp_path / "site"
    site.build(pd.Timestamp("2026-11-29 12:00", tz="UTC"), live_dir, site_dir)
    page = (site_dir / "index.html").read_text()
    assert "<title>VolArena: live volatility-forecast benchmark</title>" in page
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
    assert "BTC · 1h" in page and "<td class='l'>har" in page and "<table>" in page
    assert "har@1" not in page  # display names drop the version; the API keeps the ids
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


# --- backtest findings (docs/findings.json, derived from docs/results-v1.md) ----------------


def _findings_module():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "scripts" / "findings.py"
    spec = importlib.util.spec_from_file_location("findings_script", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_findings_json_matches_results_doc():
    """The committed findings.json must be exactly what results-v1.md yields today."""
    if not site.RESULTS_V1.exists() or not site.FINDINGS.exists():
        pytest.skip("results not published")
    fresh = _findings_module().extract(site.RESULTS_V1.read_text())
    assert json.loads(site.FINDINGS.read_text()) == fresh
    assert {r["horizon"] for r in fresh["ratios"]} == {"1h", "1d", "1w"}
    assert fresh["placebo_1d"]["series"] == 15
    assert fresh["crash"]["ratio_with"] > 1 > fresh["crash"]["ratio_without"]


def test_findings_section_renders_and_degrades():
    assert site._findings_html(None) == ""
    f = site.load_findings()
    if f is None:
        pytest.skip("findings.json not published")
    out = site._findings_html(f)
    assert "id='findings'" in out and "Shortcut 3" in out
    assert "style=" not in out  # the CSP allows the hashed stylesheet only
    assert out.count("<tr><td class='l'>") == len(site.FINDING_MODELS)
    assert [site._ratio_class(x) for x in (0.8, 0.9, 1.0, 1.1, 1.3)] == [
        "g2",
        "g1",
        "n",
        "b1",
        "b2",
    ]


def test_load_findings_tolerates_bad_file(tmp_path):
    bad = tmp_path / "f.json"
    bad.write_text("{not json")
    assert site.load_findings(bad) is None
    assert site.load_findings(tmp_path / "missing.json") is None


def test_social_preview_served(tmp_path):
    if not site.OG_IMAGE.exists():
        pytest.skip("og.png not generated")
    site.build(pd.Timestamp("2026-11-29 12:00", tz="UTC"), tmp_path / "live", tmp_path / "site")
    page = (tmp_path / "site" / "index.html").read_text()
    assert f"content='{site.SITE_URL}og.png'" in page  # absolute URL, as crawlers require
    assert "summary_large_image" in page
    assert (tmp_path / "site" / "og.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    _no_external_loads(page)


def test_publication_assets(tmp_path):
    site.build(pd.Timestamp("2026-11-29 12:00", tz="UTC"), tmp_path / "live", tmp_path / "site")
    out = tmp_path / "site"
    page = (out / "index.html").read_text()
    assert "font-src 'self'" in page and "script-src" not in page  # still no scripts at all
    assert (out / "fonts" / "source-serif-4.woff2").read_bytes()[:4] == b"wOF2"
    assert (out / "fonts" / "OFL.txt").exists()  # the font licence travels with the font
    nf = (out / "404.html").read_text()
    assert "does not exist" in nf and f"href='{site.SITE_URL}'" in nf
    assert "class='skip'" in page and "id='content'" in page
    _no_external_loads(nf)


def test_display_names():
    assert site._name("har@1") == "har"
    assert site._name("chronos-2@2") == "chronos-2@2"  # another version stays visible


def test_early_sample_note():
    def rows(n: int) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "model": ["har@1", "log-har-s@1"],
                "family": ["econometric"] * 2,
                "n": [n, n],
                "qlike": [0.4, 0.5],
                "ratio": [0.8, 1.0],
                "vs_har_p": [0.3, np.nan],
                "rank": [1, 2],
                "provisional": [0.0, 0.0],
            }
        )

    assert "Early sample" in site._board_table(rows(100), "BTC", "1h")
    assert "Early sample" not in site._board_table(rows(site.STABLE_N["1h"]), "BTC", "1h")
    assert "Too early to rank" in site._board_table(rows(5), "BTC", "1h")
    assert "decades" in site._board_table(rows(30), "BTC", "1d")
