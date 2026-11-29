"""Static leaderboard: ``site/index.html`` + ``site/leaderboard.json``, no build step.

Ranks by mean QLIKE over the *common* windows of each (asset, horizon): a window counts
only if every listed model has an ``ok`` score for it, so all models are compared on the
same sample.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

import numpy as np
import pandas as pd

from volarena import config
from volarena.ledger import Ledger
from volarena.report import benchmark
from volarena.scoring import diebold_mariano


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
        for m in keep:
            bench = benchmark(horizon)
            dm = (
                diebold_mariano(common[m], common[bench])
                if bench in common and m != bench
                else None
            )
            out.append(
                {
                    "asset": asset,
                    "horizon": horizon,
                    "model": m,
                    "family": g.loc[g["model"] == m, "family"].iloc[0],
                    "n": len(common),
                    "qlike": float(common[m].mean()) if len(common) else np.nan,
                    "mse": float(mse_wide.loc[common.index, m].mean()) if len(common) else np.nan,
                    "vs_har_p": dm.p_value if dm else np.nan,
                }
            )
    df = pd.DataFrame(out)
    if df.empty:
        return df
    df["rank"] = df.groupby(["asset", "horizon"])["qlike"].rank(method="min")
    return df.sort_values(["horizon", "asset", "rank"])


CSS = """
:root{--bg:#fbfaf7;--fg:#1d1d1b;--mute:#6b6a65;--line:#e4e1da;--acc:#1f5f8b;--card:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--fg:#ecebe6;--mute:#9c9a92;
--line:#2e2d2a;--acc:#7fb3d9;--card:#1c1c1a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:960px;margin:0 auto;padding:32px 16px}h1{font-size:28px;margin:0 0 4px}
h2{font-size:18px;margin:32px 0 8px}p{color:var(--mute);margin:4px 0}a{color:var(--acc)}
.wrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th:nth-child(-n+3),td:nth-child(-n+3){text-align:left}th{font-weight:600;color:var(--mute)}
tr:last-child td{border-bottom:0}.fam{color:var(--mute)}
"""


def render(scores: pd.DataFrame, ledger: Ledger, now: pd.Timestamp) -> str:
    lb = leaderboard(scores) if not scores.empty else pd.DataFrame()
    entries = ledger.entries()
    head = entries[-1]["hash"][:16] if entries else "none"
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<title>VolArena leaderboard</title>",
        f"<style>{CSS}</style></head><body><main>",
        "<h1>VolArena</h1>",
        "<p>Live realized-volatility forecasts, committed before each window opens and "
        "scored after it closes. Lower QLIKE is better. "
        "<a href='https://github.com/Ahmed-Berrada/volarena/blob/main/docs/PROTOCOL.md'>"
        "Protocol</a>.</p>",
        f"<p>Updated {now:%Y-%m-%d %H:%M} UTC · {len(entries)} ledger entries · "
        f"chain head <code>{head}</code></p>",
    ]
    if lb.empty:
        parts.append(
            "<h2>No scored windows yet</h2><p>The first windows close within the "
            "hour after the live start.</p>"
        )
    groups = [] if lb.empty else lb.groupby(["horizon", "asset"], sort=False)
    for (horizon, asset), g in groups:
        parts.append(
            f"<h2>{html.escape(asset)} · {html.escape(horizon)} "
            f"<span class='fam'>({int(g['n'].iloc[0])} windows)</span></h2>"
        )
        parts.append(
            "<div class='wrap'><table><thead><tr><th>#</th><th>Model</th>"
            "<th>Family</th><th>QLIKE</th><th>MSE</th><th>DM p vs benchmark</th>"
            "</tr></thead><tbody>"
        )
        for _, r in g.iterrows():
            p = "" if np.isnan(r["vs_har_p"]) else f"{r['vs_har_p']:.3f}"
            parts.append(
                f"<tr><td>{int(r['rank'])}</td><td>{html.escape(r['model'])}</td>"
                f"<td class='fam'>{html.escape(r['family'])}</td><td>{r['qlike']:.4f}</td>"
                f"<td>{r['mse']:.3e}</td><td>{p}</td></tr>"
            )
        parts.append("</tbody></table></div>")
    parts.append("</main></body></html>")
    return "\n".join(parts)


def build(
    now: pd.Timestamp, live_dir: Path = config.LIVE_DIR, site_dir: Path = config.SITE_DIR
) -> Path:
    path = live_dir / "scores.csv"
    scores = pd.read_csv(path) if path.exists() else pd.DataFrame()
    site_dir.mkdir(parents=True, exist_ok=True)
    (site_dir / "index.html").write_text(render(scores, Ledger(live_dir), now))
    lb = leaderboard(scores) if not scores.empty else pd.DataFrame()
    (site_dir / "leaderboard.json").write_text(
        json.dumps(
            {
                "updated": now.isoformat(),
                "rows": json.loads(lb.to_json(orient="records")) if not lb.empty else [],
            },
            indent=1,
        )
    )
    return site_dir / "index.html"
