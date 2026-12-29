"""Ingest: World Bank RPW exports and SarfWazn CSV/JSON offer files.

RPW attribution (CC BY 4.0): "The World Bank, Remittance Prices
Worldwide, available at http://remittanceprices.worldbank.org".
SarfWazn is not endorsed by the World Bank. The full 48MB workbook is
never bundled; scripts/fetch_rpw.py downloads and converts it, and
examples/offers_arab_2025q3.csv ships one attributed snapshot subset.
"""
from __future__ import annotations

import csv
import json
import math

from .domain import Offer

FIELDS = ["period", "source_code", "source_name", "dest_code", "dest_name",
          "firm", "firm_type", "pickup_method", "payment_instrument",
          "speed", "coverage", "fee200", "fee500", "margin",
          "total_pct_200", "total_pct_500",
          # 0.3.0: appended at the end so the pre-0.3.0 column order
          # stays a prefix; old files without it still load.
          "margin500"]


def _clean(value):
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def offer_from_rpw_row(row: dict) -> Offer | None:
    """Convert one RPW 'Dataset (from Q2 2016)' row (dict by header).

    cc1 = USD 200, cc2 = USD 500. fee_usd = (total% - fx margin%) *
    amount / 100. Non-transparent services are excluded by the caller
    for headline statistics, matching World Bank methodology.
    """
    try:
        total200 = float(row["cc1 total cost %"])
        total500 = float(row["cc2 total cost %"])
        margin200 = float(row["cc1 fx margin"])
        margin500 = float(row["cc2 fx margin"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-2 < total200 < 40 and -2 < total500 < 40):
        return None  # documented plausibility filter, docs/benchmarks.md
    return Offer(
        period=str(row["period"]),
        source_code=str(row["source_code"]), source_name=str(row["source_name"]),
        dest_code=str(row["destination_code"]), dest_name=str(row["destination_name"]),
        firm=str(row["firm"]), firm_type=str(row.get("firm_type") or ""),
        pickup_method=str(row.get("pickup method") or "Cash"),
        payment_instrument=str(row.get("payment instrument") or ""),
        speed=str(row.get("speed actual") or ""),
        coverage=str(row.get("receiving network coverage") or ""),
        fee200=(total200 - margin200) * 2.0,
        fee500=(total500 - margin500) * 5.0,
        margin=margin200 / 100.0,
        total_pct_200=total200, total_pct_500=total500,
        # 0.3.0: keep the cc2 margin instead of discarding it --
        # pre-0.3.0 modelled cost at 500 used the cc1 margin and
        # generally missed the published total_pct_500.
        margin500=margin500 / 100.0,
    )


# 0.7.0 snapshot integrity. Pre-0.7.0 load_csv/load_json coerced
# without validating: float("nan") loaded fine and a NaN candidate
# PASSED the CI gate (every NaN comparison is False, so no violation
# fired), and an appended corrupt row (fee200=-1000, margin=-0.5)
# became the cheapest offer at -50% modelled cost (measured live on
# 0.6.0, scripts/snapshot_integrity_benchmark.py). The RPW path always
# had a plausibility filter; the user-file doors now apply the same
# band and refuse by row/field name instead of poisoning downstream
# ranking, planning and gating. A multi-period *panel* file still
# loads (evaluation needs it); single-period semantics are enforced
# where a snapshot is assumed (require_single_period below).
_REQUIRED_TEXT = ("period", "source_code", "source_name", "dest_code",
                  "dest_name", "firm")
_REQUIRED_NUMERIC = ("fee200", "fee500", "margin",
                     "total_pct_200", "total_pct_500")
# Documented RPW plausibility band for a total-cost percentage
# (offer_from_rpw_row); applied to the published totals and to the
# modelled cost at both measured amounts, which is the same quantity
# estimated from fee+margin.
_PCT_BAND = (-2.0, 40.0)


def validate_offer(offer: Offer, where: str) -> Offer:
    """Refuse a corrupt offer by field name; return it unchanged."""
    for f in _REQUIRED_TEXT:
        value = getattr(offer, f)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{where}: {f} must be a non-empty string, "
                             f"got {value!r}")
    for f in ("firm_type", "pickup_method", "payment_instrument",
              "speed", "coverage"):
        value = getattr(offer, f)
        if not isinstance(value, str):
            raise ValueError(f"{where}: {f} must be a string, got {value!r}")
    for f in _REQUIRED_NUMERIC + ("margin500",):
        value = getattr(offer, f)
        if value is None and f == "margin500":
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            raise ValueError(f"{where}: {f} must be a finite number, "
                             f"got {value!r}")
    for f in ("margin", "margin500"):
        value = getattr(offer, f)
        if value is not None and not -1.0 < value < 1.0:
            raise ValueError(f"{where}: {f}={value!r} is outside (-1, 1); "
                             "an FX margin is a fraction of the amount sent")
    for f, pct in (("total_pct_200", offer.total_pct_200),
                   ("total_pct_500", offer.total_pct_500),
                   ("modelled cost_pct(200)", offer.cost_pct(200)),
                   ("modelled cost_pct(500)", offer.cost_pct(500))):
        if not _PCT_BAND[0] < pct < _PCT_BAND[1]:
            raise ValueError(
                f"{where}: {f}={pct:.3f}% is outside the documented "
                f"plausibility band {_PCT_BAND} (corrupt row?)")
    return offer


