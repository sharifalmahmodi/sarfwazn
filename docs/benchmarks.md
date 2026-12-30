# Benchmarks: definitions, filters, reproducibility

Data: The World Bank, Remittance Prices Worldwide (CC BY 4.0),
complete dataset 2011-Q3 2025; this evaluation uses the
"Dataset (from Q2 2016)" sheet: 182,340 offers after filters,
368 corridors, 2016Q2-2025Q3. Attribution required; no World Bank
endorsement is claimed or implied.

Filters (applied identically everywhere): transparent services only
(World Bank headline methodology); plausibility -2% < total cost <
40% at both $200 and $500 (removes a small number of corrupted
margin records, e.g. -67% FX margin); access-point duplicates per
corridor/period/firm/pickup-method/payment-instrument collapsed by
Pareto dominance on (modelled cost at $200, cost at $500, speed,
coverage) since 0.2.0 — 0.1.0 kept only the row cheapest at $200,
which discarded a strictly faster variant in 2.32% of 16,927
duplicate groups (scripts/dedupe_benchmark.py,
docs/dedupe-pareto.json; pre-registered bars, only that one tripped). Arab corridor: source or destination in the 22 Arab
states. Fee in USD derived as (total% - FX margin%) * amount / 100.

Tie-breaking: many providers advertise a zero fee, so fee-only and
persistence rankings are mostly ties; reported regret/realised cost
is the expected value under random tie-breaking among argmin offers,
never first-row luck.

Backtest: rolling 12-month windows starting 2019Q1, Arab corridors
with >=3 offers in each of 4 consecutive quarters (1,775 windows);
need $200/month; monthly sends priced from that quarter's snapshot
(RPW is quarterly — within-quarter price movement is unobserved and
this is stated, not smoothed over). SARFWAZN sees the same snapshot
prices as the monthly-cheapest oracle baseline, so the comparison
isolates scheduling, not forecasting; the separate persistence
backtest prices provider choice against next quarter.

Reproduce:
  pip install openpyxl
  python3 scripts/fetch_rpw.py --out offers_rpw.csv
  python3 scripts/evaluate.py --offers offers_rpw.csv --out docs/evaluation.json
  python3 scripts/load_test.py

Load (local, example snapshot 5,758 offers): ~2,300 plans/s,
~450 API plan POSTs/s (docs/load.json; machine-dependent).

Known measurement limits: amount curve extrapolated beyond $500;
liquidity lambda is a parameter, swept; no field pilot; RPW
corridor set is policy-selected and Yemen coverage is thin
(Saudi/UAE/US sources only in recent quarters).

Margin curve (0.3.0): since 0.3.0 an offer carries both measured FX
margins (margin at $200, margin500 at $500); margin_at interpolates
linearly between them and endpoint-clamps outside [200, 500] (the fee
curve keeps its slope extrapolation). Pre-0.3.0 the cc2 margin was
discarded at ingest, so modelled cost at $500 missed the published
total for the tail of providers whose margin differs by amount:
on the shipped 2025Q3 snapshot, >0.5pp for 1.41% of 5,758 offers
(max 3.01pp), cheapest-at-$500 flips in 0.87% of corridors
(scripts/margin_curve_benchmark.py, docs/margin-curve.json;
pre-registered bars, only the >0.5pp bar tripped). The full-panel
headline evaluation above predates this fix and has not been re-run
under it; $200-anchored figures are unaffected in principle,
amounts != $200 could move.

Domain integrity (0.8.0): the plausibility band above is enforced
at Offer construction, not only at file ingest -- pre-0.8.0 direct
construction bypassed it (fee200=nan gave a NaN corridor average; a
corrupt fee-1000/margin-0.5 offer priced at -50.0% and was chosen
by plan_schedule for a -1200.0 total, measured live on 0.7.0 over
the SAU-YEM baseline). Constraints and amount arguments are
validated at the same boundary. Benchmark:
scripts/domain_integrity_benchmark.py, docs/domain-integrity.json
(pre-registered bars B1-B4; controls identical to 0.7.0: cheapest
MoneyGram 2.3%, SmaRT 2.333%, corridor avg 2.401%, plan 30.4).
Headline evaluation above not re-run under this fix.

Resource envelope (0.9.0): named caps refused before allocation --
horizon <=600 months, max_batch <=36, split grid <=1000 units,
list_jobs limit 1..1000. Pre-0.9.0 tiny inputs amplified (savings
months=12000 accepted in 0.793s uncapped; plan T=240
max_batch=240 0.976s vs 0.013s at 3; split units quadratic and
unbounded; list_jobs(-1) returned all rows, measured live on
0.8.0 over the SAU-YEM baseline). Benchmark:
scripts/resource_envelope_benchmark.py, docs/resource-envelope.json
(pre-registered bars B1-B5; controls identical to 0.8.0: cheapest
MoneyGram 2.3%, SmaRT 2.333%, corridor avg 2.401%, plan 30.4).
Headline evaluation above not re-run under this fix.
