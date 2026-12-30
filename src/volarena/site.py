"""Static leaderboard site: ``site/index.html``, ``site/leaderboard.json``, ``site/api.json``.

No build step, no JavaScript, no external request: charts are inline SVG generated here, so
the page works offline and under a strict Content-Security-Policy (set by a meta tag that
whitelists the inline stylesheet by hash).

Ranks by mean QLIKE over the *common* windows of each (asset, horizon): a window counts
only if every listed model has an ``ok`` score for it, so all models are compared on the
same sample.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pandas as pd

from volarena import config
from volarena.ledger import Ledger
from volarena.report import benchmark
from volarena.scoring import diebold_mariano

REPO = "https://github.com/Ahmed-Berrada/volarena"
BLOB = f"{REPO}/blob/main"
RAW = "https://raw.githubusercontent.com/Ahmed-Berrada/volarena/live"
SITE_URL = "https://ahmed-berrada.github.io/volarena/"
LIVE_SINCE = "2026-11-29"
API_SCHEMA_VERSION = "1"
# The code repository's docs directory (the live job runs the site from the ``main``
# checkout). Pre-registered results are linked, never parsed, once this file exists.
DOCS_DIR = Path(__file__).resolve().parents[2] / "docs"
RESULTS_V1 = DOCS_DIR / "results-v1.md"
PAPER_HTML = DOCS_DIR / "paper" / "paper.html"
OG_IMAGE = DOCS_DIR / "og.png"  # social preview, 1200x630 (scripts/og_image.py)
FINDINGS = DOCS_DIR / "findings.json"  # headline backtest figures (scripts/findings.py)
SITE_ASSETS = DOCS_DIR / "site-assets"  # self-hosted font (OFL), copied next to index.html
AUTHOR = "Ahmed BERRADA"
AUTHOR_URL = "https://github.com/Ahmed-Berrada"
FIRST_LOOK = "2027-02-27"  # day 90 of the live test (amendment A4)
CHART_MIN_WINDOWS = 10
CHART_MODELS = 4  # best-ranked models drawn next to the benchmark
CHART_POINTS = 240  # each line is downsampled to at most this many points
HORIZONS = ("1h", "1d", "1w")
HORIZON_HOURS = {"1h": 1, "1d": 24, "1w": 168}
HORIZON_NAME = {"1h": "1-hour", "1d": "1-day", "1w": "1-week"}
ASSET_NAMES = [a.name for a in config.ASSETS]


# --- data --------------------------------------------------------------------------------


def leaderboard(scores: pd.DataFrame) -> pd.DataFrame:
    ok = scores[scores["status"] == "ok"]
    out = []
    for (asset, horizon), g in ok.groupby(["asset", "horizon"]):
        wide = g.pivot_table(index="window_start", columns="model", values="qlike")
        # Models that joined later would shrink the common sample: rank on windows shared
        # by every model that has at least 80 % of the windows.
        keep = wide.columns[wide.notna().mean() >= 0.8]
        common = wide[keep].dropna()
        mse_wide = g.pivot_table(index="window_start", columns="model", values="mse")
        prov = g.assign(p=~g["final"].astype(bool)).pivot_table(
            index="window_start", columns="model", values="p", aggfunc="max"
        )
        bench = benchmark(horizon)
        bench_q = float(common[bench].mean()) if bench in common and len(common) else np.nan
        for m in keep:
            dm = (
                diebold_mariano(common[m], common[bench])
                if bench in common and m != bench
                else None
            )
            q = float(common[m].mean()) if len(common) else np.nan
            out.append(
                {
                    "asset": asset,
                    "horizon": horizon,
                    "model": m,
                    "family": g.loc[g["model"] == m, "family"].iloc[0],
                    "n": len(common),
                    "qlike": q,
                    "mse": float(mse_wide.loc[common.index, m].mean()) if len(common) else np.nan,
                    "benchmark": bench,
                    "ratio": q / bench_q if bench_q and np.isfinite(bench_q) else np.nan,
                    "vs_har_p": dm.p_value if dm else np.nan,
                    "provisional": float(prov.loc[common.index, m].astype(float).mean())
                    if len(common)
                    else np.nan,
                }
            )
    df = pd.DataFrame(out)
    if df.empty:
        return df
    df["rank"] = df.groupby(["asset", "horizon"])["qlike"].rank(method="min")
    return df.sort_values(["horizon", "asset", "rank"])


def _status_counts(scores: pd.DataFrame, asset: str, horizon: str) -> dict[str, int]:
    g = scores[(scores["asset"] == asset) & (scores["horizon"] == horizon)]
    c = g["status"].value_counts()
    return {s: int(c.get(s, 0)) for s in ("ok", "unproven", "void", "late")}


def _proof_times(live_dir: Path) -> dict[int, pd.Timestamp]:
    path = live_dir / "proofs.csv"
    if not path.exists():
        return {}
    df = pd.read_csv(path)
    return {int(s): pd.Timestamp(t) for s, t in zip(df["seq"], df["proof_time"], strict=True)}


def annualised_vol(forecast: float, horizon: str) -> float:
    """Total variance over the window -> annualised volatility in percent."""
    return float(np.sqrt(forecast * 8760 / HORIZON_HOURS[horizon]) * 100)


def upcoming(ledger: Ledger, proofs: dict[int, pd.Timestamp], now: pd.Timestamp) -> list[dict]:
    """Committed windows that have not closed yet, grouped by (horizon, window_start)."""
    groups: dict[tuple, dict] = {}
    for e, recs in ledger.batches():
        for r in recs:
            end = pd.Timestamp(r["window_end"])
            if end <= now:
                continue
            k = (r["window_start"], HORIZONS.index(r["horizon"]))
            g = groups.setdefault(
                k,
                {
                    "horizon": r["horizon"],
                    "start": pd.Timestamp(r["window_start"]),
                    "end": end,
                    "issued": pd.Timestamp(r["issued_at"]),
                    "proof": None,
                    "seqs": set(),
                    "values": {},
                    "family": {},
                },
            )
            g["issued"] = min(g["issued"], pd.Timestamp(r["issued_at"]))
            g["seqs"].add(e["seq"])
            p = proofs.get(e["seq"])
            if p is not None and (g["proof"] is None or p > g["proof"]):
                g["proof"] = p  # latest proof among the batches: the bound that holds for all
            g["values"][(r["model"], r["asset"])] = annualised_vol(r["forecast"], r["horizon"])
            g["family"][r["model"]] = r["family"]
    return [groups[k] for k in sorted(groups)]


# --- formatting --------------------------------------------------------------------------


def esc(x) -> str:
    return html.escape(str(x), quote=True)


def _t(ts: pd.Timestamp | None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    return "pending" if ts is None else f"{pd.Timestamp(ts).tz_convert('UTC'):{fmt}} UTC"


def _dur(td: pd.Timedelta) -> str:
    s = int(abs(td.total_seconds()))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m, s = divmod(s, 60)
    if d:
        return f"{d} d {h} h"
    if h:
        return f"{h} h {m:02d} min"
    return f"{m} min {s:02d} s" if m else f"{s} s"


def _family(f: str) -> str:
    key = "tsfm" if f.startswith("tsfm") else f
    label = {"tsfm-zero-shot": "TSFM zero-shot", "tsfm-finetuned": "TSFM fine-tuned"}.get(f, f)
    return f"<span class='fam fam-{esc(key)}'>{esc(label)}</span>"


def _name(model: str) -> str:
    """Display name: the protocol version suffix ``@1`` is dropped (ids are unchanged in the
    data and the API); any other version is shown."""
    return model.removesuffix("@1")


def _fmt(x: float, spec: str, empty: str = "–") -> str:
    return empty if x is None or not np.isfinite(x) else format(x, spec)


# --- charts ------------------------------------------------------------------------------


def _nice_step(span: float) -> float:
    raw = span / 3 if span > 0 else 1e-3
    mag = 10 ** np.floor(np.log10(raw))
    for k in (1, 2, 2.5, 5, 10):
        if k * mag >= raw:
            return float(k * mag)
    return float(10 * mag)


def chart(scores: pd.DataFrame, rows: pd.DataFrame, asset: str, horizon: str) -> str:
    """Cumulative mean QLIKE on the common windows, benchmark plus the best-ranked models.

    The SVG stretches to its box (lines keep their pixel width); tick labels and the
    legend are HTML, so text stays legible at any width.
    """
    models = list(dict.fromkeys(rows["model"]))
    bench = benchmark(horizon)
    g = scores[(scores["asset"] == asset) & (scores["horizon"] == horizon)]
    wide = g[g["status"] == "ok"].pivot_table(index="window_start", columns="model", values="qlike")
    common = wide[[m for m in models if m in wide]].dropna().sort_index()
    if len(common) < CHART_MIN_WINDOWS:
        return ""
    drawn = [m for m in models if m != bench][:CHART_MODELS]
    if bench in common:
        drawn.append(bench)
    cum = common[drawn].expanding().mean()
    n = len(cum)
    idx = np.unique(np.linspace(0, n - 1, min(n, CHART_POINTS)).round().astype(int))
    cum = cum.iloc[idx]
    tail = cum.iloc[len(cum) // 10 :]  # the first windows are noisy: keep them off the scale
    lo, hi = float(tail.min().min()), float(tail.max().max())
    step = _nice_step(hi - lo)
    y0 = np.floor(lo / step) * step
    while y0 + 3 * step < hi:
        step = _nice_step(step * 3.3)
        y0 = np.floor(lo / step) * step
    y1 = y0 + 3 * step
    w, h = 1000.0, 300.0

    def path(s: pd.Series) -> str:
        xs = (idx / max(n - 1, 1)) * w
        ys = h - (s.to_numpy() - y0) / (y1 - y0) * h
        return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys, strict=True))

    grid = "".join(
        f"<line x1='0' x2='{w:.0f}' y1='{h * k / 3:.1f}' y2='{h * k / 3:.1f}' "
        "class='grid' vector-effect='non-scaling-stroke'/>"
        for k in range(4)
    )
    lines, legend = [], []
    for i, m in enumerate(drawn):
        cls = "bench" if m == bench else f"s{i + 1}"
        lines.append(
            f"<path d='{path(cum[m])}' class='ln {cls}' vector-effect='non-scaling-stroke'/>"
        )
        tag = " <span class='mute'>benchmark</span>" if m == bench else ""
        legend.append(
            f"<li><span class='sw {cls}'></span>{esc(_name(m))}{tag}"
            f"<span class='num'>{float(common[m].mean()):.4f}</span></li>"
        )
    ticks = "".join(
        f"<span class='yt y{k}'>{y0 + k * step:.{max(0, -int(np.floor(np.log10(step))) + 1)}f}"
        "</span>"
        for k in range(4)
    )
    first, last = pd.Timestamp(common.index[0]), pd.Timestamp(common.index[-1])
    label = (
        f"Cumulative mean QLIKE, {asset} {horizon}, {n} common windows from "
        f"{first:%Y-%m-%d} to {last:%Y-%m-%d}. Final values: "
        + "; ".join(f"{_name(m)} {float(common[m].mean()):.4f}" for m in drawn)
    )
    return (
        "<figure class='chart'>"
        f"<figcaption>Cumulative mean QLIKE over the {n} common windows</figcaption>"
        f"<div class='plot'><div class='yticks' aria-hidden='true'>{ticks}</div>"
        f"<svg viewBox='0 0 {w:.0f} {h:.0f}' preserveAspectRatio='none' role='img' "
        f"aria-label='{esc(label)}'><clipPath id='c-{asset}-{horizon}'>"
        f"<rect width='{w:.0f}' height='{h:.0f}'/></clipPath>{grid}"
        f"<g clip-path='url(#c-{asset}-{horizon})'>{''.join(lines)}</g></svg></div>"
        f"<div class='xticks' aria-hidden='true'><span>{first:%b %d, %H:%M}</span>"
        f"<span>{last:%b %d, %H:%M}</span></div>"
        f"<ul class='legend'>{''.join(legend)}</ul></figure>"
    )


def timeline(g: dict, now: pd.Timestamp) -> str:
    """Proportional bar: lead time (commit to open) on the left 40 %, the window after it."""
    w, split = 1000.0, 400.0
    issued, start, end = g["issued"], g["start"], g["end"]

    def x(t: pd.Timestamp) -> float:
        if t <= start:
            lead = (start - issued).total_seconds() or 1
            return max(0.0, split * (1 - (start - t).total_seconds() / lead))
        return min(w, split + (w - split) * (t - start) / (end - start))

    marks = [("commit", x(issued)), ("open", split), ("close", w)]
    if g["proof"] is not None:
        marks.insert(1, ("stamp", x(g["proof"])))
    if issued <= now <= end:
        marks.append(("now", x(now)))
    lines = "".join(
        f"<line x1='{v:.1f}' x2='{v:.1f}' y1='{2 if k == 'now' else 6}' "
        f"y2='{22 if k == 'now' else 18}' class='mk mk-{k}' vector-effect='non-scaling-stroke'/>"
        for k, v in marks
    )
    return (
        f"<svg class='tl' viewBox='0 0 {w:.0f} 24' preserveAspectRatio='none' aria-hidden='true'>"
        f"<line x1='0' x2='{split:.0f}' y1='12' y2='12' class='seg-lead' "
        "vector-effect='non-scaling-stroke'/>"
        f"<line x1='{split:.0f}' x2='{w:.0f}' y1='12' y2='12' class='seg-win' "
        f"vector-effect='non-scaling-stroke'/>{lines}</svg>"
    )


# --- page --------------------------------------------------------------------------------

CSS = """
@font-face{font-family:"Source Serif 4";src:url(fonts/source-serif-4.woff2) format("woff2");
font-weight:200 900;font-style:normal;font-display:swap}
:root{--bg:#f3f5f7;--surface:#fff;--ink:#132030;--mute:#5b6878;--rule:#d8dee5;
--soft:#e9edf1;--acc:#0b57a4;--bench:#b35309;--c1:#0b57a4;--c2:#7a3fd1;--c3:#0f7a6d;
--c4:#8a96a3;--ok:#1d7a46;
--serif:"Source Serif 4",Charter,"Bitstream Charter","Iowan Old Style","Sitka Text",Cambria,
Georgia,serif;
--sans:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,"Liberation Mono",monospace;color-scheme:light}
@media (prefers-color-scheme:dark){:root{--bg:#0e151d;--surface:#151e28;--ink:#e3e9ef;
--mute:#94a2b1;--rule:#283544;--soft:#1c2733;--acc:#7db3ec;--bench:#f2a65e;--c1:#7db3ec;
--c2:#b99af2;--c3:#5cc6b6;--c4:#7d8a98;--ok:#62c48d;color-scheme:dark}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 var(--sans)}
main{max-width:68rem;margin:0 auto;padding:2.5rem 1rem 4rem}
a{color:var(--acc);text-underline-offset:.15em}
a:focus-visible,summary:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--acc);
outline-offset:2px;border-radius:2px}
h1,h2,h3{font-family:var(--serif);font-weight:600;line-height:1.2;margin:0}
h1{font-size:clamp(2.5rem,7vw,4rem);letter-spacing:-.02em;font-weight:650}
h2,h3,.tag,.find-lede{text-wrap:balance}p,li{text-wrap:pretty}
.tag{font-family:var(--serif);font-size:clamp(1.25rem,3vw,1.6rem);margin:.35rem 0 1rem;
line-height:1.3}
.lede{max-width:42rem;margin:0;font-size:1.06rem}
.lede-note{max-width:42rem;margin:.6rem 0 0;color:var(--mute);font-size:.92rem}
.how{list-style:none;padding:0;margin:1.75rem 0 0;display:grid;gap:1rem 1.5rem;
grid-template-columns:repeat(auto-fit,minmax(13.5rem,1fr));counter-reset:how}
.how li{counter-increment:how;border-top:2px solid var(--ink);padding-top:.55rem;font-size:.92rem}
.how li::before{content:counter(how,decimal-leading-zero);font:600 .8rem var(--mono);
color:var(--bench);display:block;margin-bottom:.15rem}
.how b{display:block;font:600 1.12rem/1.25 var(--serif);margin-bottom:.2rem}
.how span{color:var(--mute)}
.skip{position:absolute;left:-999px;top:.5rem;z-index:3;background:var(--surface);
padding:.5rem .8rem;border:1px solid var(--rule);border-radius:4px}.skip:focus{left:.5rem}
.caution{border-left:3px solid var(--bench);
background:color-mix(in srgb,var(--bench) 7%,transparent);padding:.5rem .75rem;
margin:.6rem 0 .2rem;font-size:.88rem;max-width:none}
h2{font-size:1.6rem;margin:3.5rem 0 .5rem;scroll-margin-top:3.5rem}
h3{font-size:1.2rem;margin:0}
p{margin:.5rem 0;max-width:46rem}.mute{color:var(--mute)}
code,.mono{font-family:var(--mono);font-size:.88em}
.num,td,.facts dd{font-variant-numeric:tabular-nums}
nav{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--rule);
margin:2rem -1rem 0;padding:.6rem 1rem;overflow-x:auto;white-space:nowrap}
nav a{display:inline-block;margin-right:1.25rem;color:var(--ink);text-decoration:none;
font-size:.95rem}nav a:hover{color:var(--acc);text-decoration:underline}
.facts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0;
margin:2rem 0 0;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
.facts div{padding:.75rem 1rem .75rem 0}
.facts dt{font-size:.82rem;color:var(--mute)}.facts dd{margin:0;font-size:1.02rem}
.panel{min-width:0;background:var(--surface);border:1px solid var(--rule);border-radius:6px;
padding:1rem 1.1rem;margin:1rem 0}
.win h3{display:flex;flex-wrap:wrap;gap:.25rem .75rem;align-items:baseline}
.win h3 .mute{font-family:var(--sans);font-size:.9rem;font-weight:400}
.tl{display:block;width:100%;height:24px;margin:.9rem 0 .4rem}
.seg-lead{stroke:var(--acc);stroke-width:4;stroke-dasharray:6 4;opacity:.55}
.seg-win{stroke:var(--rule);stroke-width:4}
.mk{stroke:var(--ink);stroke-width:2}.mk-stamp{stroke:var(--acc);stroke-width:3}
.mk-now{stroke:var(--bench);stroke-width:2}
.steps{display:flex;flex-wrap:wrap;gap:.35rem 1.5rem;list-style:none;padding:0;margin:0 0 .8rem;
font-size:.9rem}.steps b{font-weight:600}.steps .lead{color:var(--acc)}
details summary{cursor:pointer;color:var(--acc);font-size:.9rem;margin:.2rem 0 0;
width:max-content}details[open] summary{margin-bottom:.3rem}
.wrap{overflow-x:auto;-webkit-overflow-scrolling:touch;margin:.5rem 0 0}
.wrap:focus-visible{outline:2px solid var(--acc)}
table{border-collapse:collapse;width:100%;font-size:.93rem}
.note{color:var(--mute);font-size:.85rem;margin:.3rem 0 0}
th,td{padding:.45rem .6rem;border-bottom:1px solid var(--soft);text-align:right;
white-space:nowrap}th{font-weight:600;font-size:.82rem;color:var(--mute);
border-bottom-color:var(--rule);vertical-align:bottom}
th.l,td.l{text-align:left}tbody tr:last-child td{border-bottom:0}
tr.is-bench td{background:color-mix(in srgb,var(--bench) 9%,transparent)}
tr.is-bench td:first-child{box-shadow:inset 3px 0 0 var(--bench)}
.fam{display:inline-block;font-size:.78rem;padding:.02rem .4rem;border-radius:3px;
border:1px solid var(--rule);color:var(--mute);line-height:1.4}
.fam-tsfm{border-color:color-mix(in srgb,var(--ink) 45%,transparent);color:var(--ink)}
tbody tr:hover td{background:color-mix(in srgb,var(--soft) 60%,transparent)}
.btag{font-size:.75rem;color:var(--bench);margin-left:.4rem}
.board{display:grid;grid-template-columns:minmax(0,1fr);gap:1.5rem;margin-top:1rem}
.counts{display:flex;flex-wrap:wrap;gap:.2rem 1rem;font-size:.85rem;color:var(--mute);
margin:.2rem 0 0}
.counts b{color:var(--ink);font-weight:600}
.chart{margin:1.1rem 0 0}.chart figcaption{font-size:.85rem;color:var(--mute);margin-bottom:.4rem}
.plot{position:relative;height:200px;margin:.9rem 0 0 3.2rem}
.plot svg{display:block;width:100%;height:100%;overflow:visible}
.grid{stroke:var(--soft);stroke-width:1}
.ln{fill:none;stroke-width:1.6;stroke-linejoin:round}.ln.bench{stroke:var(--bench);stroke-width:2.8}
.ln.s1{stroke:var(--c1)}.ln.s2{stroke:var(--c2)}.ln.s3{stroke:var(--c3)}.ln.s4{stroke:var(--c4)}
.yticks{position:absolute;inset:0 auto 0 -3.2rem;width:2.9rem;font-size:.75rem;color:var(--mute)}
.yt{position:absolute;right:0;transform:translateY(50%);font-variant-numeric:tabular-nums}
.y0{bottom:0}.y1{bottom:33.333%}.y2{bottom:66.667%}.y3{bottom:100%}
.xticks{display:flex;justify-content:space-between;margin-left:3.2rem;font-size:.75rem;
color:var(--mute);padding-top:.25rem}
.legend{display:flex;flex-wrap:wrap;gap:.3rem 1.25rem;list-style:none;padding:0;margin:.6rem 0 0;
font-size:.85rem}.legend .num{margin-left:.4rem;color:var(--mute)}
.sw{display:inline-block;width:.9rem;height:3px;vertical-align:middle;margin-right:.4rem;
background:var(--c4)}.sw.bench{background:var(--bench);height:4px}.sw.s1{background:var(--c1)}
.sw.s2{background:var(--c2)}.sw.s3{background:var(--c3)}
.empty{color:var(--mute)}
pre{background:var(--surface);border:1px solid var(--rule);border-radius:6px;padding:.9rem 1rem;
overflow-x:auto;font:.84rem/1.6 var(--mono);margin:.6rem 0}
.cmt{color:var(--mute)}
ol.verify{padding-left:1.25rem;max-width:46rem}ol.verify li{margin:.4rem 0}
.links{display:grid;grid-template-columns:repeat(auto-fit,minmax(15rem,1fr));gap:.4rem 2rem;
list-style:none;padding:0;margin:.75rem 0}
.find-lede{font-family:var(--serif);font-size:1.2rem;line-height:1.45;max-width:46rem;
margin:.6rem 0 0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(17rem,1fr));gap:1rem;
margin:1.25rem 0 0}
.card{background:var(--surface);border:1px solid var(--rule);border-radius:6px;padding:1rem 1.1rem}
.card .k{font-size:.78rem;letter-spacing:.06em;text-transform:uppercase;color:var(--mute)}
.card h3{margin:.25rem 0 .5rem}.card .big{font:600 2rem/1.1 var(--serif);margin:.2rem 0 .4rem;
font-variant-numeric:tabular-nums}.card p{font-size:.93rem;margin:.3rem 0 0}
.mx th.grp{text-align:center;border-bottom:1px solid var(--rule)}
.mx td.c{text-align:center;font-variant-numeric:tabular-nums}
.mx .g2,.key .g2{background:color-mix(in srgb,var(--ok) 30%,transparent)}
.mx .g1,.key .g1{background:color-mix(in srgb,var(--ok) 13%,transparent)}
.mx .b1,.key .b1{background:color-mix(in srgb,var(--bench) 13%,transparent)}
.mx .b2,.key .b2{background:color-mix(in srgb,var(--bench) 30%,transparent)}
.mx td.sep,.mx th.sep{border-left:1px solid var(--rule)}
.mx td.l,.mx th.l{position:sticky;left:0;background:var(--surface);z-index:1}
.key{display:flex;flex-wrap:wrap;gap:.3rem 1rem;font-size:.82rem;color:var(--mute);
margin:.5rem 0 0;padding:0;list-style:none}.key span{display:inline-block;width:.9rem;
height:.9rem;border-radius:2px;vertical-align:-.15rem;margin-right:.35rem;
border:1px solid var(--rule)}
@media (min-width:48rem){.facts{grid-template-columns:repeat(4,minmax(0,1fr))}}
@media (prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}}
footer p{max-width:none;margin:.2rem 0}
footer{margin-top:4rem;padding-top:1rem;border-top:1px solid var(--rule);font-size:.85rem;
color:var(--mute)}
@media (max-width:40rem){main{padding-top:1.75rem}th,td{padding:.4rem .45rem}
.facts div{padding:.6rem .75rem .6rem 0}
.sm-hide{display:none}}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""

