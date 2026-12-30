"""Strict request contract shared by API, CLI, worker and SDK (0.4.0).

Pre-0.4.0 every door coerced instead of validating, and some coercions
silently *widened* what the user asked for: ``max_speed_days=0`` became
unconstrained (``0 or inf``), a typo'd constraint key was ignored, an
empty ``needs`` list became a default year of USD 200, and a negative
liquidity price lambda produced a plan whose reported total cost was
negative. A planning tool whose constraints can vanish silently is
worse than one that refuses: the family is told a slow bank-account
product is their cash-pickup plan.

This module is the single parser. Every invalid field is refused by
name via :class:`RequestContractError` (a ValueError, so existing
callers that catch ValueError keep working). Absent fields keep their
documented defaults; present-but-invalid fields never do.
"""
from __future__ import annotations

import math

from .domain import Constraints

# 0.9.0 resource envelope. The 0.4.0 contract checked sign/type but
# set no upper bound, so tiny inputs amplified into huge work
# (measured live on unmodified 0.8.0, SAU-YEM 7 offers): savings
# months=12000 accepted in 0.793s and months has no cap, so a
# 20-byte {"months": 10000000} job allocates a 10^7-entry needs list
# and runs the DP over it; plan T=240 max_batch=240 took 0.976s vs
# 0.013s at max_batch=3 (deviation sums make it cubic-ish in the
# batch window); split_send_gain units=amount/step=500 took 0.259s
# and grows quadratically per offer, with units unbounded (amount=
# 1e9, step=0.01 asks for a 10^11-entry DP list); Store.list_jobs
# limit=-1/10**9 returned every row (300/300 in the probe). Named
# caps, refused before allocation; boundary values stay accepted:
# a 50-year horizon, a 3-year batch window, a 1000-unit split grid
# and a 1000-row job page are each far beyond the documented use
# (12-month plans, max_batch=3, step=50 on USD 1000, list_jobs(20)).
MAX_HORIZON_MONTHS = 600
MAX_BATCH_MONTHS = 36
MAX_SPLIT_UNITS = 1000
MAX_LIST_LIMIT = 1000


class RequestContractError(ValueError):
    """A request field is present but invalid; ``field`` names it."""

    def __init__(self, field: str, message: str):
        self.field = field
        super().__init__(f"{field}: {message}")


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def finite_number(field, value, *, minimum=None, exclusive_minimum=False):
    if not _is_number(value) or not math.isfinite(value):
        raise RequestContractError(
            field, f"must be a finite number, got {value!r}")
    value = float(value)
    if minimum is not None:
        if exclusive_minimum and not value > minimum:
            raise RequestContractError(
                field, f"must be > {minimum:g}, got {value:g}")
        if not exclusive_minimum and value < minimum:
            raise RequestContractError(
                field, f"must be >= {minimum:g}, got {value:g}")
    return value


def whole_number(field, value, *, minimum=1, maximum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        # JSON 3.0 is a float; accept only integral values explicitly.
        if _is_number(value) and math.isfinite(value) and float(value).is_integer():
            value = int(value)
        else:
            raise RequestContractError(
                field, f"must be a whole number, got {value!r}")
    if value < minimum:
        raise RequestContractError(
            field, f"must be >= {minimum}, got {value}")
    if maximum is not None and value > maximum:
        raise RequestContractError(
            field, f"must be <= {maximum} (resource envelope), "
                   f"got {value}")
    return value


def string_list(field, value):
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise RequestContractError(
            field, f"must be a list of strings, got {type(value).__name__} "
                   f"{value!r} (a bare string is not a list)")
    out = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise RequestContractError(
                field, f"entries must be non-empty strings, got {item!r}")
        out.append(item)
    return tuple(out)


def parse_constraints(raw) -> Constraints:
    """Parse the constraints object; unknown keys are refused, never
    ignored -- a typo'd ``pickup_method`` must not silently drop the
    cash-pickup requirement."""
    if raw is None:
        return Constraints()
    if not isinstance(raw, dict):
        raise RequestContractError(
            "constraints", f"must be an object, got {type(raw).__name__}")
    allowed = {"pickup_methods", "max_speed_days", "firm_types",
               "exclude_firms", "min_coverage"}
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise RequestContractError(
            "constraints", f"unknown key(s) {unknown}; allowed: {sorted(allowed)}")
    max_speed = raw.get("max_speed_days")
    if max_speed is not None:
        # 0 is a real constraint ("only instant"), never unconstrained.
        max_speed = finite_number("max_speed_days", max_speed, minimum=0.0)
    coverage = raw.get("min_coverage") or ""
    if not isinstance(coverage, str):
        raise RequestContractError(
            "min_coverage", f"must be a string, got {coverage!r}")
    if coverage.strip().lower() == "high":
        coverage = "High"
    elif coverage.strip() == "":
        coverage = ""
    else:
        raise RequestContractError(
            "min_coverage", f"must be \"High\" or empty, got {coverage!r}")
    return Constraints(
        pickup_methods=string_list("pickup_methods", raw.get("pickup_methods")),
        max_speed_days=math.inf if max_speed is None else max_speed,
        firm_types=string_list("firm_types", raw.get("firm_types")),
        exclude_firms=string_list("exclude_firms", raw.get("exclude_firms")),
        min_coverage=coverage,
    )


def parse_needs(value):
    if not isinstance(value, (list, tuple)) or len(value) == 0:
        raise RequestContractError(
            "needs", "must be a non-empty list of monthly USD amounts; "
                     "omit the field entirely for the default year")
    if len(value) > MAX_HORIZON_MONTHS:
        raise RequestContractError(
            "needs", f"horizon is {len(value)} months; limit is "
                     f"{MAX_HORIZON_MONTHS} months (resource envelope)")
    return [finite_number(f"needs[{i}]", n, minimum=0.0,
                          exclusive_minimum=True)
            for i, n in enumerate(value)]


def check_payload_keys(kind, payload, allowed):
    if not isinstance(payload, dict):
        raise RequestContractError(
            "payload", f"must be a JSON object, got {type(payload).__name__}")
    unknown = sorted(set(payload) - set(allowed))
    if unknown:
        raise RequestContractError(
            "payload", f"unknown key(s) {unknown} for {kind} job; "
                       f"allowed: {sorted(allowed)}")


def parse_common(payload):
    """snapshot_id / corridor shared by every job kind."""
    snapshot_id = payload.get("snapshot_id")
    if snapshot_id is not None:
        snapshot_id = whole_number("snapshot_id", snapshot_id, minimum=1)
    corridor = payload.get("corridor")
    if corridor is not None and (not isinstance(corridor, str)
                                 or not corridor.strip()):
        raise RequestContractError(
            "corridor", f"must be a non-empty string like \"SAU-YEM\", "
                        f"got {corridor!r}")
    return snapshot_id, corridor
