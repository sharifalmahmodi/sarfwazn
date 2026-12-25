"""Adapted ready algorithms: SmaRT-style ranking, made amount-aware.

The World Bank's SmaRT corridor average is the mean total cost of the
three cheapest services for sending USD 200. It is a good *monitoring*
statistic and a bad *decision* rule for anyone sending a different
amount, needing cash pickup, or comparing on the advertised fee alone.
This module adapts it in three measured ways (docs/benchmarks.md):

1. Amount interpolation -- rank by modelled total cost at the amount
   actually sent, using each offer's fee curve, not by the USD 200
   league table. Ranking a USD 500 send by the USD 200 table costs a
   mean 0.103pp of regret on Arab corridors (2023+, 787 corridor-
   quarters); 10.3% of corridor-quarters lose more than 0.3pp.
2. Total cost, never fee-only -- ranking by the explicit fee while
   ignoring the FX margin costs a mean 0.914pp of regret; the margin
   is where the money hides.
3. Constraint filtering before ranking -- the cheapest offer overall
   is not cash-pickup in 34% of Arab corridor-quarters; the cash
   premium over the unconstrained cheapest averages 0.450pp. A ranking
   that ignores the recipient's payout reality recommends a product
   the family cannot use.
"""
from __future__ import annotations

from .domain import Constraints, Offer
from .request import finite_number, whole_number


def filter_offers(offers, constraints: Constraints | None = None):
    if constraints is None:
        return list(offers)
    return [o for o in offers if constraints.allows(o)]


def rank(offers, amount: float, constraints: Constraints | None = None):
    """Offers sorted by modelled total cost at `amount`, cheapest first."""
    amount = finite_number("amount", amount, minimum=0.0,
                           exclusive_minimum=True)
    return sorted(filter_offers(offers, constraints), key=lambda o: o.cost(amount))


def cheapest(offers, amount: float, constraints: Constraints | None = None):
    ranked = rank(offers, amount, constraints)
    return ranked[0] if ranked else None


def smart_average(offers, amount: float = 200.0, k: int = 3,
                  constraints: Constraints | None = None) -> float:
    """SmaRT-style mean of the k cheapest total-cost percentages.

    With amount=200 and no constraints this reproduces the World Bank
    definition; other amounts/constraints are the SarfWazn adaptation.
    """
    k = whole_number("k", k, minimum=1)
    ranked = rank(offers, amount, constraints)[:k]
    if not ranked:
        raise ValueError("no offers satisfy the constraints")
    return sum(o.cost_pct(amount) for o in ranked) / len(ranked)


def corridor_average(offers, amount: float = 200.0) -> float:
    amount = finite_number("amount", amount, minimum=0.0,
                           exclusive_minimum=True)
    if not offers:
        raise ValueError("no offers")
    return sum(o.cost_pct(amount) for o in offers) / len(offers)


def fee_only_choice(offers, amount: float = 200.0):
    """The advertised-fee trap, kept as a measured baseline."""
    amount = finite_number("amount", amount, minimum=0.0,
                           exclusive_minimum=True)
    return min(offers, key=lambda o: o.fee_pct(amount)) if offers else None


def regret_report(offers, amount: float = 500.0) -> dict:
    """How much each naive ranking loses against the amount-aware best."""
    amount = finite_number("amount", amount, minimum=0.0,
                           exclusive_minimum=True)
    best = cheapest(offers, amount)
    if best is None:
        raise ValueError("no offers")
    by_200 = min(offers, key=lambda o: o.total_pct_200)
    by_fee = fee_only_choice(offers, 200.0)
    cash = cheapest(offers, amount, Constraints(pickup_methods=("Cash",)))
    return {
        "amount": amount,
        "best_firm": best.firm,
        "best_cost_pct": round(best.cost_pct(amount), 3),
        "rank_by_200_regret_pp": round(by_200.cost_pct(amount) - best.cost_pct(amount), 3),
        "fee_only_regret_pp": round(by_fee.cost_pct(amount) - best.cost_pct(amount), 3),
        "cash_premium_pp": (round(cash.cost_pct(amount) - best.cost_pct(amount), 3)
                            if cash else None),
        "corridor_average_pct": round(corridor_average(offers, amount), 3),
        "smart_pct": round(smart_average(offers, amount), 3),
    }
