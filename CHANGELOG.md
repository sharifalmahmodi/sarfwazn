# Changelog
## 0.7.0 — 2026-12-29
Snapshot integrity. Pre-0.7.0 the user-file doors coerced without
validating and corridor analytics grouped by corridor only, so the
0.6.0 CI gate could pass silently on corrupt input (measured live on
0.6.0, pre-registered bars, 94 real 2025Q3 offers/8 corridors): a
candidate with the regressed quarter appended to the old period's
rows PASSED (mean SmaRT 2.545 -> 2.272, old cheap rows hid the
SAU-YEM +3pp regression); a candidate with fee200=nan on SAU-YEM
PASSED with mean SmaRT NaN (no NaN comparison ever fires); an
appended corrupt row (fee200=-1000, margin=-0.5) became the cheapest
offer at -50.0% modelled cost. Fix: load_csv/load_json validate
every row (finite numbers, margin a fraction in (-1,1), published
totals and modelled cost at 200/500 inside the documented RPW
plausibility band (-2,40)%, required text non-empty, unknown
columns/keys and missing fields refused by row/field name -- a
typo'd JSON "fee_200" no longer leaves fee200 at its 0.0 default);
corridor_report/gate/store refuse mixed-period snapshots by name
and re-validate offers, so SDK-constructed NaN rows cannot pass
either; gate refusals name baseline vs candidate (CLI exit 3).
Controls unchanged: shipped examples load (5,758 + 94x3), gate
pass/regressed decisions and means identical (2.545 / 2.833).
Declared losses (breaking): files with unknown extra columns,
out-of-band totals/modelled costs, or mixed periods fed to
snapshot analytics/gate/store are now refused instead of silently
merged/coerced -- multi-period panel files still load for
evaluation; direct Offer construction still bypasses ingest
validation outside corridor_report/gate/store. Headline backtest
unchanged, not re-run.
scripts/snapshot_integrity_benchmark.py + docs/snapshot-integrity.json,
screenshot 09, 40 tests.
## 0.6.0 — 2026-12-27
CI corridor-cost gate. Pre-0.6.0 there was no gate subcommand and no
action.yml (measured live on 0.5.0: invalid choice exit 2, sdg exit 0
on any snapshot). `sarfwazn gate --baseline --candidate` compares
common corridors and exits 1 naming mean-SmaRT, worst-corridor and
above-SDG-5%-share violations (0 pass, 3 refusal by name); composite
action.yml; CI corridor-gate job self-gates fixtures and asserts the
regressed fixture fails. Fixture: 94 real 2025Q3 offers/8 corridors,
regressed derived SAU-YEM +3pp fails all three limits. Residual:
policy gate, operator thresholds, single-snapshot corridors reported
not compared. Headline unchanged, not re-run.
scripts/ci_gate_benchmark.py + docs/ci-gate.json, screenshot 08, 37 tests.
## 0.5.0 — 2026-12-26
Atomic job claim + HTTP integrity. Pre-0.5.0 the server enqueued a
job then `process_one()` ran the *oldest* queued job, so a stale
queued job ahead made a valid POST return its own still-queued job
as 422 with no result; and with no atomic claim or store lock, 10
worker threads draining 30 jobs produced 88 job.finish audits,
sqlite InterfaceError/SystemError, and 8/30 jobs in error (measured
live on unmodified 0.4.0, pre-registered bars). Also: /metrics
bypassed the Bearer token, query strings 404'd valid routes, request
bodies were unbounded, the console injected snapshot names via
unescaped innerHTML, auth used `==`, and no security headers were
sent. Fix: claim-by-id (`UPDATE ... WHERE status='queued'`) under a
store lock serialising the shared connection, caller runs exactly
its own job, metrics honours the token, query-string routing, 5MB
body cap (413), escaped console rendering, constant-time auth,
nosniff/DENY/no-referrer headers. Same probe after: stale-ahead POST
200 with clean-identical result, 30/30 unique finishes, 0 errors.
Headline backtest declared unchanged, not re-run.
scripts/job_integrity_benchmark.py + docs/job-integrity.json,
screenshot 07, 35 tests.
## 0.4.0 — 2026-12-25
Strict request contract. Pre-0.4.0 every door coerced instead of
validating and some coercions silently widened the request:
max_speed_days=0 became unconstrained (`0 or inf`; ARE-EGY chose a
2-day bank-account product at $12.00 where instant-only is $50.32),
a typo'd pickup_method key was ignored (ARE-IND bank-account $18.48
vs cash-only $31.36), needs=[] silently became a default year,
pickup_methods="Cash" became a tuple of characters, and lam=-0.05
reported a total cost of -$125.60 on USA-PHL. Measured on the shipped
2025Q3 snapshot, pre-registered bars all tripped: legacy silently
accepted or crashed unnamed on 19/28 reproduced invalid mutations;
fixed refuses 30/30 by field name; valid controls unchanged. One
strict parser (src/sarfwazn/request.py) now serves API/CLI/worker/SDK:
absent = documented default, present-but-invalid = refused by name
(HTTP 400 + field, CLI exit 3, worker failed-by-name, SDK pre-send);
unknown keys refused; malformed JSON / bad job id are 400, not handler
crashes. Headline backtest declared unchanged, not re-run.
scripts/request_contract_benchmark.py + docs/request-contract.json,
32 tests.
## 0.3.0 — 2026-12-25
Amount-dependent FX margin. RPW measures the FX margin at both
USD 200 (cc1) and USD 500 (cc2); pre-0.3.0 ingest kept only the cc1
margin, so modelled cost at the measured 500 point generally missed
the published total_pct_500 whenever a provider's margin differed by
amount, and amount-aware ranking/scheduling inherited the error.
Measured on the shipped 2025Q3 snapshot (5,758 offers,
pre-registered bars): margin differs by amount for 3.37% of offers;
legacy cost at 500 off by >0.1pp for 2.52%, >0.5pp for 1.41%
(max 3.01pp; Arab 0.21%/0.00%); cheapest-at-500 flipped in 0.87% of
345 corridors (mean regret 0.0022pp; Arab none). Only the >0.5pp
materiality bar tripped; the >0.1pp-share and flip/regret bars did
not -- printed, not hidden. Offer now carries margin500 (None =
legacy single-margin, exact 0.2.0 behaviour), interpolated between
200 and 500 and endpoint-clamped outside (no extrapolation of an
unmeasured margin); ingest stores the cc2 margin; CSV/JSON accept
optional margin500, old files still load. After-fix max error at 500
<0.0001pp on the snapshot; cost at 200 unchanged offer-by-offer.
Full-panel headline evaluation NOT re-run this round (see README).
scripts/margin_curve_benchmark.py + docs/margin-curve.json, 26 tests.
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
