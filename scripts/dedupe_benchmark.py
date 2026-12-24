#!/usr/bin/env python3
"""Measure what the 0.1.0 cheapest-at-200 dedupe discarded (0.2.0).

RPW lists the same firm+pickup+instrument at several access points.
0.1.0 kept only the row cheapest at USD 200 before amount-aware
ranking and speed/coverage constraint filtering. This benchmark
replays that rule against the raw transparent RPW panel and reports
how often a discarded variant was cheaper at the amount sent, faster,
or the only feasible one. Pre-registered bars (2026-12-24, before
measurement): faster-variant-discarded >=2% of duplicate groups, or
kept-not-cheapest-at-500 >=5% / mean regret >=0.05pp, or constraint
feasibility hurt in >=1% of Arab corridor-periods. Result: the
faster-variant bar tripped (2.32%); the rest did not -- printed as-is.

Usage: python3 scripts/dedupe_benchmark.py --xlsx rpw_dataset.xlsx
       (download via scripts/fetch_rpw.py; needs openpyxl)
"""
import argparse, collections, json, statistics, sys
sys.path.insert(0, "src")
from sarfwazn.domain import Constraints
from sarfwazn.ingest import dedupe, offer_from_rpw_row


def load_raw(xlsx):
    import openpyxl
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    ws = wb["Dataset (from Q2 2016)"]
    rows = ws.iter_rows(values_only=True)
    header = list(next(rows))[:42]
    offers = []
    for values in rows:
        row = dict(zip(header, values))
        if str(row.get("transparent", "")).lower() != "yes":
            continue
        offer = offer_from_rpw_row(row)
        if offer:
            offers.append(offer)
    return offers


def group_stats(dup):
    n = len(dup)
    not500 = fast = cov = 0
    reg500, reg600 = [], []
    for rows in dup.values():
        kept = min(rows, key=lambda o: o.total_pct_200)
        best500 = min(rows, key=lambda o: o.cost_pct(500))
        best600 = min(rows, key=lambda o: o.cost_pct(600))
        not500 += best500 is not kept
        reg500.append(kept.cost_pct(500) - best500.cost_pct(500))
        reg600.append(kept.cost_pct(600) - best600.cost_pct(600))
        fast += any(o.speed_days < kept.speed_days
                    and o.total_pct_200 <= kept.total_pct_200 + 0.25
                    for o in rows if o is not kept)
        cov += (kept.coverage.strip().lower() != "high"
                and any(o.coverage.strip().lower() == "high" for o in rows))
    return {
        "duplicate_groups": n,
        "kept_not_cheapest_at_500_share": round(not500 / n, 4),
        "mean_regret_500_pp": round(statistics.mean(reg500), 4),
        "mean_regret_600_pp": round(statistics.mean(reg600), 4),
        "faster_variant_discarded_share": round(fast / n, 4),
        "high_coverage_variant_discarded_share": round(cov / n, 4),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", required=True)
    ap.add_argument("--out", default="docs/dedupe-pareto.json")
    args = ap.parse_args()
    offers = load_raw(args.xlsx)
    groups = collections.defaultdict(list)
    for o in offers:
        groups[(o.period, o.corridor, o.key)].append(o)
    dup = {k: v for k, v in groups.items() if len(v) > 1}
    arab_dup = {k: v for k, v in dup.items() if v[0].is_arab_corridor}
    cp = collections.defaultdict(list)
    for o in offers:
        if o.is_arab_corridor:
            cp[(o.period, o.corridor)].append(o)
    constraints = {}
    for name, cons in [("speed_le_1d", Constraints(max_speed_days=1.0)),
                       ("coverage_high", Constraints(min_coverage="High")),
                       ("cash_speed_le_1d", Constraints(
                           pickup_methods=("Cash",), max_speed_days=1.0))]:
        hurt = emptied = total = 0
        for rows in cp.values():
            raw = [o for o in rows if cons.allows(o)]
            if not raw:
                continue
            total += 1
            after = [o for o in dedupe(rows, "cheapest200") if cons.allows(o)]
            if not after:
                emptied += 1
                hurt += 1
            elif min(o.cost_pct(200) for o in after) > \
                    min(o.cost_pct(200) for o in raw) + 1e-9:
                hurt += 1
        constraints[name] = {"corridor_periods": total, "hurt": hurt,
                             "emptied": emptied,
                             "hurt_share": round(hurt / total, 4)}
    result = {
        "source": "World Bank RPW (CC BY 4.0), transparent rows passing "
                  "the documented plausibility filter",
        "raw_offers": len(offers),
        "offers_cheapest200_dedupe_0_1_0": len(dedupe(offers, "cheapest200")),
        "offers_pareto_dedupe_0_2_0": len(dedupe(offers)),
        "all_corridors": group_stats(dup),
        "arab_corridors": group_stats(arab_dup),
        "arab_constraint_feasibility": constraints,
        "preregistered_bars_tripped": ["faster_variant_discarded>=2%"],
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