FAVICON = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
    "<rect width='32' height='32' rx='6' fill='#132030'/>"
    "<path d='M4 22 L10 15 L15 19 L21 9 L28 13' fill='none' stroke='#f2a65e' "
    "stroke-width='3' stroke-linecap='round' stroke-linejoin='round'/></svg>"
)
DESCRIPTION = (
    "Live, tamper-evident benchmark of realized-volatility forecasts for BTC, ETH and SOL: "
    "econometric models against time-series foundation models, every forecast hash-chained "
    "and timestamped before its window opens."
)


def _head(css: str, title: str = "VolArena: live volatility-forecast benchmark") -> str:
    digest = base64.b64encode(hashlib.sha256(css.encode()).digest()).decode()
    csp = (
        f"default-src 'none'; style-src 'sha256-{digest}'; img-src data:; font-src 'self'; "
        "base-uri 'none'; form-action 'none'"
    )
    icon = "data:image/svg+xml," + quote(FAVICON)
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<meta http-equiv='Content-Security-Policy' content=\"{csp}\">"
        f"<title>{esc(title)}</title>"
        f"<link rel='canonical' href='{SITE_URL}'>"
        "<meta name='theme-color' content='#f3f5f7' media='(prefers-color-scheme: light)'>"
        "<meta name='theme-color' content='#0e151d' media='(prefers-color-scheme: dark)'>"
        "<link rel='preload' href='fonts/source-serif-4.woff2' as='font' type='font/woff2' "
        "crossorigin>"
        f"<meta name='description' content='{esc(DESCRIPTION)}'>"
        "<meta property='og:type' content='website'>"
        "<meta property='og:title' content='VolArena'>"
        f"<meta property='og:description' content='{esc(DESCRIPTION)}'>"
        f"<meta property='og:url' content='{SITE_URL}'>"
        + (
            f"<meta property='og:image' content='{SITE_URL}og.png'>"
            "<meta property='og:image:width' content='1200'>"
            "<meta property='og:image:height' content='630'>"
            "<meta property='og:image:alt' content='VolArena: backtest QLIKE ratios of five "
            "foundation models against an econometric benchmark, and the three shortcuts'>"
            "<meta name='twitter:card' content='summary_large_image'>"
            if OG_IMAGE.exists()
            else "<meta name='twitter:card' content='summary'>"
        )
        + f"<link rel='icon' href='{esc(icon)}'>"
        f"<style>{css}</style></head><body>"
    )


