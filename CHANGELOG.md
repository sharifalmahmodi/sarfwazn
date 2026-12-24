# Changelog
## 0.2.0 — 2026-12-24
Pareto-preserving access-point dedupe. 0.1.0 kept only the row
cheapest at USD 200 per firm/pickup/instrument before amount-aware
ranking and speed/coverage filtering; measured on the raw RPW panel
(199,024 transparent offers, 16,927 duplicate groups) that discarded
a strictly faster variant costing <=0.25pp more in 2.32% of groups
(Arab 1.96%), and the kept row was not cheapest at USD 500 in 3.53%
(mean regret 0.028pp). Constraint-feasibility harm was 0.13% of Arab
corridor-periods (below its pre-registered bar — printed, not
hidden). dedupe() now keeps rows undominated on (cost at 200, cost
at 500, speed, coverage); mode="cheapest200" reproduces 0.1.0 for
the benchmark. Offers 180,047 -> 182,340; evaluation re-run
(fee-only regret 0.893 -> 0.914pp on 787 cq, schedule headline
unchanged 1.72% vs 2.64%). scripts/dedupe_benchmark.py +
docs/dedupe-pareto.json, 20 tests.
## 0.1.0 — 2026-12-21
First release: SARFWAZN schedule optimiser, amount-aware SmaRT
ranking, EWMA persistence forecast, SDG 10.c analytics, Arabic
console + household sheet, SDK/CLI, RPW ingest + evaluation scripts,
18 tests. Split-send measured and rejected (ADR 0002).
