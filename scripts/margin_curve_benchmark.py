#!/usr/bin/env python3
"""Measure the pre-0.3.0 single-margin error at USD 500 (0.3.0).

RPW measures the FX margin at both USD 200 (cc1) and USD 500 (cc2).
Pre-0.3.0 SarfWazn stored only the cc1 margin, so modelled
cost_pct(500) generally missed the published total_pct_500 -- at a
*measured* point, not an extrapolation -- and amount-aware ranking /
scheduling at amounts != 200 inherited the error. This benchmark
replays that LEGACY behaviour (labelled legacy_* everywhere; it is a
reproduction of 0.2.0, not current behaviour) against the shipped
real snapshot examples/offers_2025q3.csv, then measures the 0.3.0
fix: margin500 recovered as total_pct_500/100 - fee500/500
(algebraically the cc2 margin, up to CSV rounding), interpolated
between 200 and 500, endpoint-clamped outside.

Pre-registered bars (2026-12-25, before measurement; see
preregistration in the work notes): materiality if >=5% of offers
have |legacy error at 500| > 0.1pp, or >=1% > 0.5pp, or
cheapest-at-500 flips in >=2% of corridors with mean regret
>=0.01pp; fix correctness if after-fix max |error at 500| < 0.001pp
and cost at 200 is unchanged offer-by-offer. Bars that do not trip
are printed, not hidden.

Scope: shipped 2025Q3 snapshot only. The full-panel headline
evaluation is NOT re-run here.

Usage: python3 scripts/margin_curve_benchmark.py \
           [--offers examples/offers_2025q3.csv] \
           [--out docs/margin-curve.json]
"""
import argparse
import dataclasses
import json
import statistics
import sys
from collections import defaultdict

sys.path.insert(0, "src")
from sarfwazn.ingest import load_csv


def legacy_cost_pct(offer, amount):
    """LEGACY (0.2.0) reproduction: single cc1 margin at all amounts."""
    return 100.0 * (offer.fee(amount) + offer.margin * amount) / amount


def error_stats(errors):
    abs_e = sorted(abs(e) for e in errors)
    n = len(errors)
    return {
        "n": n,
        "mean_signed_pp": round(statistics.mean(errors), 4),
        "mean_abs_pp": round(statistics.mean(abs_e), 4),
        "median_abs_pp": round(statistics.median(abs_e), 4),
        "p90_abs_pp": round(abs_e[min(n - 1, int(0.9 * n))], 4),
        "max_abs_pp": round(abs_e[-1], 6),
        "share_abs_gt_0_1pp": round(sum(a > 0.1 for a in abs_e) / n, 4),
        "share_abs_gt_0_5pp": round(sum(a > 0.5 for a in abs_e) / n, 4),
    }


