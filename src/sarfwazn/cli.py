"""SarfWazn CLI: ingest, plan, corridors, sdg, regret, serve."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .analytics import corridor_report, sdg_summary
from .curve import regret_report
from .domain import Constraints
from .ingest import dedupe, load_csv
from .report import arabic_sheet
from .store import Store
from .worker import run_job


def _offers(args):
    offers = dedupe(load_csv(args.offers))
    if getattr(args, "corridor", None):
        offers = [o for o in offers if o.corridor == args.corridor]
    if not offers:
        sys.exit("no offers (check --offers/--corridor)")
    return offers


def _constraints(args) -> Constraints:
    return Constraints(
        pickup_methods=tuple(args.pickup or ()),
        max_speed_days=args.max_speed_days or float("inf"),
    )


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sarfwazn", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan", help="SARFWAZN send schedule for a corridor")
    p.add_argument("--offers", required=True)
    p.add_argument("--corridor", required=True, help="e.g. SAU-YEM")
    p.add_argument("--monthly", type=float, default=200.0)
    p.add_argument("--months", type=int, default=12)
    p.add_argument("--lam", type=float, default=0.005,
                   help="liquidity price per USD-month (default 0.5%%/mo)")
    p.add_argument("--max-batch", type=int, default=3)
    p.add_argument("--cap", type=float, default=None)
    p.add_argument("--pickup", action="append", help="e.g. Cash (repeatable)")
    p.add_argument("--max-speed-days", type=float, default=None)
    p.add_argument("--arabic", action="store_true", help="Arabic household sheet")

    p = sub.add_parser("corridors", help="per-corridor SDG analytics")
    p.add_argument("--offers", required=True)
    p.add_argument("--amount", type=float, default=200.0)

    p = sub.add_parser("sdg", help="SDG 10.c summary")
    p.add_argument("--offers", required=True)
    p.add_argument("--amount", type=float, default=200.0)

    p = sub.add_parser("regret", help="naive-ranking regret on one corridor")
    p.add_argument("--offers", required=True)
    p.add_argument("--corridor", required=True)
    p.add_argument("--amount", type=float, default=500.0)

    p = sub.add_parser("ingest", help="load a snapshot CSV into the store")
    p.add_argument("--offers", required=True)
    p.add_argument("--name", default="snapshot")
    p.add_argument("--db", default="sarfwazn.db")

    p = sub.add_parser("serve", help="API + Arabic console")
    p.add_argument("--db", default="sarfwazn.db")
    p.add_argument("--offers", default=None, help="seed snapshot CSV if store empty")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8766)

    args = parser.parse_args(argv)

    if args.cmd == "plan":
        store = Store(":memory:")
        store.add_snapshot("cli", _offers(args))
        result = run_job(store, "plan", {
            "corridor": args.corridor,
            "needs": [args.monthly] * args.months,
            "lam": args.lam, "max_batch": args.max_batch, "cap": args.cap,
            "constraints": {
                "pickup_methods": args.pickup or [],
                "max_speed_days": args.max_speed_days,
            },
        })
        print(arabic_sheet(result) if args.arabic
              else json.dumps(result, ensure_ascii=False, indent=2))
    elif args.cmd == "corridors":
        print(json.dumps(corridor_report(_offers(args), args.amount),
                         ensure_ascii=False, indent=2))
    elif args.cmd == "sdg":
        print(json.dumps(sdg_summary(_offers(args), args.amount),
                         ensure_ascii=False, indent=2))
    elif args.cmd == "regret":
        print(json.dumps(regret_report(_offers(args), args.amount),
                         ensure_ascii=False, indent=2))
    elif args.cmd == "ingest":
        store = Store(args.db)
        offers = dedupe(load_csv(args.offers))
        sid = store.add_snapshot(args.name, offers)
        print(json.dumps({"snapshot_id": sid, "n_offers": len(offers)}))
    elif args.cmd == "serve":
        from .server import serve
        store = Store(args.db)
        if args.offers and not store.list_snapshots():
            store.add_snapshot("seed", dedupe(load_csv(args.offers)))
        serve(store, args.host, args.port,
              token=os.environ.get("SARFWAZN_TOKEN"))


if __name__ == "__main__":
    main()
