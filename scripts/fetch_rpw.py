#!/usr/bin/env python3
"""Download World Bank RPW complete dataset (CC BY 4.0) and convert to
SarfWazn CSV. Attribution: The World Bank, Remittance Prices
Worldwide, available at http://remittanceprices.worldbank.org
Requires openpyxl for the workbook conversion step only."""
import argparse, sys, urllib.request
sys.path.insert(0, "src")
from sarfwazn.ingest import dedupe, offer_from_rpw_row, save_csv

URL = ("https://datacatalogfiles.worldbank.org/ddh-published/0037898/"
       "DR0095523/rpw_dataset_2011_2025_q3.xlsx")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", default="rpw_dataset.xlsx")
    ap.add_argument("--out", default="offers_rpw.csv")
    ap.add_argument("--skip-download", action="store_true")
    args = ap.parse_args()
    if not args.skip_download:
        print(f"downloading {URL}")
        urllib.request.urlretrieve(URL, args.xlsx)
    import openpyxl
    wb = openpyxl.load_workbook(args.xlsx, read_only=True, data_only=True)
    ws = wb["Dataset (from Q2 2016)"]
    rows = ws.iter_rows(values_only=True)
    header = list(next(rows))[:42]
    offers = []
    for values in rows:
        row = dict(zip(header, values))
        if str(row.get("transparent", "")).lower() != "yes":
            continue
        offer = offer_from_rpw_row(row)
        if offer:
            offers.append(offer)
    offers = dedupe(offers)
    print(f"wrote {save_csv(offers, args.out)} offers to {args.out}")

if __name__ == "__main__":
    main()