def corridor_choice(offers):
    """Cheapest-at-500: legacy modelled pick vs published-total pick."""
    by_corridor = defaultdict(list)
    for o in offers:
        by_corridor[o.corridor].append(o)
    flips = regrets = 0
    regret_list = []
    corridors = 0
    for rows in by_corridor.values():
        if len(rows) < 2:
            continue
        corridors += 1
        legacy_pick = min(rows, key=lambda o: legacy_cost_pct(o, 500))
        true_best = min(rows, key=lambda o: o.total_pct_500)
        regret = legacy_pick.total_pct_500 - true_best.total_pct_500
        regret_list.append(regret)
        if regret > 1e-9:  # exact ties are not flips
            flips += 1
    return {
        "corridors_ge2_offers": corridors,
        "cheapest_at_500_flip_share": round(flips / corridors, 4),
        "mean_regret_pp": round(statistics.mean(regret_list), 4),
        "max_regret_pp": round(max(regret_list), 4),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offers", default="examples/offers_2025q3.csv")
    ap.add_argument("--out", default="docs/margin-curve.json")
    args = ap.parse_args()

    offers = load_csv(args.offers)
    arab = [o for o in offers if o.is_arab_corridor]
    # 0.3.0 fix applied to the shipped snapshot: recover cc2 margin.
    fixed = [dataclasses.replace(
        o, margin500=o.total_pct_500 / 100.0 - o.fee500 / 500.0)
        for o in offers]
    fixed_arab = [o for o in fixed if o.is_arab_corridor]

    legacy_err_500 = [legacy_cost_pct(o, 500) - o.total_pct_500
                      for o in offers]
    legacy_err_200 = [legacy_cost_pct(o, 200) - o.total_pct_200
                      for o in offers]  # control
    after_err_500 = [o.cost_pct(500) - o.total_pct_500 for o in fixed]
    after_err_200 = [o.cost_pct(200) - o.total_pct_200 for o in fixed]
    margin_gap_pp = [100.0 * (o.margin500 - o.margin) for o in fixed]

    choice = corridor_choice(offers)
    choice_arab = corridor_choice(arab)
    s500 = error_stats(legacy_err_500)

    result = {
        "benchmark": "margin-curve (0.3.0)",
        "data": ("examples/offers_2025q3.csv -- shipped real RPW "
                 "2025Q3 snapshot subset; full-panel headline "
                 "evaluation NOT re-run in this round"),
        "legacy_definition": ("LEGACY = pre-0.3.0 reproduction: "
                              "cost(amount) = fee(amount) + "
                              "cc1_margin * amount at all amounts"),
        "fix_definition": ("margin500 = total_pct_500/100 - "
                           "fee500/500 (recovered cc2 margin); "
                           "margin_at interpolates linearly between "
                           "(200, margin) and (500, margin500), "
                           "endpoint-clamped outside [200, 500]"),
        "n_offers": len(offers),
        "n_arab_corridor_offers": len(arab),
        "margin500_minus_margin_pp": {
            "mean_signed": round(statistics.mean(margin_gap_pp), 4),
            "mean_abs": round(statistics.mean(
                abs(g) for g in margin_gap_pp), 4),
            "share_abs_gt_0_1pp": round(
                sum(abs(g) > 0.1 for g in margin_gap_pp)
                / len(margin_gap_pp), 4),
            "share_abs_gt_0_001pp": round(
                sum(abs(g) > 0.001 for g in margin_gap_pp)
                / len(margin_gap_pp), 4),
        },
        "legacy_error_at_500_pp": s500,
        "legacy_error_at_500_arab_pp": error_stats(
            [legacy_cost_pct(o, 500) - o.total_pct_500 for o in arab]),
        "legacy_error_at_200_control_pp": error_stats(legacy_err_200),
        "corridor_cheapest_at_500_legacy_vs_published": choice,
        "corridor_cheapest_at_500_arab": choice_arab,
        "after_fix_error_at_500_pp": error_stats(after_err_500),
        "after_fix_error_at_500_arab_pp": error_stats(
            [o.cost_pct(500) - o.total_pct_500 for o in fixed_arab]),
        "after_fix_error_at_200_pp": error_stats(after_err_200),
        "cost_at_200_unchanged_max_abs_diff_pp": max(
            abs(a - b) for a, b in zip(after_err_200, legacy_err_200)),
        "preregistered_bars": {
            "B1_share_abs_err500_gt_0_1pp_ge_5pct":
                s500["share_abs_gt_0_1pp"] >= 0.05,
            "B2_share_abs_err500_gt_0_5pp_ge_1pct":
                s500["share_abs_gt_0_5pp"] >= 0.01,
            "B3_flip_share_ge_2pct_and_mean_regret_ge_0_01pp":
                (choice["cheapest_at_500_flip_share"] >= 0.02
                 and choice["mean_regret_pp"] >= 0.01),
            "B4_after_fix_max_abs_err500_lt_0_001pp":
                max(abs(e) for e in after_err_500) < 0.001,
            "B5_cost_at_200_unchanged": max(
                abs(a - b)
                for a, b in zip(after_err_200, legacy_err_200)) == 0.0,
        },
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
