"""Extract the headline backtest figures shown on the site into docs/findings.json.

The site is built by the live job, which has neither the raw data nor the backtest CSVs
(both are kept out of the repository). It therefore reads this small file, derived from the
published, reviewed docs/results-v1.md, so the page and the document can never disagree.

    uv run python scripts/findings.py            (run by scripts/make_results_v1.sh)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _table(md: str, heading: str) -> list[dict[str, str]]:
    """Rows of the first markdown table after ``heading`` (a line starting with it)."""
    lines = md.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith(heading))
    rows: list[list[str]] = []
    for ln in lines[start + 1 :]:
        if ln.startswith("#"):
            break
        if ln.startswith("|"):
            rows.append([c.strip() for c in ln.strip().strip("|").split("|")])
        elif rows:
            break
    header, body = rows[0], rows[2:]
    return [dict(zip(header, r, strict=True)) for r in body]


def extract(md: str) -> dict:
    common = _table(md, "## Common-window comparison")
    tail = _table(md, "## Tail sensitivity")
    market = _table(md, "## Model vs market")
    h3_1d = [r for r in _table(md, "### H3 contamination gap") if r["horizon"] == "1d"]
    ratios, no_season = [], []
    for r in common:
        model = r["model"]
        if "(no seasonality)" in model:
            no_season.append({"asset": r["asset"], "ratio": float(r["ratio"])})
        elif " vs " not in model:
            ratios.append(
                {
                    "horizon": r["horizon"],
                    "asset": r["asset"],
                    "model": model.removesuffix("@1"),
                    "n": int(r["n"]),
                    "ratio": float(r["ratio"]),
                    "share_better": float(r["share better"]),
                }
            )
    vs_noseason = [
        float(r["ratio"])
        for r in common
        if r["horizon"] == "1h" and r["model"].endswith("vs log-har@1")
    ]
    crash = next(
        r
        for r in tail
        if r["horizon"] == "1h" and r["asset"] == "BTC" and r["model"] == "timesfm-2.5@1"
    )
    first = common[0]
    return {
        "source": "docs/results-v1.md",
        "window": {"from": first["from"], "to": "2026-11-28"},
        "n_1h": int(first["n"]),
        "ratios": ratios,
        "seasonality": {
            "no_season_vs_seasonal": no_season,
            "tsfm_vs_no_season_max": max(vs_noseason),
        },
        "crash": {
            "model": "timesfm-2.5",
            "asset": "BTC",
            "hour": crash["worst window (UTC)"],
            "ratio_with": float(crash["ratio"]),
            "ratio_without": float(crash["w/o worst window"]),
            "loss_diff": float(crash["its loss diff"]),
        },
        "placebo_1d": {
            "fails": sum(r["placebo_covers_0"] == "no" for r in h3_1d),
            "series": len(h3_1d),
        },
        "market_1d": [
            {
                "asset": r["asset"],
                "vrp_share": float(r["VRP>0"]),
                "b1": float(r["enc. b₁ (dvol)"]),
                "p_b1": float(r["p(b₁)"]),
            }
            for r in market
            if r["horizon"] == "1d"
        ],
    }


def main(src: str = "docs/results-v1.md", out: str = "docs/findings.json") -> None:
    data = extract((ROOT / src).read_text())
    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    (ROOT / out).write_text(text)
    print(f"wrote {out}: {len(data['ratios'])} ratios", file=sys.stderr)


if __name__ == "__main__":
    main(*sys.argv[1:])
