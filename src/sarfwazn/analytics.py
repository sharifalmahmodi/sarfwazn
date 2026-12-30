"""SDG 10.c corridor analytics for regulators, NGOs and payroll buyers.

SDG target 10.c: reduce remittance transaction costs to less than 3%
and eliminate corridors costing more than 5% by 2030. These functions
turn a price snapshot into that policy view, per corridor and in
aggregate, always on total cost (fee + FX margin), never fee-only.
"""
from __future__ import annotations

from statistics import mean, median

from .curve import corridor_average, smart_average
from .domain import Constraints
from .request import MAX_HORIZON_MONTHS, finite_number, whole_number
from .ingest import group_by_corridor, require_single_period, validate_offer

SDG_TARGET_PCT = 3.0
SDG_ELIMINATE_PCT = 5.0


def corridor_report(offers, amount: float = 200.0) -> list:
    amount = finite_number("amount", amount, minimum=0.0,
                           exclusive_minimum=True)
    # 0.7.0 snapshot integrity: one period only (a merged panel hid a
    # +3pp regression from the gate), and every offer re-validated so
    # SDK-constructed NaN/corrupt rows cannot pass silently either.
    require_single_period(offers)
    for o in offers:
        validate_offer(o, f"offer {o.firm!r} {o.corridor}")
    rows = []
    for corridor, group in sorted(group_by_corridor(offers).items()):
        first = group[0]
        smart = smart_average(group, amount)
        cash = [o for o in group if o.pickup_method == "Cash"]
        rows.append({
            "corridor": corridor,
            "source": first.source_name, "dest": first.dest_name,
            "period": first.period, "n_offers": len(group),
            "average_pct": round(corridor_average(group, amount), 3),
            "smart_pct": round(smart, 3),
            "cheapest_pct": round(min(o.cost_pct(amount) for o in group), 3),
            "cheapest_cash_pct": (round(min(o.cost_pct(amount) for o in cash), 3)
                                  if cash else None),
            "sdg_gap_pp": round(max(0.0, smart - SDG_TARGET_PCT), 3),
            "above_5pct": smart > SDG_ELIMINATE_PCT,
            "arab_corridor": first.is_arab_corridor,
        })
    return rows


def sdg_summary(offers, amount: float = 200.0) -> dict:
    rows = corridor_report(offers, amount)
    if not rows:
        raise ValueError("no offers")
    arab = [r for r in rows if r["arab_corridor"]]
    def block(rs):
        return {
            "corridors": len(rs),
            "mean_average_pct": round(mean(r["average_pct"] for r in rs), 3),
            "mean_smart_pct": round(mean(r["smart_pct"] for r in rs), 3),
            "median_smart_pct": round(median(r["smart_pct"] for r in rs), 3),
            "share_smart_below_3pct": round(
                sum(r["smart_pct"] < SDG_TARGET_PCT for r in rs) / len(rs), 3),
            "share_smart_above_5pct": round(
                sum(r["above_5pct"] for r in rs) / len(rs), 3),
        }
    return {"amount": amount, "all": block(rows),
            "arab": block(arab) if arab else None,
            "worst_corridors": sorted(rows, key=lambda r: -r["smart_pct"])[:10]}


def savings_vs_average(offers, monthly_need: float = 200.0, months: int = 12,
                       constraints: Constraints | None = None) -> dict:
    """What SARFWAZN scheduling saves a household vs paying the
    corridor-average provider monthly, on one corridor snapshot."""
    from .sarfwazn import monthly_baseline, plan_schedule
    monthly_need = finite_number("monthly_need", monthly_need, minimum=0.0,
                                 exclusive_minimum=True)
    # 0.9.0: cap before [monthly_need] * months allocates.
    months = whole_number("months", months, minimum=1,
                          maximum=MAX_HORIZON_MONTHS)
    needs = [monthly_need] * months
    total_need = sum(needs)
    avg_cost = corridor_average(offers, monthly_need) / 100 * total_need
    monthly_total, _ = monthly_baseline(needs, offers, constraints)
    plan_total, sends = plan_schedule(needs, offers, constraints=constraints)
    return {
        "total_need": total_need,
        "corridor_average_cost": round(avg_cost, 2),
        "monthly_cheapest_cost": round(monthly_total, 2),
        "sarfwazn_cost_incl_liquidity": round(plan_total, 2),
        "saving_vs_average": round(avg_cost - plan_total, 2),
        "saving_vs_monthly": round(monthly_total - plan_total, 2),
        "n_sends": len(sends),
    }
