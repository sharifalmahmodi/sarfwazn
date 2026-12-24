#!/usr/bin/env python3
"""Reproduce every headline number in README/docs from the full RPW panel.

Usage:
  python3 scripts/fetch_rpw.py --out offers_rpw.csv
  python3 scripts/evaluate.py --offers offers_rpw.csv --out docs/evaluation.json

Definitions (docs/benchmarks.md): transparent services only;
plausibility filter -2% < total cost < 40% at both measured amounts;
access-point duplicates per corridor/period/firm/pickup/
payment-instrument Pareto-collapsed on (cost 200/500, speed,
coverage) since 0.2.0; Arab corridor = source or destination in the 22 Arab states.
"""
import argparse
import json
import sys
from collections import defaultdict
from statistics import mean, median

sys.path.insert(0, "src")
from sarfwazn.analytics import sdg_summary
from sarfwazn.curve import cheapest, fee_only_choice
from sarfwazn.domain import Constraints
from sarfwazn.forecast import ewma
from sarfwazn.ingest import dedupe, load_csv
from sarfwazn.sarfwazn import fixed_batch_baseline, monthly_baseline, plan_schedule, split_send_gain

CASH = Constraints(pickup_methods=("Cash",))


def group(offers):
    out = defaultdict(list)
    for o in offers:
        out[(o.period, o.corridor)].append(o)
    return out


def regret_and_curve(groups):
    rows = []
    for (period, corridor), offers in groups.items():
        if period < "2023_1Q" or not offers[0].is_arab_corridor or len(offers) < 3:
            continue
        best500 = cheapest(offers, 500)
        # Expected cost under random tie-breaking among argmin offers:
        # many providers advertise a zero fee, so a fee-only ranking is
        # mostly a tie, and first-row tie-breaking would be arbitrary.
        def expected_cost(key, amount):
            best_key = min(key(o) for o in offers)
            tied = [o for o in offers if abs(key(o) - best_key) < 1e-9]
            return mean(o.cost_pct(amount) for o in tied)
        by200_cost = expected_cost(lambda o: o.total_pct_200, 500)
        byfee_cost = expected_cost(lambda o: o.fee_pct(200), 200)
        cash = cheapest(offers, 200, CASH)
        rows.append({
            "regret500_rank200": by200_cost - best500.cost_pct(500),
            "regret_feeonly": byfee_cost - cheapest(offers, 200).cost_pct(200),
            "cash_premium": (cash.cost_pct(200) - cheapest(offers, 200).cost_pct(200)
                             if cash else None),
            "avg200": mean(o.cost_pct(200) for o in offers),
            "cheap200": cheapest(offers, 200).cost_pct(200),
            "cheap400": cheapest(offers, 400).cost_pct(400),
            "cheap500": best500.cost_pct(500),
            "cheap600": cheapest(offers, 600).cost_pct(600),
            "cheap1000": cheapest(offers, 1000).cost_pct(1000),
        })
    def agg(key):
        vals = [r[key] for r in rows if r[key] is not None]
        return round(mean(vals), 3)
    return {
        "corridor_quarters": len(rows),
        "regret500_rank200_pp": agg("regret500_rank200"),
        "share_regret500_above_0p3pp": round(
            mean(r["regret500_rank200"] > 0.3 for r in rows), 3),
        "fee_only_regret_pp": agg("regret_feeonly"),
        "cash_premium_pp": agg("cash_premium"),
        "mean_average_pct_200": agg("avg200"),
        "mean_cheapest_pct": {str(a): agg(f"cheap{a}")
                              for a in (200, 400, 500, 600, 1000)},
    }


def split_gain(groups):
    out = {}
    for amount in (500, 1000, 1500):
        gains = [split_send_gain(offers, amount)
                 for (period, _), offers in groups.items()
                 if period >= "2023_1Q" and offers[0].is_arab_corridor
                 and len(offers) >= 3]
        out[str(amount)] = {"corridor_quarters": len(gains),
                            "mean_gain_pp": round(mean(gains), 4),
                            "max_gain_pp": round(max(gains), 4)}
    return out


