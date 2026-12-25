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


def load_csv(path) -> list:
    offers = []
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            offers.append(Offer(
                period=row["period"], source_code=row["source_code"],
                source_name=row["source_name"], dest_code=row["dest_code"],
                dest_name=row["dest_name"], firm=row["firm"],
                firm_type=row.get("firm_type", ""),
                pickup_method=row.get("pickup_method", "Cash"),
                payment_instrument=row.get("payment_instrument", ""),
                speed=row.get("speed", ""), coverage=row.get("coverage", ""),
                fee200=float(row["fee200"]), fee500=float(row["fee500"]),
                margin=float(row["margin"]),
                total_pct_200=float(row["total_pct_200"]),
                total_pct_500=float(row["total_pct_500"]),
                # Optional since 0.3.0: absent/empty in old files ->
                # None, which falls back to the single-margin model.
                margin500=(float(row["margin500"])
                           if row.get("margin500") not in (None, "")
                           else None),
            ))
    return offers


def save_csv(offers, path) -> int:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        for o in offers:
            writer.writerow({f: getattr(o, f) for f in FIELDS})
    return len(offers)


def load_json(path) -> list:
    with open(path, encoding="utf-8") as fh:
        return [Offer(**{k: v for k, v in row.items() if k in FIELDS})
                for row in json.load(fh)]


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
