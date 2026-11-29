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
    from volarena.live import issue

    e = issue(_now(args))
    print("nothing due" if e is None else f"ledger entry {e['seq']}: {e['n_lines']} forecasts")
    return 0


def cmd_score(args) -> int:
    from volarena.live import score

    print(f"{score(_now(args))} forecasts scored")
    return 0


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
    """The scheduled job: update, forecast, score, site. A data failure skips forecasting
    (stale data would be flagged anyway) but still scores and rebuilds the site."""
    rc = 0
    try:
        cmd_update(args)
    except Exception as exc:
        logging.error("update failed: %r", exc)
        rc = 1
    if rc == 0:
        cmd_forecast(args)
    cmd_score(args)
    cmd_site(args)
    return rc


def cmd_backtest(args) -> int:
    from volarena import backtest
    from volarena.data import store
    from volarena.models import all_models, baseline_models
    from volarena.windows import Horizon

    full = store.load(args.asset)
    models = baseline_models() if args.baselines_only else all_models()
    if args.models:
        models = [m for m in models if m.name in args.models]
    out = backtest.run(
        full,
        Horizon(args.horizon),
        models,
        args.start,
        args.end,
        refit_hours=args.refit_hours,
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


def main(argv: list[str] | None = None) -> int:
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
        s.set_defaults(fn=fn)

    sub.add_parser("verify", help="check the ledger hash chain").set_defaults(fn=cmd_verify)
    sub.add_parser("verify-timing", help="check commit dates against window starts").set_defaults(
        fn=cmd_verify_timing
    )
    w = sub.add_parser("watchdog", help="fail if the live job has gone quiet")
    w.add_argument("--max-age-hours", type=float, default=3)
    w.set_defaults(fn=cmd_watchdog)

    t = sub.add_parser("backtest")
    t.add_argument("--asset", required=True)
    t.add_argument("--horizon", choices=["1h", "1d", "1w"], required=True)
    t.add_argument("--start", required=True)
    t.add_argument("--end", required=True)
    t.add_argument("--step", type=int, default=1)
    t.add_argument("--refit-hours", type=int, default=168)
    t.add_argument("--models", nargs="*")
    t.add_argument("--baselines-only", action="store_true")
    t.add_argument("--out", required=True)
    t.set_defaults(fn=cmd_backtest)

    r = sub.add_parser("report", help="summarise backtest CSVs into Markdown")
    r.add_argument("--dir", default="results")
    r.add_argument("--out", default="results/BACKTEST.md")
    r.set_defaults(fn=cmd_report)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
