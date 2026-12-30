"""SarfWazn CLI: ingest, plan, corridors, sdg, regret, gate, serve."""
from __future__ import annotations

import argparse
import json
import os
import sys

from .analytics import corridor_report, sdg_summary
from .curve import regret_report
from .domain import Constraints
from .gate import compare_snapshots, format_gate_text
from .ingest import dedupe, load_csv
from .report import arabic_sheet
from .request import (MAX_BATCH_MONTHS, MAX_HORIZON_MONTHS,
                      RequestContractError, finite_number, whole_number)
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
    # 0.4.0: --max-speed-days 0 means "only instant", never unconstrained
    # (pre-0.4.0 `or inf` silently dropped it).
    return Constraints(
        pickup_methods=tuple(args.pickup or ()),
        max_speed_days=(float("inf") if args.max_speed_days is None
                        else finite_number("max_speed_days",
                                           args.max_speed_days, minimum=0.0)),
    )


def main(argv=None):
    try:
        return _main(argv)
    except RequestContractError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(3)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(3)


def _main(argv=None):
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

    p = sub.add_parser("gate", help="CI gate: fail if a candidate price "
                       "snapshot makes corridors materially more expensive")
    p.add_argument("--baseline", required=True, help="baseline offers CSV")
    p.add_argument("--candidate", required=True, help="candidate offers CSV")
    p.add_argument("--amount", type=float, default=200.0)
    p.add_argument("--max-mean-smart-increase-pp", type=float, default=0.1)
    p.add_argument("--max-corridor-smart-increase-pp", type=float, default=0.5)
    p.add_argument("--max-above5-share-increase-pp", type=float, default=1.0)
    p.add_argument("--format", choices=("text", "json"), default="text")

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
        monthly = finite_number("monthly", args.monthly, minimum=0.0,
                                exclusive_minimum=True)
        # 0.9.0: cap before [monthly] * months allocates (exit 3).
        months = whole_number("months", args.months, minimum=1,
                              maximum=MAX_HORIZON_MONTHS)
        lam = finite_number("lam", args.lam, minimum=0.0)
        max_batch = whole_number("max_batch", args.max_batch, minimum=1,
                                 maximum=MAX_BATCH_MONTHS)
        cap = (None if args.cap is None else
               finite_number("cap", args.cap, minimum=0.0,
                             exclusive_minimum=True))
        _constraints(args)  # validate --max-speed-days by name
        store = Store(":memory:")
        store.add_snapshot("cli", _offers(args))
        result = run_job(store, "plan", {
            "corridor": args.corridor,
            "needs": [monthly] * months,
            "lam": lam, "max_batch": max_batch, "cap": cap,
            "constraints": {
                "pickup_methods": args.pickup or [],
                "max_speed_days": args.max_speed_days,
            },
        })
        print(arabic_sheet(result) if args.arabic
              else json.dumps(result, ensure_ascii=False, indent=2))
    elif args.cmd == "corridors":
        amount = finite_number("amount", args.amount, minimum=0.0,
                               exclusive_minimum=True)
        print(json.dumps(corridor_report(_offers(args), amount),
                         ensure_ascii=False, indent=2))
    elif args.cmd == "sdg":
        amount = finite_number("amount", args.amount, minimum=0.0,
                               exclusive_minimum=True)
        print(json.dumps(sdg_summary(_offers(args), amount),
                         ensure_ascii=False, indent=2))
    elif args.cmd == "regret":
        amount = finite_number("amount", args.amount, minimum=0.0,
                               exclusive_minimum=True)
        print(json.dumps(regret_report(_offers(args), amount),
                         ensure_ascii=False, indent=2))
    elif args.cmd == "gate":
        def load(path, label):
            try:
                offers = dedupe(load_csv(path))
            except (OSError, ValueError, KeyError) as exc:
                raise ValueError(f"{label}: cannot load {path}: {exc}")
            if not offers:
                raise ValueError(f"{label}: no offers in {path}")
            return offers
        result = compare_snapshots(
            load(args.baseline, "baseline"), load(args.candidate, "candidate"),
            amount=args.amount,
            max_mean_smart_increase_pp=args.max_mean_smart_increase_pp,
            max_corridor_smart_increase_pp=args.max_corridor_smart_increase_pp,
            max_above5_share_increase_pp=args.max_above5_share_increase_pp)
        print(json.dumps(result, ensure_ascii=False, indent=2)
              if args.format == "json" else format_gate_text(result))
        if not result["passed"]:
            raise SystemExit(1)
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
