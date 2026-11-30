"""Command line: ``volarena <command>``. See README.md for the full workflow."""

from __future__ import annotations

import argparse
import logging
import sys

import pandas as pd

from volarena import config


def _now(args) -> pd.Timestamp:
    from volarena.live import now_utc
    from volarena.windows import to_utc

    return to_utc(args.now) if getattr(args, "now", None) else now_utc()


def cmd_backfill(args) -> int:
    """Download the archive month by month, derive hourly rows, store them."""
    from volarena.data import binance, store
    from volarena.data.hourly import hourly_from_minutes

    assets = [config.ASSET_BY_NAME[a] for a in args.assets]
    months = pd.period_range(args.start, args.end, freq="M")
    for a in assets:
        prev_tail = None
        for m in months:
            s = binance.archive_month(a.symbol, str(m))
            if s is None:
                logging.info("%s %s: not in archive", a.name, m)
                prev_tail = None  # never forward-fill across a missing file
                continue
            if prev_tail is not None:  # carry the previous month's last bar across the seam
                s = pd.concat([prev_tail, s])
            n = store.upsert(a.name, hourly_from_minutes(s))
            prev_tail = s.iloc[-1:]
            logging.info("%s %s: %d hourly rows", a.name, m, n)
        # Days after the last archived month, up to yesterday, from the daily archive.
        first_day = (months[-1] + 1).start_time
        yesterday = pd.Timestamp.now(tz="UTC").normalize() - pd.Timedelta(days=1)
        for d in pd.date_range(first_day, yesterday.tz_localize(None), freq="D"):
            s = binance.archive_day(a.symbol, d.strftime("%Y-%m-%d"))
            if s is None:
                prev_tail = None
                continue
            if prev_tail is not None:
                s = pd.concat([prev_tail, s])
            store.upsert(a.name, hourly_from_minutes(s))
            prev_tail = s.iloc[-1:]
        logging.info("%s: daily archive filled up to %s", a.name, yesterday.date())
    return 0


def cmd_update(args) -> int:
    from volarena.live import update

    print(update(_now(args)))
    return 0


def cmd_forecast(args) -> int:
    from volarena.live import issue, stamp

    e = issue(_now(args))
    if e is None:
        print("nothing due")
        return 0
    print(f"ledger entry {e['seq']}: {e['n_lines']} forecasts")
    if not getattr(args, "no_stamp", False):
        print("timestamps:", stamp(e))
    return 0


def cmd_score(args) -> int:
    from volarena.live import proofs, score

    if getattr(args, "no_stamp", False):
        n = score(_now(args))
    else:
        known = proofs()
        n = score(
            _now(args),
            proof=lambda r: known.get((r["model"], r["asset"], r["horizon"], r["window_start"])),
        )
    print(f"{n} forecasts scored")
    return 0


def cmd_reconcile(args) -> int:
    from volarena.live import reconcile

    print(f"{reconcile(_now(args), days=args.days)} hourly rows reconciled with the archive")
    return 0


def cmd_verify_tsa(args) -> int:
    """Every ledger entry has at least one verified RFC 3161 token before its first window."""
    from volarena.ledger import Ledger
    from volarena.live import now_utc, proofs

    known = proofs()
    bad = 0
    since = now_utc() - pd.Timedelta(hours=args.since_hours)
    for e, recs in Ledger(config.LIVE_DIR).batches():
        if pd.Timestamp(e["issued_at"]) < since:
            continue
        first = min(pd.Timestamp(r["window_start"]) for r in recs)
        t = known.get(
            (recs[0]["model"], recs[0]["asset"], recs[0]["horizon"], recs[0]["window_start"])
        )
        if t is None or t >= first:
            bad += 1
            print(f"UNPROVEN entry {e['seq']}: proof {t}, first window {first}")
    print("tsa OK" if not bad else f"{bad} unproven entries")
    return 1 if bad else 0


def cmd_site(args) -> int:
    from volarena.site import build

    print(build(_now(args)))
    return 0