def require_single_period(offers, label: str = "snapshot"):
    """A snapshot is one price period; refuse a merged panel by name.

    Pre-0.7.0 corridor analytics grouped by corridor only, so a
    candidate CSV with the new quarter appended to the old one merged
    both periods per corridor and the gate's SmaRT picked the old
    cheap rows -- a +3pp SAU-YEM regression PASSED (mean 2.545 ->
    2.272). Returns the single period, or None for no offers (the
    caller decides whether empty is an error).
    """
    periods = sorted({o.period for o in offers})
    if len(periods) > 1:
        raise ValueError(f"{label}: mixed periods {periods}; a snapshot "
                         "is one period -- split the file or filter to "
                         "one period first")
    return periods[0] if periods else None


def _csv_number(row, field, where):
    raw = row.get(field)
    try:
        return float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{where}: {field} must be a number, "
                         f"got {raw!r}") from None


def load_csv(path) -> list:
    offers = []
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        unknown = [c for c in header if c not in FIELDS]
        if unknown:
            raise ValueError(f"{path}: unknown column(s) {unknown}; "
                             f"expected a subset of {FIELDS}")
        missing = [c for c in _REQUIRED_TEXT + _REQUIRED_NUMERIC
                   if c not in header]
        if missing:
            raise ValueError(f"{path}: missing required column(s) {missing}")
        for n, row in enumerate(reader, start=2):  # line 1 is the header
            where = f"{path} row {n}"
            if None in row:  # more values than header columns
                raise ValueError(f"{where}: more values than columns")
            offers.append(validate_offer(Offer(
                period=row["period"], source_code=row["source_code"],
                source_name=row["source_name"], dest_code=row["dest_code"],
                dest_name=row["dest_name"], firm=row["firm"],
                firm_type=row.get("firm_type") or "",
                pickup_method=(row["pickup_method"]
                               if row.get("pickup_method") is not None
                               else "Cash"),
                payment_instrument=row.get("payment_instrument") or "",
                speed=row.get("speed") or "", coverage=row.get("coverage") or "",
                fee200=_csv_number(row, "fee200", where),
                fee500=_csv_number(row, "fee500", where),
                margin=_csv_number(row, "margin", where),
                total_pct_200=_csv_number(row, "total_pct_200", where),
                total_pct_500=_csv_number(row, "total_pct_500", where),
                # Optional since 0.3.0: absent/empty in old files ->
                # None, which falls back to the single-margin model.
                margin500=(_csv_number(row, "margin500", where)
                           if row.get("margin500") not in (None, "")
                           else None),
            ), where))
    return offers


def save_csv(offers, path) -> int:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        for o in offers:
            writer.writerow({f: getattr(o, f) for f in FIELDS})
    return len(offers)


def load_json(path) -> list:
    # 0.7.0: pre-0.7.0 unknown keys were silently dropped, so a typo'd
    # "fee_200" left fee200 at its 0.0 default and the row priced as
    # margin-only; string numbers loaded and crashed unnamed later.
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON list of offer objects")
    offers = []
    for n, row in enumerate(data):
        where = f"{path} item {n}"
        if not isinstance(row, dict):
            raise ValueError(f"{where}: expected an object, got {row!r}")
        unknown = [k for k in row if k not in FIELDS]
        if unknown:
            raise ValueError(f"{where}: unknown field(s) {unknown}; "
                             f"expected a subset of {FIELDS}")
        missing = [f for f in _REQUIRED_TEXT + _REQUIRED_NUMERIC
                   if f not in row]
        if missing:
            raise ValueError(f"{where}: missing required field(s) {missing}")
        offers.append(validate_offer(Offer(**row), where))
    return offers


_COVERAGE_RANK = {"high": 2, "medium": 1, "low": 0}


def _dominates(a: Offer, b: Offer) -> bool:
    """a is at least as good as b on cost curve, speed and coverage."""
    ka = (a.cost_pct(200), a.cost_pct(500), a.speed_days,
          -_COVERAGE_RANK.get(a.coverage.strip().lower(), 0))
    kb = (b.cost_pct(200), b.cost_pct(500), b.speed_days,
          -_COVERAGE_RANK.get(b.coverage.strip().lower(), 0))
    return all(x <= y for x, y in zip(ka, kb)) and ka != kb


def dedupe(offers, mode: str = "pareto") -> list:
    """Collapse RPW access-point duplicates without losing variants.

    RPW lists the same firm+pickup+instrument at several access
    points. The 0.1.0 rule kept only the row cheapest at USD 200;
    measured on the full RPW panel (docs/dedupe-pareto.json) that
    discarded a strictly faster variant costing <=0.25pp more in
    2.32% of duplicate groups, and the kept row was not the cheapest
    at USD 500 in 3.53% of groups (mean regret 0.028pp) -- small,
    but dedupe runs before amount-aware ranking and speed/coverage
    constraint filtering, so a discarded variant could never win.

    Default mode="pareto" keeps every row not dominated on
    (modelled cost at 200, cost at 500, speed, coverage); exact
    duplicates still collapse to one. mode="cheapest200" reproduces
    the 0.1.0 rule for the benchmark only.
    """
    groups: dict = {}
    for o in offers:
        groups.setdefault((o.period, o.corridor, o.key), []).append(o)
    out = []
    for rows in groups.values():
        if mode == "cheapest200":
            out.append(min(rows, key=lambda o: o.total_pct_200))
        elif mode == "pareto":
            kept = []
            for o in rows:
                if any(_dominates(k, o) or k == o for k in kept):
                    continue
                kept = [k for k in kept if not _dominates(o, k)]
                kept.append(o)
            out.extend(kept)
        else:
            raise ValueError(f"unknown dedupe mode: {mode!r}")
    return out


def group_by_corridor(offers) -> dict:
    out = {}
    for o in offers:
        out.setdefault(o.corridor, []).append(o)
    return out