def backtest(groups, periods):
    pidx = {p: i for i, p in enumerate(periods)}
    by_corr = defaultdict(dict)
    for (period, corridor), offers in groups.items():
        if offers[0].is_arab_corridor:
            by_corr[corridor][pidx[period]] = offers
    strategies = defaultdict(list)
    batch_sizes = []
    needs = [200.0] * 12
    for corridor, quarters in by_corr.items():
        for start in range(pidx.get("2019_1Q", 0), len(periods) - 3):
            if any(len(quarters.get(start + q, [])) < 3 for q in range(4)):
                continue
            offers_by_month = {m: quarters[start + m // 3] for m in range(12)}
            total_need = sum(needs)
            monthly, _ = monthly_baseline(needs, offers_by_month)
            strategies["monthly_cheapest"].append(100 * monthly / total_need)
            def fee_expected(offers):
                best_fee = min(o.fee_pct(200) for o in offers)
                tied = [o for o in offers if abs(o.fee_pct(200) - best_fee) < 1e-9]
                return mean(o.cost(200) for o in tied)
            fee_total = sum(fee_expected(offers_by_month[m]) for m in range(12))
            strategies["monthly_fee_only"].append(100 * fee_total / total_need)
            avg_total = sum(mean(o.cost(200) for o in offers_by_month[m])
                            for m in range(12))
            strategies["monthly_corridor_average"].append(100 * avg_total / total_need)
            try:
                cash_total, _ = monthly_baseline(needs, offers_by_month, CASH)
                strategies["monthly_cash_cheapest"].append(100 * cash_total / total_need)
            except ValueError:
                pass
            for lam in (0.0, 0.002, 0.005, 0.01):
                total, sends = plan_schedule(needs, offers_by_month, lam=lam)
                strategies[f"sarfwazn_lam{lam}"].append(100 * total / total_need)
                if lam == 0.005:
                    batch_sizes += [len(s.covers_months) for s in sends]
            try:
                total, _ = plan_schedule(needs, offers_by_month, lam=0.005,
                                         constraints=CASH)
                strategies["sarfwazn_cash_lam0.005"].append(100 * total / total_need)
            except ValueError:
                pass
            for batch in (2, 3):
                total, _ = fixed_batch_baseline(needs, offers_by_month,
                                                batch=batch, lam=0.005)
                strategies[f"fixed_batch{batch}"].append(100 * total / total_need)
    out = {name: {"windows": len(vals), "mean_pct": round(mean(vals), 3),
                  "median_pct": round(median(vals), 3)}
           for name, vals in strategies.items()}
    out["batch_size_shares_lam0.005"] = {
        str(k): round(mean(b == k for b in batch_sizes), 3) for k in (1, 2, 3)}
    return out


def persistence(groups, periods):
    pidx = {p: i for i, p in enumerate(periods)}
    history = defaultdict(dict)  # (corridor,key) -> period_idx -> offer
    corridors = defaultdict(set)
    for (period, corridor), offers in groups.items():
        if not offers[0].is_arab_corridor:
            continue
        for o in offers:
            history[(corridor, o.key)][pidx[period]] = o
            corridors[corridor].add(o.key)
    results = defaultdict(list)
    for corridor, keys in corridors.items():
        for t in range(pidx.get("2019_1Q", 0), len(periods) - 1):
            cand = []
            for key in keys:
                hist = history[(corridor, key)]
                if t in hist and t + 1 in hist:
                    past = [hist[i].total_pct_200
                            for i in range(max(0, t - 7), t + 1) if i in hist]
                    cand.append((key, past, hist[t + 1].total_pct_200))
            if len(cand) < 3:
                continue
            realized = {k: r for k, _, r in cand}
            results["oracle"].append(min(realized.values()))
            results["corridor_average"].append(mean(realized.values()))
            def expected(key):
                best_key = min(key(c) for c in cand)
                tied = [c for c in cand if abs(key(c) - best_key) < 1e-9]
                return mean(realized[c[0]] for c in tied)
            results["cheapest_last"].append(expected(lambda c: c[1][-1]))
            results["ewma_forecast"].append(expected(lambda c: ewma(c[1])))
    return {"corridor_quarters": len(results["oracle"]),
            **{k: round(mean(v), 3) for k, v in results.items()}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offers", required=True, help="full RPW panel CSV")
    ap.add_argument("--out", default="docs/evaluation.json")
    args = ap.parse_args()
    offers = dedupe(load_csv(args.offers))
    periods = sorted({o.period for o in offers})
    groups = group(offers)
    latest = [o for o in offers if o.period == periods[-1]]
    result = {
        "data": {"offers": len(offers), "periods": [periods[0], periods[-1]],
                 "corridors": len({o.corridor for o in offers}),
                 "source": "The World Bank, Remittance Prices Worldwide "
                           "(CC BY 4.0), http://remittanceprices.worldbank.org"},
        "regret_and_amount_curve_arab_2023plus": regret_and_curve(groups),
        "split_send_gain_arab_2023plus": split_gain(groups),
        "schedule_backtest_arab_2019plus": backtest(groups, periods),
        "persistence_forecast_arab_2019plus": persistence(groups, periods),
        "sdg_latest_quarter": sdg_summary(latest),
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
