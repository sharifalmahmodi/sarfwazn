"""CI corridor-cost gate (0.6.0): fail a pipeline when a new price
snapshot makes remittance corridors materially more expensive.

Compares baseline vs candidate snapshots on their COMMON corridors
(added/removed corridors are reported, never silently dropped):
mean SmaRT increase, worst single-corridor SmaRT increase (a mean
improvement must not hide one corridor's collapse), and increase in
the share of corridors whose SmaRT exceeds the SDG 10.c 5% line.
This is a policy gate over snapshot prices; thresholds are the
operator's choice, not a statistical claim.
"""
from __future__ import annotations

from statistics import mean

from .analytics import corridor_report
from .request import finite_number


def compare_snapshots(baseline_offers, candidate_offers, amount=200.0,
                      max_mean_smart_increase_pp=0.1,
                      max_corridor_smart_increase_pp=0.5,
                      max_above5_share_increase_pp=1.0) -> dict:
    amount = finite_number("amount", amount, minimum=0.0,
                           exclusive_minimum=True)
    limits = {}
    for name, value in (
            ("max_mean_smart_increase_pp", max_mean_smart_increase_pp),
            ("max_corridor_smart_increase_pp",
             max_corridor_smart_increase_pp),
            ("max_above5_share_increase_pp",
             max_above5_share_increase_pp)):
        limits[name] = finite_number(name, value, minimum=0.0)
    # 0.7.0: corridor_report refuses mixed-period/corrupt snapshots;
    # label which side refused so the operator fixes the right file.
    def report(offers, label):
        try:
            return {r["corridor"]: r for r in corridor_report(offers, amount)}
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from None
    base = report(baseline_offers, "baseline")
    cand = report(candidate_offers, "candidate")
    if not base:
        raise ValueError("baseline: no offers")
    if not cand:
        raise ValueError("candidate: no offers")
    common = sorted(set(base) & set(cand))
    if not common:
        raise ValueError("baseline/candidate: no common corridors to compare")
    deltas = {c: round(cand[c]["smart_pct"] - base[c]["smart_pct"], 3)
              for c in common}
    mean_base = mean(base[c]["smart_pct"] for c in common)
    mean_cand = mean(cand[c]["smart_pct"] for c in common)
    above_base = 100.0 * sum(base[c]["above_5pct"] for c in common) / len(common)
    above_cand = 100.0 * sum(cand[c]["above_5pct"] for c in common) / len(common)
    worst = max(common, key=lambda c: deltas[c])
    violations = []
    if mean_cand - mean_base > limits["max_mean_smart_increase_pp"]:
        violations.append(
            f"mean SmaRT {mean_base:.3f}% -> {mean_cand:.3f}% "
            f"(+{mean_cand-mean_base:.3f}pp > "
            f"{limits['max_mean_smart_increase_pp']:g}pp allowed)")
    if deltas[worst] > limits["max_corridor_smart_increase_pp"]:
        violations.append(
            f"corridor {worst} SmaRT {base[worst]['smart_pct']:.3f}% -> "
            f"{cand[worst]['smart_pct']:.3f}% (+{deltas[worst]:.3f}pp > "
            f"{limits['max_corridor_smart_increase_pp']:g}pp allowed)")
    if above_cand - above_base > limits["max_above5_share_increase_pp"]:
        violations.append(
            f"share of corridors above SDG 5% {above_base:.1f}% -> "
            f"{above_cand:.1f}% (+{above_cand-above_base:.1f}pp > "
            f"{limits['max_above5_share_increase_pp']:g}pp allowed)")
    return {
        "amount": amount, "common_corridors": len(common),
        "added_corridors": sorted(set(cand) - set(base)),
        "removed_corridors": sorted(set(base) - set(cand)),
        "mean_smart_baseline_pct": round(mean_base, 3),
        "mean_smart_candidate_pct": round(mean_cand, 3),
        "worst_corridor": worst,
        "worst_corridor_delta_pp": deltas[worst],
        "above5_share_baseline_pct": round(above_base, 1),
        "above5_share_candidate_pct": round(above_cand, 1),
        "corridor_deltas_pp": deltas,
        "limits": limits, "violations": violations,
        "passed": not violations,
    }


def format_gate_text(result: dict) -> str:
    lines = [
        f"common corridors: {result['common_corridors']} "
        f"(added {result['added_corridors'] or 'none'}, "
        f"removed {result['removed_corridors'] or 'none'})",
        f"mean SmaRT: {result['mean_smart_baseline_pct']:.3f}% -> "
        f"{result['mean_smart_candidate_pct']:.3f}%",
        f"worst corridor: {result['worst_corridor']} "
        f"{result['worst_corridor_delta_pp']:+.3f}pp",
        f"above SDG 5%: {result['above5_share_baseline_pct']:.1f}% -> "
        f"{result['above5_share_candidate_pct']:.1f}%",
    ]
    if result["passed"]:
        lines.append("PASS: no corridor-cost regression beyond limits")
    else:
        lines.append("FAIL: corridor-cost regression")
        lines += [f"  - {v}" for v in result["violations"]]
    return "\n".join(lines)
