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
          "total_pct_200", "total_pct_500"]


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


def dedupe(offers) -> list:
    """One row per corridor/period/provider/pickup: keep the cheapest.

    RPW sometimes lists the same firm+pickup twice (different access
    points); keeping the cheapest is the sender-favourable convention
    and is disclosed wherever numbers are reported.
    """
    best = {}
    for o in offers:
        key = (o.period, o.corridor, o.key)
        if key not in best or o.total_pct_200 < best[key].total_pct_200:
            best[key] = o
    return list(best.values())


def group_by_corridor(offers) -> dict:
    out = {}
    for o in offers:
        out.setdefault(o.corridor, []).append(o)
    return out