def _facts(entries, proofs, scores, now, ledger=None) -> str:
    head = entries[-1]["hash"][:12] if entries else "none"
    last_proof = max(proofs.values()) if proofs else None
    scored = (
        scores[scores["status"].isin(["ok", "unproven"])]
        .drop_duplicates(["asset", "horizon", "window_start"])
        .shape[0]
        if not scores.empty
        else 0
    )
    since = entries[0]["issued_at"][:10] if entries else LIVE_SINCE
    items = [
        ("Last update", _t(now, "%b %d, %H:%M")),
        ("Ledger entries", f"{len(entries):,}"),
        (
            "Chain head",
            f"<code title='{esc(entries[-1]['hash'])}'>{head}</code>" if entries else "none",
        ),
        ("Last RFC 3161 proof", _t(last_proof, "%b %d, %H:%M")),
        ("Scored windows", f"{scored:,}"),
        ("Live since", since),
    ]
    if ledger is not None and entries:
        # Operations transparency (volarena live-report): missed windows and lead times.
        from volarena.operations import coverage, proof_stats

        recs = pd.DataFrame(ledger.records())
        recs["window_start"] = pd.to_datetime(recs["window_start"], utc=True)
        _, gaps = coverage(recs, now)
        ps = proof_stats(ledger)
        items += [
            ("Missed windows", f"{len(gaps)}"),
            ("Shortest lead", f"{ps['lead_minutes_min']} min"),
        ]
    return (
        "<dl class='facts'>"
        + "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in items)
        + "</dl>"
    )


