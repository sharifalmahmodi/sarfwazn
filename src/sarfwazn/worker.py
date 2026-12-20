"""Background worker: executes queued plan/analytics jobs."""
from __future__ import annotations

import json

from .analytics import corridor_report, savings_vs_average, sdg_summary
from .curve import regret_report
from .domain import Constraints
from .sarfwazn import monthly_baseline, plan_schedule


def _constraints(payload) -> Constraints:
    c = payload.get("constraints") or {}
    return Constraints(
        pickup_methods=tuple(c.get("pickup_methods") or ()),
        max_speed_days=c.get("max_speed_days") or float("inf"),
        firm_types=tuple(c.get("firm_types") or ()),
        exclude_firms=tuple(c.get("exclude_firms") or ()),
        min_coverage=c.get("min_coverage") or "",
    )


def run_job(store, kind, payload) -> dict:
    offers = store.offers(payload.get("snapshot_id"), payload.get("corridor"))
    if not offers:
        raise ValueError("no offers in snapshot/corridor")
    constraints = _constraints(payload)
    if kind == "plan":
        needs = payload.get("needs") or [200.0] * 12
        total, sends = plan_schedule(
            needs, offers, lam=payload.get("lam", 0.005),
            max_batch=payload.get("max_batch", 3),
            constraints=constraints, cap=payload.get("cap"))
        monthly, _ = monthly_baseline(needs, offers, constraints)
        return {
            "corridor": offers[0].corridor, "period": offers[0].period,
            "total_need": sum(needs),
            "sarfwazn_total": round(total, 2),
            "sarfwazn_pct": round(100 * total / sum(needs), 3),
            "monthly_cheapest_total": round(monthly, 2),
            "saving_vs_monthly": round(monthly - total, 2),
            "constraints": constraints.describe(),
            "sends": [s.to_dict() for s in sends],
            "note": "Planning estimate from published snapshot prices; "
                    "not a live quote. SarfWazn never holds or transmits money.",
        }
    if kind == "corridors":
        return {"corridors": corridor_report(offers, payload.get("amount", 200.0))}
    if kind == "sdg":
        return sdg_summary(offers, payload.get("amount", 200.0))
    if kind == "regret":
        return regret_report(offers, payload.get("amount", 500.0))
    if kind == "savings":
        return savings_vs_average(
            offers, payload.get("monthly_need", 200.0),
            payload.get("months", 12), constraints)
    raise ValueError(f"unknown job kind {kind!r}")


def process_one(store) -> bool:
    job = store.next_job()
    if job is None:
        return False
    try:
        result = run_job(store, job["kind"], json.loads(job["payload"]))
        store.finish_job(job["id"], result, "done")
    except Exception as exc:  # surfaced in job result, never swallowed
        store.finish_job(job["id"], {"error": str(exc)}, "error")
    return True


def process_all(store) -> int:
    count = 0
    while process_one(store):
        count += 1
    return count