def cmd_verify(args) -> int:
    from volarena.ledger import Ledger

    problems = Ledger(config.LIVE_DIR).verify()
    for p in problems:
        print("FAIL", p)
    print("ledger OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def cmd_verify_timing(args) -> int:
    from volarena.ledger import verify_timing

    problems = verify_timing(config.LIVE_DIR, config.REPO_ROOT)
    for p in problems:
        print("FAIL", p)
    print("timing OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def cmd_guard_push(args) -> int:
    """Exit 1 if any not-yet-pushed ledger entry would be published too late."""
    from volarena.ledger import late_unpushed
    from volarena.live import now_utc

    problems = late_unpushed(config.LIVE_DIR, args.pushed_entries, now_utc(), args.margin)
    for p in problems:
        print("LATE", p)
    return 1 if problems else 0


def cmd_watchdog(args) -> int:
    from volarena.ledger import Ledger
    from volarena.live import now_utc

    entries = Ledger(config.LIVE_DIR).entries()
    if not entries:
        print("no ledger entries yet")
        return 0
    age = now_utc() - pd.Timestamp(entries[-1]["issued_at"])
    print(f"last forecast batch issued {age} ago")
    return 1 if age > pd.Timedelta(hours=args.max_age_hours) else 0


def cmd_run(args) -> int:
    """The scheduled job: update, forecast, score, site. Each step is guarded so that one
    failure (one asset's feed, one step) never prevents the others. Returns 1 if any step
    failed, so the workflow reports it."""
    from volarena.live import update

    rc = 0
    result = update(_now(args))
    print(result)
    if any(isinstance(v, str) for v in result.values()):
        rc = 1
    steps = [cmd_forecast, cmd_score, cmd_site]
    if _now(args).hour == config.RECONCILE_HOUR_UTC:
        args.days = 3
        steps.insert(0, cmd_reconcile)
    for step in steps:
        try:
            step(args)
        except Exception as exc:
            logging.exception("%s failed: %r", step.__name__, exc)
            rc = 1
    return rc


def cmd_backtest(args) -> int:
    from volarena import backtest
    from volarena.data import store
    from volarena.models import all_models, baseline_models
    from volarena.windows import Horizon

    full = store.load(args.asset)
    full.attrs["asset"] = args.asset
    models = baseline_models() if args.baselines_only else all_models()
    if args.models:
        models = [m for m in models if m.name in args.models]
    out = backtest.run(
        full,
        Horizon(args.horizon),
        models,
        args.start,
        args.end,
        step=args.step,
    )
    out.to_csv(args.out, index=False)
    summary = out.groupby("model")[["qlike", "mse"]].mean().sort_values("qlike")
    print(summary.to_string())
    return 0


def cmd_report(args) -> int:
    from pathlib import Path

    from volarena.report import summarize, to_markdown

    results = {}
    for f in sorted(Path(args.dir).glob("bt_*_*.csv")):
        _, asset, horizon = f.stem.split("_")[:3]
        results[(asset, horizon)] = summarize(f, horizon)
    md = to_markdown(results)
    Path(args.out).write_text(md)
    print(md)
    return 0


# Sub-commands whose options belong to another module's own parser.
DELEGATED = {
    "analyze": "volarena.analysis",
    "look": "volarena.sequential",
    "risk": "volarena.risk",
    "live-report": "volarena.operations",
    "check-pins": "volarena.pins",
}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] in DELEGATED:
        import importlib

        return importlib.import_module(DELEGATED[argv[0]]).main(argv[1:])
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    p = argparse.ArgumentParser(prog="volarena")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("backfill", help="download history from the Binance archive")
    b.add_argument("--start", default="2020-01")
    b.add_argument("--end", required=True, help="last month, YYYY-MM")
    b.add_argument("--assets", nargs="+", default=[a.name for a in config.ASSETS])
    b.set_defaults(fn=cmd_backfill)

    for name, fn in [
        ("update", cmd_update),
        ("forecast", cmd_forecast),
        ("score", cmd_score),
        ("site", cmd_site),
        ("run", cmd_run),
    ]:
        s = sub.add_parser(name)
        s.add_argument("--now", help="override the clock (UTC), for replays and tests")
        s.add_argument(
            "--no-stamp",
            action="store_true",
            help="skip RFC 3161 timestamping and proof checks (local tests only)",
        )
        s.set_defaults(fn=fn)
    rc = sub.add_parser("reconcile", help="overwrite recent hours from the daily archive")
    rc.add_argument("--now")
    rc.add_argument("--days", type=int, default=3)
    rc.set_defaults(fn=cmd_reconcile)
    vt = sub.add_parser("verify-tsa", help="check RFC 3161 proofs of recent entries")
    vt.add_argument("--since-hours", type=float, default=48)
    vt.set_defaults(fn=cmd_verify_tsa)

    sub.add_parser("verify", help="check the ledger hash chain").set_defaults(fn=cmd_verify)
    sub.add_parser("verify-timing", help="check commit dates against window starts").set_defaults(
        fn=cmd_verify_timing
    )
    g = sub.add_parser("guard-push", help="refuse to publish entries that would be late")
    g.add_argument("--pushed-entries", type=int, required=True)
    g.add_argument("--margin", type=float, default=2.0, help="minutes")
    g.set_defaults(fn=cmd_guard_push)
    w = sub.add_parser("watchdog", help="fail if the live job has gone quiet")
    w.add_argument("--max-age-hours", type=float, default=3)
    w.set_defaults(fn=cmd_watchdog)

    t = sub.add_parser("backtest")
    t.add_argument("--asset", required=True)
    t.add_argument("--horizon", choices=["1h", "1d", "1w"], required=True)
    t.add_argument("--start", required=True)
    t.add_argument("--end", required=True)
    t.add_argument("--step", type=int, default=1)
    t.add_argument("--models", nargs="*")
    t.add_argument("--baselines-only", action="store_true")
    t.add_argument("--out", required=True)
    t.set_defaults(fn=cmd_backtest)

    an = sub.add_parser(
        "analyze", help="pre-registered analysis (H1-H4, MCS) of backtest or live results"
    )
    an.add_argument("rest", nargs=argparse.REMAINDER, help="arguments for volarena.analysis")
    an.set_defaults(fn=lambda a: __import__("volarena.analysis", fromlist=["main"]).main(a.rest))
    lk = sub.add_parser("look", help="group-sequential confirmatory look (amendment A4)")
    lk.add_argument("rest", nargs=argparse.REMAINDER, help="arguments for volarena.sequential")
    lk.set_defaults(fn=lambda a: __import__("volarena.sequential", fromlist=["main"]).main(a.rest))
    r = sub.add_parser("report", help="summarise backtest CSVs into Markdown")
    r.add_argument("--dir", default="results")
    r.add_argument("--out", default="results/BACKTEST.md")
    r.set_defaults(fn=cmd_report)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