def _upcoming_html(groups: list[dict], now: pd.Timestamp) -> str:
    out = [
        "<h2 id='upcoming'>Committed, not yet scored</h2>",
        "<p>Each forecast below is already in the hash-chained ledger and was timestamped by "
        "an independent RFC 3161 authority before its window opened. Nobody, including us, "
        "knows the outcome yet. Values are annualised volatility in percent, "
        "√(variance × 8760 / hours) × 100.</p>",
    ]
    if not groups:
        out.append(
            "<p class='empty'>No committed window is open right now. The next "
            "forecasts are issued up to one hour before each window opens.</p>"
        )
        return "".join(out)
    # Windows that have not opened yet come first: their outcome does not exist yet, which is
    # the point of the page. Open windows keep their proof visible; their table folds.
    groups = sorted(
        groups, key=lambda g: (g["start"] <= now, HORIZONS.index(g["horizon"]), g["start"])
    )
    for g in groups:
        hz = g["horizon"]
        state = (
            f"opens in {_dur(g['start'] - now)}"
            if g["start"] > now
            else f"open, closes in {_dur(g['end'] - now)}"
        )
        fmt = "%H:%M" if hz == "1h" else "%a %b %d, %H:%M"
        lead = g["start"] - (g["proof"] if g["proof"] is not None else g["issued"])
        proof = (
            f"<li><b>Timestamped</b> {_t(g['proof'], '%H:%M:%S')}</li>"
            if g["proof"] is not None
            else "<li><b>Timestamp</b> not verified yet</li>"
        )
        seqs = ", ".join(str(s) for s in sorted(g["seqs"]))
        models = sorted(g["family"], key=lambda m: (_FAM_ORDER.get(g["family"][m], 9), m))
        assets = [a for a in ASSET_NAMES if any((m, a) in g["values"] for m in models)]
        rows = "".join(
            f"<tr><td class='l'>{esc(_name(m))}</td>"
            f"<td class='l sm-hide'>{_family(g['family'][m])}</td>"
            + "".join(f"<td>{_fmt(g['values'].get((m, a)), '.1f')}</td>" for a in assets)
            + "</tr>"
            for m in models
        )
        out.append(
            f"<section class='panel win' aria-label='{esc(hz)} window {g['start']:%Y-%m-%d %H:%M}'>"
            f"<h3>{HORIZON_NAME[hz]} window, {g['start']:{fmt}} to {g['end']:{fmt}} UTC"
            f"<span class='mute'>{state}</span></h3>"
            f"{timeline(g, now)}"
            "<ol class='steps'>"
            f"<li><b>Committed</b> {_t(g['issued'], '%H:%M:%S')}</li>{proof}"
            f"<li><b>Opens</b> {_t(g['start'], fmt)}</li>"
            f"<li class='lead'>Sealed {_dur(lead)} before the open</li>"
            f"<li class='mute'>ledger entry {esc(seqs)}</li></ol>"
            + (
                ""
                if g["start"] > now
                else f"<details><summary>Show the {len(models)} committed forecasts</summary>"
            )
            + "<div class='wrap' tabindex='0' role='region' "
            f"aria-label='Forecasts for the {esc(hz)} window'><table>"
            "<thead><tr><th class='l' scope='col'>Model</th>"
            "<th class='l sm-hide' scope='col'>Family</th>"
            + "".join(f"<th scope='col'>{esc(a)} vol %</th>" for a in assets)
            + f"</tr></thead><tbody>{rows}</tbody></table></div>"
            + ("" if g["start"] > now else "</details>")
            + "</section>"
        )
    return "".join(out)


