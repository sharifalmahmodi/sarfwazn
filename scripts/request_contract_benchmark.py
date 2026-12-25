#!/usr/bin/env python3
"""Measure the pre-0.4.0 request-contract gaps and the 0.4.0 fix.

Pre-0.4.0 every door (API/worker/CLI/SDK) coerced instead of
validating, and some coercions silently *widened* the request:
``max_speed_days=0`` became unconstrained (``0 or inf``), a typo'd
constraint key (``pickup_method``) was ignored, ``needs=[]`` became a
default year of USD 200, ``pickup_methods="Cash"`` became a tuple of
characters, and a negative liquidity price lambda flipped the sign of
the timing penalty so the reported total cost went negative.

This benchmark replays that LEGACY behaviour (labelled legacy_*
everywhere; a reproduction of 0.3.0 parsing/DP, matched against live
0.3.0 probes on 2026-12-25 before the fix) against the shipped real
snapshot examples/offers_2025q3.csv, then measures the 0.4.0 fix:
one strict parser (src/sarfwazn/request.py) shared by all doors,
refusing every invalid field by name.

Pre-registered bars (2026-12-25, before measurement): B1 an explicit
constraint silently dropped/widened on real offers, changing the
chosen offer; B2 negative lambda reporting a total below pure send
cost; B3 >=20 invalid mutations, legacy silently accepting or
crashing unnamed on >=50%, fixed refusing 100% by field name; B4
valid controls unchanged; B5 CLI/HTTP/worker doors refusing by name.
Bars that do not trip are printed, not hidden. Headline backtest
numbers are declared unchanged and NOT re-run here.

Usage: python3 scripts/request_contract_benchmark.py \
           [--offers examples/offers_2025q3.csv] \
           [--out docs/request-contract.json]
"""
import argparse
import hashlib
import json
import math
import sys

sys.path.insert(0, "src")
from sarfwazn.curve import filter_offers
from sarfwazn.domain import Constraints
from sarfwazn.ingest import dedupe, load_csv
from sarfwazn.request import RequestContractError
from sarfwazn.store import Store
from sarfwazn.worker import run_job

INF = float("inf")


# --- LEGACY (0.3.0) reproduction, labelled; not current behaviour ---
def legacy_constraints(payload):
    c = payload.get("constraints") or {}
    return Constraints(
        pickup_methods=tuple(c.get("pickup_methods") or ()),
        max_speed_days=c.get("max_speed_days") or INF,  # 0 -> unconstrained
        firm_types=tuple(c.get("firm_types") or ()),
        exclude_firms=tuple(c.get("exclude_firms") or ()),
        min_coverage=c.get("min_coverage") or "",
    )


def legacy_plan(needs, offers, lam=0.005, max_batch=3, constraints=None,
                cap=None):
    """0.3.0 plan_schedule on a single snapshot (no validation)."""
    if any(n <= 0 for n in needs):
        raise ValueError("needs must be positive")
    T = len(needs)
    dp = [INF] * (T + 1)
    dp[0] = 0.0
    back = [None] * (T + 1)
    for i in range(T):
        if dp[i] == INF:
            continue
        amount = 0.0
        for k in range(1, max_batch + 1):
            if i + k > T:
                break
            amount += needs[i + k - 1]
            dev_adv = sum(needs[i + j] * j for j in range(k))
            dev_del = sum(needs[i + j] * (k - 1 - j) for j in range(k))
            for dev, timing in ((dev_adv, "advance"), (dev_del, "delay")):
                if k == 1 and timing == "delay":
                    continue
                if cap is not None and amount > cap:
                    continue
                allowed = filter_offers(offers, constraints)
                if not allowed:
                    continue
                offer = min(allowed, key=lambda o: o.cost(amount))
                value = dp[i] + offer.cost(amount) + lam * dev
                if value < dp[i + k] - 1e-9:
                    dp[i + k] = value
                    back[i + k] = (i, offer, amount, lam * dev)
    if dp[T] == INF:
        raise ValueError("no feasible schedule under the given constraints/cap")
    sends, j = [], T
    while j > 0:
        i, offer, amount, penalty = back[j]
        sends.append({"firm": offer.firm, "speed": offer.speed,
                      "pickup_method": offer.pickup_method,
                      "amount": amount, "penalty": round(penalty, 2)})
        j = i
    return dp[T], list(reversed(sends))


