"""Background worker: executes queued plan/analytics jobs."""
from __future__ import annotations

import json

from .analytics import corridor_report, savings_vs_average, sdg_summary
from .curve import regret_report
from .request import (MAX_BATCH_MONTHS, MAX_HORIZON_MONTHS,
                      RequestContractError, check_payload_keys,
                      finite_number, parse_common, parse_constraints,
                      parse_needs, whole_number)
from .sarfwazn import monthly_baseline, plan_schedule

# 0.4.0: unknown payload keys are refused by name. Pre-0.4.0 a typo
# ("lamda", "need", "pickup_method") was silently ignored and the job
# ran with defaults -- a different plan than the one requested.
_JOB_KEYS = {
    "plan": {"snapshot_id", "corridor", "needs", "lam", "max_batch",
             "cap", "constraints"},
    "corridors": {"snapshot_id", "corridor", "amount"},
    "sdg": {"snapshot_id", "corridor", "amount"},
    "regret": {"snapshot_id", "corridor", "amount"},
    "savings": {"snapshot_id", "corridor", "monthly_need", "months",
                "constraints"},
}


def run_job(store, kind, payload) -> dict:
    if kind not in _JOB_KEYS:
        raise ValueError(f"unknown job kind {kind!r}")
    check_payload_keys(kind, payload, _JOB_KEYS[kind])
    snapshot_id, corridor = parse_common(payload)
    offers = store.offers(snapshot_id, corridor)
    if not offers:
        raise ValueError("no offers in snapshot/corridor")
    constraints = parse_constraints(payload.get("constraints"))
    if kind == "plan":
        # Absent needs = documented default year; present-but-empty is
        # refused (pre-0.4.0 `or` silently substituted the default).
        needs = (parse_needs(payload["needs"]) if "needs" in payload
                 else [200.0] * 12)
        lam = finite_number("lam", payload.get("lam", 0.005), minimum=0.0)
        max_batch = whole_number("max_batch", payload.get("max_batch", 3),
                                 minimum=1, maximum=MAX_BATCH_MONTHS)
        cap = payload.get("cap")
        if cap is not None:
            cap = finite_number("cap", cap, minimum=0.0,
                                exclusive_minimum=True)
        total, sends = plan_schedule(
            needs, offers, lam=lam, max_batch=max_batch,
            constraints=constraints, cap=cap)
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
    if kind in ("corridors", "sdg", "regret"):
        amount = finite_number(
            "amount", payload.get("amount", 200.0 if kind != "regret" else 500.0),
            minimum=0.0, exclusive_minimum=True)
        if kind == "corridors":
            return {"corridors": corridor_report(offers, amount)}
        if kind == "sdg":
            return sdg_summary(offers, amount)
        return regret_report(offers, amount)
    # savings
    monthly_need = finite_number("monthly_need",
                                 payload.get("monthly_need", 200.0),
                                 minimum=0.0, exclusive_minimum=True)
    months = whole_number("months", payload.get("months", 12), minimum=1,
                          maximum=MAX_HORIZON_MONTHS)
    return savings_vs_average(offers, monthly_need, months, constraints)


def process_one(store, job_id=None) -> bool:
    # 0.5.0: atomic claim. With job_id, runs exactly that job (the
    # HTTP caller gets its own result even if stale queued jobs sit
    # ahead of it); without, claims the oldest queued. A job already
    # claimed/finished by another worker returns False, never a
    # duplicate execution.
    job = store.claim_job(job_id)
    if job is None:
        return False
    try:
        result = run_job(store, job["kind"], json.loads(job["payload"]))
        store.finish_job(job["id"], result, "done")
    except RequestContractError as exc:
        # Refused by field name; the job fails, it never silently runs
        # with substituted defaults and it never stays 'running'.
        store.finish_job(job["id"],
                         {"error": str(exc), "field": exc.field}, "error")
    except Exception as exc:  # surfaced in job result, never swallowed
        store.finish_job(job["id"], {"error": str(exc)}, "error")
    return True


def process_all(store) -> int:
    count = 0
    while process_one(store):
        count += 1
    return count