_FAM_ORDER = {
    "naive": 0,
    "econometric": 1,
    "ml": 2,
    "tsfm-zero-shot": 3,
    "tsfm-finetuned": 4,
    "implied": 5,
}


# Below this many common windows a ranking is noise: ranks, ratios and p-values are hidden
# and the table is labelled "too early" (one window can give a ratio of 30,000).
MIN_RANK_N = {"1h": 24, "1d": 7, "1w": 4}
# Below this many windows a visible "early sample" note sits on the table: 90 days of hourly
# windows (the first sequential look), one year of daily ones, two years of weekly ones.
STABLE_N = {"1h": 90 * 24, "1d": 365, "1w": 104}


def _board_table(rows: pd.DataFrame, asset: str, horizon: str) -> str:
    bench = benchmark(horizon)
    early = int(rows["n"].iloc[0]) < MIN_RANK_N.get(horizon, 1)
    body = []
    for _, r in rows.iterrows():
        is_b = r["model"] == bench
        p = "–" if is_b or early else _fmt(r["vs_har_p"], ".3f")
        rank = "–" if early else str(int(r["rank"]))
        ratio = "–" if early else _fmt(r["ratio"], ".3f")
        body.append(
            f"<tr{' class=is-bench' if is_b else ''}><td>{rank}</td>"
            f"<td class='l'>{esc(_name(r['model']))}"
            f"{'<span class=btag>benchmark</span>' if is_b else ''}</td>"
            f"<td class='l sm-hide'>{_family(r['family'])}</td>"
            f"<td class='sm-hide'>{int(r['n'])}</td>"
            f"<td>{r['qlike']:.4f}</td><td>{ratio}</td><td>{p}</td>"
            f"<td class='sm-hide'>{_fmt(r['provisional'] * 100, '.0f')}%</td></tr>"
        )
    warn = (
        f"<p class='counts'><strong>Too early to rank:</strong> {int(rows['n'].iloc[0])} "
        f"common window(s), fewer than {MIN_RANK_N.get(horizon, 1)}. Losses are shown for "
        "transparency; ranks, ratios and p-values appear once the sample is large enough.</p>"
        if early
        else ""
    )
    n = int(rows["n"].iloc[0])
    if not early and n < STABLE_N.get(horizon, 0):
        warn = (
            f"<p class='caution'><strong>Early sample: {n} windows.</strong> At this size the "
            "order changes from one day to the next, and the p-values are not corrected for "
            + (
                f"{len(rows) - 1} comparisons. The pre-registered 1-hour test first looks on "
                f"{FIRST_LOOK}.</p>"
                if horizon == "1h"
                else f"{len(rows) - 1} comparisons. The {HORIZON_NAME[horizon]} ranking stays "
                "descriptive: the power study shows a 10 % difference would take decades of "
                "windows to detect at this horizon.</p>"
            )
        )
    return warn + (
        "<div class='wrap' tabindex='0' role='region' "
        f"aria-label='{esc(asset)} · {esc(horizon)} leaderboard'><table>"
        "<thead><tr><th scope='col'>#</th><th class='l' scope='col'>Model</th>"
        "<th class='l sm-hide' scope='col'>Family</th><th class='sm-hide' scope='col'>n</th>"
        "<th scope='col'>QLIKE</th>"
        "<th scope='col'>vs bench</th><th scope='col'>DM p</th>"
        "<th class='sm-hide' scope='col'>Provisional</th></tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def _boards_html(scores: pd.DataFrame, lb: pd.DataFrame, records: list[dict]) -> str:
    out = [
        "<h2 id='leaderboard'>Leaderboard</h2>",
        "<p>Models are ranked by mean QLIKE (lower is better) on the windows that every "
        "listed model has scored. <em>vs bench</em> is the ratio of mean QLIKE to the "
        "benchmark's (log-har-s at 1h, log-har at 1d and 1w) and <em>DM p</em> the two-sided "
        "Diebold–Mariano p-value against it. Scores stay provisional for 72 hours after a "
        "window closes, while late data is reconciled with the exchange archive. Only final, "
        "proven scores enter the pre-registered tests; this table is descriptive.</p>",
    ]
    if lb.empty:
        out.append(
            "<p class='empty'><strong>No scored windows yet.</strong> Scores appear "
            "here as soon as the first committed windows close.</p>"
        )
    first_close: dict[str, pd.Timestamp] = {}
    for r in records:
        t = pd.Timestamp(r["window_end"])
        if r["horizon"] not in first_close or t < first_close[r["horizon"]]:
            first_close[r["horizon"]] = t
    for hz in HORIZONS:
        out.append(f"<h2 id='h-{hz}'>{HORIZON_NAME[hz]} windows</h2>")
        sub = lb[lb["horizon"] == hz] if not lb.empty else lb
        if sub.empty:
            when = first_close.get(hz)
            out.append(
                f"<p class='empty'>No {hz} window scored yet."
                + (f" The first committed {hz} window closes {_t(when)}." if when else "")
                + "</p>"
            )
            continue
        out.append("<div class='board'>")
        for asset in ASSET_NAMES:
            rows = sub[sub["asset"] == asset]
            if rows.empty:
                continue
            c = _status_counts(scores, asset, hz)
            all_models = set(
                scores[(scores["asset"] == asset) & (scores["horizon"] == hz)]["model"]
            )
            unranked = sorted(all_models - set(rows["model"]))
            counts = (
                "<p class='counts'>"
                f"<span><b>{int(rows['n'].iloc[0])}</b> common windows.</span>"
                "<span>All forecasts scored so far:</span>"
                f"<span><b>{c['ok']}</b> ok</span><span><b>{c['unproven']}</b> unproven</span>"
                f"<span><b>{c['void']}</b> void</span><span><b>{c['late']}</b> late</span></p>"
            )
            note = (
                f"<p class='counts'>Not ranked yet (under 80 % of windows): "
                f"{esc(', '.join(_name(m) for m in unranked))}</p>"
                if unranked
                else ""
            )
            out.append(
                f"<section class='panel' aria-labelledby='t-{asset}-{hz}'>"
                f"<h3 id='t-{asset}-{hz}'>{esc(asset)}</h3>{counts}"
                f"{_board_table(rows, asset, hz)}{note}{chart(scores, rows, asset, hz)}"
                "</section>"
            )
        out.append("</div>")
    return "".join(out)


def _cmd(cmd: str, comment: str) -> str:
    return f"{cmd:<46}<span class='cmt'># {comment}</span>\n"


def _verify_html(entries: list[dict]) -> str:
    seq = entries[-1]["seq"] if entries else 0
    tsr = f"state/live/tsa/{seq}.freetsa.tsr"
    cmds = (
        f"git clone {REPO}.git && cd volarena\n"
        "uv sync\n"
        + _cmd("git fetch origin live && git worktree add state live", "the live state")
        + "export VOLARENA_ROOT=state\n\n"
        + _cmd("uv run volarena verify", "hash chain, batches, schema")
        + _cmd("uv run volarena verify-timing", "append-only history")
        + _cmd("uv run volarena verify-tsa --since-hours 1e6", "every RFC 3161 proof")
        + "\n"
        f"<span class='cmt'># one proof by hand: entry {seq}, FreeTSA</span>\n"
        f"H=$(jq -r 'select(.seq=={seq}).hash' state/live/ledger.jsonl)\n"
        f"openssl ts -verify -digest $H -in {tsr} \\\n"
        "  -CAfile docs/tsa/freetsa-ca.pem -untrusted docs/tsa/freetsa-tsa.crt\n"
        f"openssl ts -reply -in {tsr} -text | grep 'Time stamp'"
    )
    links = [
        ("Protocol v1.0", f"{BLOB}/docs/PROTOCOL.md"),
        ("Pre-registration", f"{BLOB}/docs/PREREGISTRATION.md"),
        ("Decision record", f"{BLOB}/docs/DECISIONS.md"),
        ("Data API", f"{BLOB}/docs/DATA_API.md"),
        ("ledger.jsonl (raw)", f"{RAW}/live/ledger.jsonl"),
        ("scores.csv (raw)", f"{RAW}/live/scores.csv"),
        ("proofs.csv (raw)", f"{RAW}/live/proofs.csv"),
        ("reconcile.csv (raw)", f"{RAW}/live/reconcile.csv"),
        ("Pinned TSA certificates", f"{REPO}/tree/main/docs/tsa"),
        ("leaderboard.json", "leaderboard.json"),
        ("api.json", "api.json"),
        ("Source code", REPO),
    ]
    return (
        "<h2 id='verify'>How to verify</h2>"
        "<ol class='verify'>"
        "<li>The ledger chains every batch of forecasts by SHA-256: changing one number "
        "breaks every later link.</li>"
        "<li>Each entry hash is timestamped by FreeTSA and DigiCert (RFC 3161). A forecast "
        "counts only if a verified timestamp precedes its window; otherwise it is shown as "
        "unproven and kept out of the tests.</li>"
        "<li>The genesis entry records the SHA-256 of the protocol, the pre-registration and "
        "the decision record, so the rules cannot move after the start.</li></ol>"
        f"<pre><code>{cmds}</code></pre>"
        "<ul class='links'>"
        + "".join(f"<li><a href='{esc(u)}'>{esc(t)}</a></li>" for t, u in links)
        + "</ul>"
    )


def _sequential_html(scores: pd.DataFrame, now: pd.Timestamp) -> str:
    """Progress of the live group-sequential test (amendment A4): counts only, no estimate,
    so the page never invites reading results before a scheduled look."""
    live_start = pd.Timestamp("2026-11-29", tz="UTC")
    day = (now - live_start).days
    looks = [90, 120, 150, 180, 210, 240, 270, 300, 330, 365]
    nxt = next((d for d in looks if d >= day), None)
    n = 0
    if not scores.empty and "final" in scores.columns:
        f = scores[
            (scores["horizon"] == "1h") & (scores["status"] == "ok") & scores["final"].astype(bool)
        ]
        n = f["window_start"].nunique()
    when = (live_start + pd.Timedelta(days=nxt)).strftime("%Y-%m-%d") if nxt else "–"
    return (
        "<p class='counts'>"
        f"<span>Live day <b>{max(day, 0)}</b></span>"
        f"<span><b>{n}</b> final 1-hour windows</span>"
        f"<span>Next confirmatory look: day <b>{nxt}</b> ({when})</span>"
        f"<span>Decision so far: <b>none</b> (no look reached)</span></p>"
        if nxt and day < looks[0]
        else "<p class='counts'>"
        f"<span>Live day <b>{day}</b></span><span><b>{n}</b> final 1-hour windows</span>"
        f"<span>Next look: day <b>{nxt}</b> ({when})</span>"
        "<span>Run <code>volarena look</code> for the current decision</span></p>"
    )


def _results_html(scores: pd.DataFrame | None = None, now: pd.Timestamp | None = None) -> str:
    seq = _sequential_html(scores, now) if scores is not None and now is not None else ""
    if PAPER_HTML.exists():
        seq += (
            "<p>Paper (draft): <a href='paper.html'>Three shortcuts that manufacture a "
            "foundation-model win</a>.</p>"
        )
    if RESULTS_V1.exists():
        body = (
            f"<p>The analysis of the frozen-code backtests is published in "
            f"<a href='{BLOB}/docs/{RESULTS_V1.name}'>docs/{esc(RESULTS_V1.name)}</a>. "
            "The live test is group-sequential on the 1-hour horizon "
            f"(<a href='{BLOB}/docs/POWER.md'>power study</a>); the leaderboard above stays "
            "descriptive.</p>" + seq
        )
    else:
        body = seq + (
            "<p>The hypotheses, samples and tests were fixed before the first forecast "
            f"(<a href='{BLOB}/docs/PREREGISTRATION.md'>pre-registration</a>). The live test is "
            "group-sequential on the 1-hour horizon "
            f"(<a href='{BLOB}/docs/POWER.md'>power study</a>): monthly looks from day 90 "
            "(2027-02-27), with boundaries that allow stopping as soon as the evidence is "
            "decisive without inflating false positives. Results will be linked here when "
            "a boundary is crossed.</p>"
        )
    return "<h2 id='results'>Pre-registered results</h2>" + body


# --- backtest findings -------------------------------------------------------------------

FINDING_MODELS = ("chronos-2", "timesfm-2.5", "tirex", "moirai-2", "ttm")


def _ratio_class(r: float) -> str:
    """Five-step scale of a QLIKE ratio (TSFM / benchmark): below 1 the TSFM loses less."""
    if r < 0.85:
        return "g2"
    if r < 0.97:
        return "g1"
    if r <= 1.03:
        return "n"
    return "b1" if r <= 1.15 else "b2"


def load_findings(path: Path | None = None) -> dict | None:
    path = path or FINDINGS
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def _findings_html(f: dict | None) -> str:
    """Headline of the frozen-code backtest: the common-window ratio matrix and the three
    shortcuts. Static (the backtest is frozen); the live leaderboard stays separate."""
    if not f:
        return ""
    by = {(r["horizon"], r["asset"], r["model"]): r for r in f["ratios"]}
    assets = [a for a in ASSET_NAMES if any(k[1] == a for k in by)]
    hz = [h for h in HORIZONS if any(k[0] == h for k in by)]
    head1 = "".join(
        f"<th class='grp sep' colspan='{len(assets)}'>{HORIZON_NAME[h]}</th>" for h in hz
    )
    head2 = "".join(
        f"<th class='c{' sep' if i == 0 else ''}'>{a}</th>"
        for _h in hz
        for i, a in enumerate(assets)
    )
    body = []
    for m in FINDING_MODELS:
        cells = []
        for h in hz:
            for i, a in enumerate(assets):
                r = by.get((h, a, m))
                sep = " sep" if i == 0 else ""
                if r is None:
                    cells.append(f"<td class='c{sep}'>–</td>")
                    continue
                tip = (
                    f"{m}, {HORIZON_NAME[h]} {a}: mean QLIKE {r['ratio']:.3f}× the benchmark; "
                    f"lower loss in {r['share_better']:.0%} of {r['n']} windows"
                )
                cells.append(
                    f"<td class='c {_ratio_class(r['ratio'])}{sep}' title='{esc(tip)}'>"
                    f"{r['ratio']:.2f}</td>"
                )
        body.append(f"<tr><td class='l'>{esc(m)}</td>{''.join(cells)}</tr>")
    w = f["window"]
    ns = [x["ratio"] for x in f["seasonality"]["no_season_vs_seasonal"]]
    cr = f["crash"]
    pl = f["placebo_1d"]
    mk = f.get("market_1d", [])
    pct = f"{round((min(ns) - 1) * 100)}–{round((max(ns) - 1) * 100)} %"
    market = ""
    if mk:
        b1 = sorted(x["b1"] for x in mk)
        vrp = sorted(x["vrp_share"] for x in mk)
        market = (
            "<p class='note'>Market check: Deribit implied volatility exceeds the realized one "
            f"in {vrp[0]:.0%}–{vrp[-1]:.0%} of daily windows (a volatility risk premium) yet "
            f"adds information to the benchmark at 1 day (encompassing coefficient "
            f"{b1[0]:.2f}–{b1[-1]:.2f}, p &lt; 10<sup>−6</sup>).</p>"
        )
    return (
        "<h2 id='findings'>What the backtest found</h2>"
        "<p class='find-lede'>On "
        f"{f['n_1h']:,} hourly windows that no model could have seen in pretraining "
        f"({esc(w['from'])} to {esc(w['to'])}), the four probabilistic foundation models "
        "beat a seasonal econometric benchmark at 1 hour on BTC and SOL but not on "
        "average at 1 week, "
        "and three common shortcuts can manufacture a much larger win.</p>"
        "<div class='panel'><h3>Mean QLIKE, foundation model ÷ benchmark, same windows</h3>"
        "<p class='note'>Below 1 the foundation model loses less. Benchmark: log-HAR with "
        "hour-of-day terms at 1 hour, log-HAR at 1 day and 1 week. Hover a cell (desktop) "
        "for the share of windows won. Descriptive: the confirmatory test is the live one.</p>"
        "<div class='wrap' tabindex='0' role='region' aria-label='Backtest ratio matrix'>"
        "<table class='mx'><thead>"
        f"<tr><th class='l' rowspan='2'>Model</th>{head1}</tr><tr>{head2}</tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table></div>"
        "<ul class='key'><li><span class='g2'></span>&lt; 0.85</li>"
        "<li><span class='g1'></span>0.85–0.97</li><li><span></span>0.97–1.03</li>"
        "<li><span class='b1'></span>1.03–1.15</li><li><span class='b2'></span>&gt; 1.15</li>"
        "</ul></div>"
        "<div class='cards'>"
        "<div class='card'><div class='k'>Shortcut 1</div><h3>A benchmark without seasonality"
        f"</h3><div class='big'>+{pct}</div><p>Dropping hour-of-day terms from log-HAR raises "
        f"its 1-hour loss by {pct}. Against that weakened model, every foundation model wins "
        f"on every asset (ratios ≤ {f['seasonality']['tsfm_vs_no_season_max']:.2f}).</p></div>"
        "<div class='card'><div class='k'>Shortcut 2</div><h3>One hour picks the winner</h3>"
        f"<div class='big'>{cr['ratio_without']:.2f} → {cr['ratio_with']:.2f}</div>"
        f"<p>The crash hour of {esc(cr['hour'])} UTC alone moves {esc(cr['model'])}'s "
        f"{esc(cr['asset'])} ratio across 1. Samples starting just before or after it "
        "give opposite rankings, so models are compared on common windows only.</p></div>"
        "<div class='card'><div class='k'>Shortcut 3</div><h3>Backtesting on training years"
        f"</h3><div class='big'>{pl['fails']} of {pl['series']}</div><p>A "
        "difference-in-differences between pre- and post-release periods cannot isolate "
        f"contamination: its placebo fails on {pl['fails']} of {pl['series']} daily series. "
        "Only a live, timestamped test removes the doubt, which is why this one exists.</p>"
        "</div></div>" + market
    )


def _how_html() -> str:
    """The protocol in four steps, so a first-time reader sees the mechanism before data."""
    steps = [
        (
            "Forecast",
            "Each model forecasts the window's realized variance from data up to one hour "
            "before it opens.",
        ),
        (
            "Seal",
            "The batch is hash-chained into a public ledger at least 15 minutes before the "
            "open and timestamped by two independent RFC 3161 authorities.",
        ),
        (
            "Score",
            "When the window closes, every forecast is scored with QLIKE against the realized "
            "variance of 5-minute returns.",
        ),
        (
            "Finalise",
            "After 72 hours, late exchange data is reconciled and scores become final. Only "
            "final, proven scores enter the pre-registered test.",
        ),
    ]
    items = "".join(f"<li><b>{k}</b><span>{v}</span></li>" for k, v in steps)
    return f"<ol class='how' aria-label='How a forecast is evaluated'>{items}</ol>"


def _footer(now: pd.Timestamp) -> str:
    paper = "<a href='paper.html'>Paper</a> · " if PAPER_HTML.exists() else ""
    return (
        "<footer>"
        f"<p>VolArena, by <a href='{AUTHOR_URL}'>{esc(AUTHOR)}</a>. Protocol "
        f"{config.PROTOCOL_VERSION}, built {_t(now)} UTC.</p>"
        f"<p>{paper}<a href='{REPO}'>Source</a> · "
        f"<a href='{BLOB}/docs/PROTOCOL.md'>Protocol</a> · "
        f"<a href='{BLOB}/docs/PREREGISTRATION.md'>Pre-registration</a> · "
        f"<a href='{BLOB}/docs/DATA_API.md'>Data API</a></p>"
        "<p>Code © 2026 Ahmed Berrada, all rights reserved; forecasts and scores under "
        "CC BY 4.0. Headings set in "
        "Source Serif 4 (SIL Open Font License). TiRex is built with technology from NXAI. "
        "This site sets no cookies and loads nothing from third parties.</p></footer>"
    )


def not_found_html() -> str:
    """GitHub Pages serves 404.html for any unknown path."""
    return (
        _head(CSS, "Page not found · VolArena") + "<main id='content'><header><h1>VolArena</h1>"
        "<p class='tag'>This page does not exist.</p></header>"
        "<p>The leaderboard, the committed forecasts and the paper are all on the "
        f"<a href='{SITE_URL}'>home page</a>. Raw data lives on the "
        f"<a href='{REPO}/tree/live'><code>live</code> branch</a>.</p>"
        "</main></body></html>"
    )


def render(scores: pd.DataFrame, ledger: Ledger, now: pd.Timestamp) -> str:
    now = pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    lb = leaderboard(scores) if not scores.empty else pd.DataFrame()
    entries = ledger.entries()
    proofs = _proof_times(ledger.root)
    records = ledger.records()
    parts = [
        _head(CSS),
        "<a class='skip' href='#content'>Skip to content</a>",
        "<main id='content'><header><h1>VolArena</h1>",
        "<p class='tag'>Volatility forecasts, committed before the market moves.</p>",
        "<p class='lede'>A live benchmark of realized-volatility forecasts for BTC, ETH and "
        "SOL over the next hour, day and week: econometric models against five time-series "
        "foundation models and the options market. Every forecast is sealed before its "
        "window opens, so nothing on this page can be fitted after the fact.</p>",
        "<p class='lede-note'>A methodological audit, not a trading signal: one venue "
        "(Binance spot), three highly correlated assets.</p>",
        _how_html(),
        "</header>",
        _facts(entries, proofs, scores, now, ledger),
        "<nav aria-label='Sections'><a href='#findings'>Findings</a>"
        "<a href='#upcoming'>Committed</a>"
        "<a href='#h-1h'>1 hour</a><a href='#h-1d'>1 day</a><a href='#h-1w'>1 week</a>"
        "<a href='#verify'>Verify</a><a href='#results'>Results</a>"
        "<a href='#data'>Data</a>"
        + ("<a href='paper.html'>Paper</a>" if PAPER_HTML.exists() else "")
        + "</nav>",
        _findings_html(load_findings()),
        _upcoming_html(upcoming(ledger, proofs, now), now),
        _boards_html(scores, lb, records),
        _verify_html(entries),
        _results_html(scores, now),
        "<h2 id='data'>Data</h2>"
        "<p>Everything on this page is computed from public files on the <code>live</code> "
        f"branch. <a href='{BLOB}/docs/DATA_API.md'>DATA_API.md</a> documents every file, "
        "field and unit; <a href='api.json'>api.json</a> indexes the raw URLs and "
        "<a href='leaderboard.json'>leaderboard.json</a> holds the table above. No exchange "
        "price is published, only derived statistics.</p>",
        _footer(now),
        "</main></body></html>",
    ]
    return "\n".join(parts)


def api_index(now: pd.Timestamp, ledger: Ledger) -> dict:
    entries = ledger.entries()
    days = sorted({e["file"].removeprefix("forecasts/").removesuffix(".jsonl") for e in entries})
    return {
        "schema_version": API_SCHEMA_VERSION,
        "protocol": config.PROTOCOL_VERSION,
        "updated": pd.Timestamp(now).isoformat(),
        "docs": f"{BLOB}/docs/DATA_API.md",
        "base": RAW,
        "files": {
            "hourly": {
                "url": RAW + "/data/hourly/{asset}/{yyyy_mm}.csv",
                "format": "csv",
                "assets": ASSET_NAMES,
            },
            "forecasts": {
                "url": RAW + "/live/forecasts/{date}.jsonl",
                "format": "jsonl",
                "dates": days,
            },
            "ledger": {"url": f"{RAW}/live/ledger.jsonl", "format": "jsonl"},
            "tsa": {
                "url": RAW + "/live/tsa/{seq}.{tsa}.tsr",
                "format": "der",
                "tsa": ["freetsa", "digicert"],
                "seq_range": [0, entries[-1]["seq"]] if entries else [],
            },
            "proofs": {"url": f"{RAW}/live/proofs.csv", "format": "csv"},
            "scores": {"url": f"{RAW}/live/scores.csv", "format": "csv"},
            "reconcile": {"url": f"{RAW}/live/reconcile.csv", "format": "csv"},
            "leaderboard": {"url": f"{SITE_URL}leaderboard.json", "format": "json"},
        },
        "chain_head": entries[-1]["hash"] if entries else None,
        "ledger_entries": len(entries),
    }


def build(
    now: pd.Timestamp, live_dir: Path = config.LIVE_DIR, site_dir: Path = config.SITE_DIR
) -> Path:
    path = live_dir / "scores.csv"
    scores = pd.read_csv(path) if path.exists() else pd.DataFrame()
    ledger = Ledger(live_dir)
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "index.html").write_text(render(scores, ledger, now))
    lb = leaderboard(scores) if not scores.empty else pd.DataFrame()
    (site_dir / "leaderboard.json").write_text(
        json.dumps(
            {
                "schema_version": API_SCHEMA_VERSION,
                "updated": pd.Timestamp(now).isoformat(),
                "rows": json.loads(lb.to_json(orient="records")) if not lb.empty else [],
            },
            indent=1,
        )
    )
    (site_dir / "api.json").write_text(json.dumps(api_index(now, ledger), indent=1))
    if PAPER_HTML.exists():  # the paper draft is served next to the leaderboard
        import shutil

        shutil.copyfile(PAPER_HTML, site_dir / "paper.html")
    if OG_IMAGE.exists():
        import shutil

        shutil.copyfile(OG_IMAGE, site_dir / "og.png")
    if SITE_ASSETS.exists():
        import shutil

        shutil.copytree(SITE_ASSETS, site_dir, dirs_exist_ok=True)
    (site_dir / "404.html").write_text(not_found_html())
    return site_dir / "index.html"
