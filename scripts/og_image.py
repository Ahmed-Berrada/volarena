"""Render the social-preview image (docs/og.png, 1200x630) from docs/findings.json.

The backtest figures are frozen, so the image is generated once and committed; the site
build copies it next to index.html. Needs Playwright with a Chromium build:

    uv run --with playwright python scripts/og_image.py [path/to/chrome]
"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ("chronos-2", "timesfm-2.5", "tirex", "moirai-2", "ttm")


def _cls(r: float) -> str:
    return (
        "g2"
        if r < 0.85
        else "g1"
        if r < 0.97
        else "n"
        if r <= 1.03
        else "b1"
        if r <= 1.15
        else "b2"
    )


def page(f: dict) -> str:
    by = {(r["horizon"], r["asset"], r["model"]): r["ratio"] for r in f["ratios"]}
    hz = ("1h", "1d", "1w")
    assets = ("BTC", "ETH", "SOL")
    head = "".join(f"<th colspan=3 class=grp>{h}</th>" for h in hz)
    sub = "".join(f"<th>{a}</th>" for _ in hz for a in assets)
    rows = "".join(
        f"<tr><td class=m>{m}</td>"
        + "".join(
            f"<td class={_cls(by[(h, a, m)])}>{by[(h, a, m)]:.2f}</td>" for h in hz for a in assets
        )
        + "</tr>"
        for m in MODELS
    )
    ns = [x["ratio"] for x in f["seasonality"]["no_season_vs_seasonal"]]
    cr, pl = f["crash"], f["placebo_1d"]
    font = base64.b64encode(
        (ROOT / "docs" / "site-assets" / "fonts" / "source-serif-4.woff2").read_bytes()
    ).decode()
    return f"""<!doctype html><html><head><meta charset=utf-8><style>
@font-face{{font-family:"Source Serif 4";font-weight:200 900;
src:url(data:font/woff2;base64,{font}) format("woff2")}}
*{{box-sizing:border-box;margin:0}}
body{{width:1200px;height:630px;background:#0e151d;color:#e3e9ef;padding:52px 64px;
font:20px/1.4 system-ui,"Segoe UI",Roboto,sans-serif;display:flex;flex-direction:column}}
h1{{font:600 64px/1 "Source Serif 4",Georgia,serif;letter-spacing:-.01em}}
.tag{{font:28px/1.3 "Source Serif 4",Georgia,serif;color:#f2a65e;margin-top:10px}}
.row{{display:flex;gap:44px;margin-top:38px;align-items:flex-start}}
table{{border-collapse:collapse;font-size:19px;font-variant-numeric:tabular-nums}}
th{{color:#94a2b1;font-weight:600;font-size:15px;padding:4px 9px}}
th.grp{{border-bottom:1px solid #283544}}
td{{padding:7px 9px;text-align:center}}td.m{{text-align:left;color:#94a2b1;padding-left:0}}
.g2{{background:#1f5a3c}}.g1{{background:#183b2c}}.b1{{background:#3d2c1c}}.b2{{background:#6b4523}}
.cap{{color:#94a2b1;font-size:15px;margin-top:10px}}
.k{{display:flex;flex-direction:column;gap:18px;flex:1}}
.k div{{border-left:3px solid #f2a65e;padding-left:14px}}
.k b{{display:block;font:600 30px/1.1 "Source Serif 4",Georgia,serif}}
.k span{{color:#94a2b1;font-size:17px}}
.foot{{margin-top:auto;color:#94a2b1;font-size:17px;display:flex;justify-content:space-between}}
</style></head><body>
<h1>VolArena</h1>
<div class=tag>Three shortcuts that manufacture a foundation-model win</div>
<div class=row><div><table><tr><th></th>{head}</tr><tr><th></th>{sub}</tr>{rows}</table>
<div class=cap>Mean QLIKE, foundation model ÷ econometric benchmark, same windows.
Below 1 the foundation model wins.</div></div>
<div class=k>
<div><b>+{round((min(ns) - 1) * 100)}–{round((max(ns) - 1) * 100)} %</b>
<span>loss of a HAR without hour-of-day terms</span></div>
<div><b>{cr["ratio_without"]:.2f} → {cr["ratio_with"]:.2f}</b>
<span>one crash hour flips a ranking</span></div>
<div><b>{pl["fails"]} of {pl["series"]}</b><span>contamination placebos that fail</span></div>
</div></div>
<div class=foot><span>Live, pre-registered, every forecast timestamped before its window
opens</span><span>ahmed-berrada.github.io/volarena</span></div>
</body></html>"""


def main(chrome: str | None = None) -> None:
    from playwright.sync_api import sync_playwright

    f = json.loads((ROOT / "docs" / "findings.json").read_text())
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=chrome) if chrome else p.chromium.launch()
        pg = b.new_page(viewport={"width": 1200, "height": 630})
        pg.set_content(page(f))
        pg.evaluate("document.fonts.ready")
        pg.screenshot(path=str(ROOT / "docs" / "og.png"))
        b.close()
    print("wrote docs/og.png", file=sys.stderr)


if __name__ == "__main__":
    main(*sys.argv[1:])
