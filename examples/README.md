# Examples
`offers_2025q3.csv` — one attributed snapshot subset (2025Q3,
5,758 offers, 347 corridors) from: The World Bank, Remittance
Prices Worldwide, available at http://remittanceprices.worldbank.org
(CC BY 4.0). Not endorsed by the World Bank. Fetch the full panel
with `scripts/fetch_rpw.py`.

## ci-gate/

94 real 2025Q3 RPW offers over 8 corridors (`baseline.csv`,
`candidate-pass.csv` identical). `candidate-regressed.csv` is a
labelled derived snapshot (SAU-YEM margin +3pp, other corridors
-0.1pp) that must fail `sarfwazn gate` (exit 1).
