"""Operations report of the live benchmark: coverage, gaps, statuses, proofs, lead times.

A live benchmark is only credible if its missing data are reported and shown not to line up
with the outcome. In particular, outages that happen during crashes (exchange APIs saturate
exactly then) would bias the comparison. This module measures it.

    uv run volarena live-report --out docs/live-report.md   (VOLARENA_ROOT = the state dir)
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from volarena import config
from volarena.data import store
from volarena.ledger import Ledger
from volarena.windows import Horizon, to_utc

LIVE_START = pd.Timestamp("2026-11-29T17:00:00Z")  # first issued window (genesis entry)


def _expected(h: Horizon, first: pd.Timestamp, now: pd.Timestamp) -> pd.DatetimeIndex:
    """Window starts of horizon h whose issuance slot had closed by ``now``."""
    last_due = now + pd.Timedelta(minutes=config.MIN_LEAD_MINUTES)  # slot closes at S - lead
    return h.starts(first, last_due - pd.Timedelta(seconds=1))


def coverage(records: pd.DataFrame, now: pd.Timestamp) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per (horizon, model, asset): expected / issued windows; and the list of gaps (expected
    windows with no forecast from ANY model for that asset)."""
    rows, gaps = [], []
    for h in Horizon:
        sub = records[records["horizon"] == h.value]
        if sub.empty:
            continue
        first = sub["window_start"].min()
        exp = _expected(h, first, now)
        for a in sorted(sub["asset"].unique()):
            sa = sub[sub["asset"] == a]
            any_model = set(sa["window_start"])
            for w in exp:
                if w not in any_model:
                    gaps.append({"horizon": h.value, "asset": a, "window_start": w})
            for m, g in sa.groupby("model"):
                m_first = g["window_start"].min()
                m_exp = exp[exp >= m_first]
                rows.append(
                    {
                        "horizon": h.value,
                        "asset": a,
                        "model": m,
                        "from": m_first,
                        "expected": len(m_exp),
                        # only windows whose slot has closed, so coverage <= 1
                        "issued": len(set(g["window_start"]) & set(m_exp)),
                        "coverage": len(set(g["window_start"]) & set(m_exp)) / max(len(m_exp), 1),
                    }
                )
    return pd.DataFrame(rows), pd.DataFrame(gaps)


def gap_neutrality(gaps: pd.DataFrame, data_dir: Path) -> pd.DataFrame:
    """For 1h gaps: realized RV of the missed windows against the asset's median hourly RV
    over the live period (ratio > 1 means outages fell on more volatile hours)."""
    out = []
    g1 = gaps[gaps["horizon"] == "1h"] if len(gaps) else gaps
    for a, g in g1.groupby("asset") if len(g1) else []:
        h = store.load(a, data_dir)
        live = h.loc[LIVE_START:]
        med = live["rv"][live["valid"]].median()
        rv = h["rv"].reindex(pd.DatetimeIndex(g["window_start"]))
        out.append(
            {
                "asset": a,
                "missed_1h_windows": len(g),
                "median_rv_missed / median_rv_live": float(rv.median() / med)
                if med and rv.notna().any()
                else np.nan,
            }
        )
    return pd.DataFrame(out)


def proof_stats(ledger: Ledger) -> dict:
    tsa_dir = ledger.root / "tsa"
    entries = ledger.entries()
    n_tok = []
    for e in entries:
        n_tok.append(len(list(tsa_dir.glob(f"{e['seq']}.*.tsr"))) if tsa_dir.exists() else 0)
    leads = []
    for e, recs in ledger.batches():
        issued = to_utc(e["issued_at"])
        leads.append(min(to_utc(r["window_start"]) for r in recs) - issued)
    leads_min = [x.total_seconds() / 60 for x in leads]
    return {
        "entries": len(entries),
        "entries_with_2_tokens": int(sum(n == 2 for n in n_tok)),
        "entries_with_1_token": int(sum(n == 1 for n in n_tok)),
        "entries_with_0_tokens": int(sum(n == 0 for n in n_tok)),
        "lead_minutes_min": round(min(leads_min), 1) if leads_min else None,
        "lead_minutes_median": round(float(np.median(leads_min)), 1) if leads_min else None,
    }


def report(
    live_dir: Path = config.LIVE_DIR,
    data_dir: Path = config.DATA_DIR,
    now: pd.Timestamp | None = None,
) -> dict:
    now = to_utc(now) if now is not None else pd.Timestamp.now(tz="UTC")
    led = Ledger(live_dir)
    recs = pd.DataFrame(led.records())
    if recs.empty:
        return {"now": now.isoformat(), "empty": True}
    recs["window_start"] = pd.to_datetime(recs["window_start"], utc=True)
    cov, gaps = coverage(recs, now)
    scores_path = live_dir / "scores.csv"
    status = pd.DataFrame()
    if scores_path.exists():
        s = pd.read_csv(scores_path)
        if "final" not in s:
            s["final"] = False
        status = s.groupby(["horizon", "status", "final"]).size().rename("n").reset_index()
    return {
        "now": now.isoformat(),
        "coverage": cov,
        "gaps": gaps,
        "gap_neutrality": gap_neutrality(gaps, data_dir),
        "status": status,
        "proofs": proof_stats(led),
    }


def to_markdown(r: dict) -> str:
    if r.get("empty"):
        return "# Live operations report\n\nNo ledger entries yet.\n"
    out = [
        f"# Live operations report\n\nGenerated {r['now'][:16]} UTC by `volarena live-report`."
        " Coverage counts windows whose issuance slot had closed.\n"
    ]
    cov = r["coverage"]
    agg = cov.groupby(["horizon", "model"])[["expected", "issued"]].sum().reset_index()
    agg["coverage"] = agg["issued"] / agg["expected"].clip(lower=1)
    out.append("## Coverage by horizon and model (all assets)\n")
    out.append(agg.to_markdown(index=False, floatfmt=".3f"))
    g = r["gaps"]
    out.append(f"\n## Gaps (no model issued)\n\n{len(g)} window(s).")
    if len(g):
        gg = g.copy()
        gg["window_start"] = gg["window_start"].dt.strftime("%Y-%m-%d %H:%M")
        out.append(
            gg.groupby(["horizon", "asset"])["window_start"]
            .apply(lambda x: ", ".join(x))
            .reset_index()
            .to_markdown(index=False)
        )
    gn = r["gap_neutrality"]
    if len(gn):
        out.append("\n### Were the gaps on volatile hours?\n")
        out.append(gn.to_markdown(index=False, floatfmt=".2f"))
    st = r["status"]
    if len(st):
        out.append("\n## Score statuses\n")
        out.append(st.to_markdown(index=False))
    out.append("\n## Proofs and lead times\n")
    out.append("\n".join(f"- {k.replace('_', ' ')}: {v}" for k, v in r["proofs"].items()))
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="volarena live-report")
    ap.add_argument("--out", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--now", default=None)
    a = ap.parse_args(argv)
    r = report(now=a.now)
    md = to_markdown(r)
    if a.out:
        Path(a.out).write_text(md)
    else:
        print(md)
    if a.json:
        Path(a.json).write_text(
            json.dumps(
                {
                    k: (v.to_dict("records") if isinstance(v, pd.DataFrame) else v)
                    for k, v in r.items()
                },
                default=str,
                indent=1,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