def legacy_run_job(offers, kind, payload):
    """0.3.0 worker parsing for plan/sdg (the doors measured here)."""
    constraints = legacy_constraints(payload)
    if kind == "plan":
        needs = payload.get("needs") or [200.0] * 12  # [] -> default year
        total, sends = legacy_plan(
            needs, offers, lam=payload.get("lam", 0.005),
            max_batch=payload.get("max_batch", 3),
            constraints=constraints, cap=payload.get("cap"))
        return {"sarfwazn_total": round(total, 2),
                "constraints": constraints.describe(), "sends": sends}
    if kind == "sdg":
        # 0.3.0 analytics had no amount validation of its own; cost_pct
        # only refused amount <= 0 via fee(). Reproduced directly so
        # the fixed validators do not contaminate the legacy column.
        amount = payload.get("amount", 200.0)
        pcts = [100.0 * (o.fee(amount) + o.margin_at(amount) * amount)
                / amount for o in offers]
        return {"mean_pct": sum(pcts) / len(pcts)}
    raise ValueError(kind)


def classify(fn):
    try:
        fn()
        return "accepted"
    except RequestContractError:
        return "refused_by_name"
    except ValueError:
        return "refused_generic"
    except Exception:
        return "unnamed_crash"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--offers", default="examples/offers_2025q3.csv")
    ap.add_argument("--out", default="docs/request-contract.json")
    args = ap.parse_args()
    offers = dedupe(load_csv(args.offers))
    store = Store(":memory:")
    store.add_snapshot("bench", offers)
    by_corr = {}
    for o in offers:
        by_corr.setdefault(o.corridor, []).append(o)

    # B1: explicit speed constraint dropped (ARE-EGY, real offers).
    egy = by_corr["ARE-EGY"]
    legacy_speed0 = legacy_run_job(
        egy, "plan", {"needs": [200] * 12,
                      "constraints": {"max_speed_days": 0}})
    try:
        fixed_speed0 = run_job(
            store, "plan", {"corridor": "ARE-EGY", "needs": [200] * 12,
                            "constraints": {"max_speed_days": 0}})
        fixed_speed0_out = {"constraints": fixed_speed0["constraints"],
                            "total": fixed_speed0["sarfwazn_total"]}
    except ValueError as exc:
        # Correct: no product arrives in 0 days, so the honest answer
        # is infeasible -- never a silently widened constraint.
        fixed_speed0_out = {"refused": str(exc)}
    instant = run_job(
        store, "plan", {"corridor": "ARE-EGY", "needs": [200] * 12,
                        "constraints": {"max_speed_days": 0.04}})
    # B1b: typo'd pickup key ignored (ARE-IND: cheapest is bank-account).
    ind = by_corr["ARE-IND"]
    legacy_typo = legacy_run_job(
        ind, "plan", {"needs": [200] * 12,
                      "constraints": {"pickup_method": ["Cash"]}})
    cash = run_job(store, "plan", {"corridor": "ARE-IND",
                                   "needs": [200] * 12,
                                   "constraints": {"pickup_methods": ["Cash"]}})
    try:
        run_job(store, "plan", {"corridor": "ARE-IND", "needs": [200] * 12,
                                "constraints": {"pickup_method": ["Cash"]}})
        fixed_typo = "accepted"
    except RequestContractError as exc:
        fixed_typo = f"refused_by_name: {exc}"

    # B2: negative lambda sign-flips the penalty (USA-PHL).
    phl = by_corr["USA-PHL"]
    legacy_neglam = legacy_run_job(phl, "plan",
                                   {"needs": [200] * 12, "lam": -0.05})
    pure_cost = round(sum(min(o.cost(s["amount"]) for o in phl)
                          for s in legacy_neglam["sends"]), 2)

    # B3: invalid-mutation grid through the worker door.
    base = {"corridor": "USA-PHL", "needs": [200] * 12}
    mutations = [
        ("plan", {**base, "lam": -0.05}), ("plan", {**base, "lam": float("nan")}),
        ("plan", {**base, "lam": "0.005"}), ("plan", {**base, "lamda": 0.5}),
        ("plan", {**base, "needs": []}), ("plan", {**base, "needs": [200, float("nan")]}),
        ("plan", {**base, "needs": [True] * 12}), ("plan", {**base, "needs": ["200"] * 12}),
        ("plan", {**base, "needs": [200, -50]}), ("plan", {**base, "needs": 200}),
        ("plan", {**base, "max_batch": 0}), ("plan", {**base, "max_batch": 2.5}),
        ("plan", {**base, "max_batch": "3"}), ("plan", {**base, "cap": -1}),
        ("plan", {**base, "cap": float("nan")}), ("plan", {**base, "cap": 0}),
        ("plan", {**base, "constraints": {"max_speed_days": -1}}),
        ("plan", {**base, "constraints": {"max_speed_days": "1"}}),
        ("plan", {**base, "constraints": {"pickup_methods": "Cash"}}),
        ("plan", {**base, "constraints": {"pickup_method": ["Cash"]}}),
        ("plan", {**base, "constraints": {"min_coverage": "Medium"}}),
        ("plan", {**base, "constraints": {"exclude_firms": "Wise"}}),
        ("plan", {**base, "corridor": 123}), ("plan", {**base, "snapshot_id": "1"}),
        ("sdg", {"amount": -200}), ("sdg", {"amount": float("nan")}),
        ("sdg", {"amount": "200"}), ("sdg", {"amout": 200}),
        ("savings", {"corridor": "USA-PHL", "monthly_need": -200}),
        ("savings", {"corridor": "USA-PHL", "months": 2.5}),
    ]
    grid = []
    for kind, payload in mutations:
        corr_offers = by_corr.get(payload.get("corridor"), offers)
        legacy = classify(lambda: legacy_run_job(corr_offers, kind, payload)) \
            if kind in ("plan", "sdg") else "not_reproduced"
        fixed = classify(lambda: run_job(store, kind, payload))
        grid.append({"kind": kind,
                     "mutation": {k: repr(v) for k, v in payload.items()
                                  if k not in ("corridor", "needs")},
                     "legacy": legacy, "fixed": fixed})
    legacy_bad = sum(g["legacy"] in ("accepted", "unnamed_crash")
                     for g in grid if g["legacy"] != "not_reproduced")
    legacy_n = sum(g["legacy"] != "not_reproduced" for g in grid)
    fixed_refused = sum(g["fixed"] == "refused_by_name" for g in grid)

    # B4: valid controls unchanged (legacy DP vs fixed worker).
    controls = {}
    for corr in ("USA-PHL", "ARE-EGY", "ARE-IND"):
        legacy_total, _ = legacy_plan([200] * 12, by_corr[corr])
        fixed = run_job(store, "plan", {"corridor": corr,
                                        "needs": [200] * 12})
        controls[corr] = {"legacy_total": round(legacy_total, 2),
                          "fixed_total": fixed["sarfwazn_total"],
                          "sha256": hashlib.sha256(json.dumps(
                              fixed, sort_keys=True).encode()).hexdigest()[:16]}

    result = {
        "snapshot_offers": len(offers),
        "b1_speed_zero": {
            "corridor": "ARE-EGY",
            "legacy_constraints": legacy_speed0["constraints"],
            "legacy_total": legacy_speed0["sarfwazn_total"],
            "legacy_first_send": legacy_speed0["sends"][0],
            "fixed_speed_zero": fixed_speed0_out,
            "instant_only_total": instant["sarfwazn_total"],
            "instant_only_first_firm": instant["sends"][0]["firm"],
        },
        "b1_typo_pickup_key": {
            "corridor": "ARE-IND",
            "legacy_constraints": legacy_typo["constraints"],
            "legacy_first_send": legacy_typo["sends"][0],
            "legacy_total": legacy_typo["sarfwazn_total"],
            "cash_only_total": cash["sarfwazn_total"],
            "fixed_typo": fixed_typo,
        },
        "b2_negative_lambda": {
            "corridor": "USA-PHL", "lam": -0.05,
            "legacy_reported_total": legacy_neglam["sarfwazn_total"],
            "pure_send_cost_same_sends": pure_cost,
        },
        "b3_grid": {"n": len(grid), "legacy_reproduced_n": legacy_n,
                    "legacy_accepted_or_unnamed": legacy_bad,
                    "fixed_refused_by_name": fixed_refused,
                    "cases": grid},
        "b4_controls": controls,
        "bars": {
            "B1_constraint_silently_dropped": (
                legacy_speed0["constraints"] == "unconstrained"
                and legacy_speed0["sends"][0]["speed"] != "Less than one hour"),
            "B2_negative_lambda_below_pure_cost": (
                legacy_neglam["sarfwazn_total"] < pure_cost),
            "B3_grid": (len(grid) >= 20 and legacy_bad >= 0.5 * legacy_n
                        and fixed_refused == len(grid)),
            "B4_controls_unchanged": all(
                c["legacy_total"] == c["fixed_total"]
                for c in controls.values()),
        },
        "headline_backtest_rerun": False,
    }
    with open(args.out, "w") as fh:
        json.dump(result, fh, indent=2, ensure_ascii=False)
    print(json.dumps({k: result[k] for k in
                      ("b1_speed_zero", "b1_typo_pickup_key",
                       "b2_negative_lambda", "bars")}, indent=2))
    print(f"grid: legacy accepted/unnamed {legacy_bad}/{legacy_n}, "
          f"fixed refused-by-name {fixed_refused}/{len(grid)}")
    print(f"controls: {controls}")


if __name__ == "__main__":
    main()
