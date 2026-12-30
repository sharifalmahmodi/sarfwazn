# SarfWazn — صرف ووزن · remittance total-cost planning platform

**The advertised fee is not the price. The schedule is.** Ranking
remittance providers by their explicit fee while ignoring the FX
margin loses **0.914 percentage points** on Arab corridors — and
sending the same household need on an optimised schedule instead of
monthly cuts total cost from **2.64% to 1.72%** (liquidity penalty
included) across 1,775 rolling 12-month windows of real World Bank
prices, 2019–2025. SarfWazn is a self-hosted planning, audit and
SDG-analytics platform built around **SARFWAZN**, an original
send-schedule optimiser by Sharif Ahmed Mohammed Musaed AL-MAHMODI.
It never holds or transmits money and takes no affiliate commissions:
it tells a family, an NGO cash programme, or a regulator what a
corridor really costs and when to send.

![SARFWAZN schedule backtest on real prices](docs/screenshots/01-schedule-backtest.png)
*Rendered from the real evaluation output in `docs/evaluation.json`
(reproduce: `scripts/fetch_rpw.py` + `scripts/evaluate.py`).*

## Measured results (World Bank RPW, 182,340 offers, 2016Q2–2025Q3)

| Question | Result |
|---|---|
| SARFWAZN schedule vs monthly cheapest | **1.72% vs 2.64%** total cost+liquidity (λ=0.5%/mo, 1,775 windows) |
| vs fixed quarterly batching | **1.72% vs 2.03%** — optimal batch is 1mo 39% / 2mo 28% / 3mo 33% |
| vs corridor-average provider | **1.72% vs 5.29%** |
| SARFWAZN, cash-pickup only | 2.11% (unbanked recipients, still beats monthly cheapest) |
| Fee-only ranking regret | **0.914pp** (787 Arab corridor-quarters, 2023+) |
| Ranking a $500 send by the $200 table | 0.103pp regret; 11.2% of corridors lose >0.3pp |
| Cheapest total cost by amount | $200: 2.65% · $400: 1.89% · $500: 1.71% · $600: 1.58% · $1,000: 1.32% |
| Cash-pickup premium | 0.450pp over unconstrained cheapest |
| Split-send across providers | **0.000–0.001pp mean gain — measured, rejected, documented** |
| Provider persistence forecast | EWMA 3.236% realised vs cheapest-last 3.316% vs oracle 2.712% (1,933 cq) |
| SDG 10.c, 2025Q3 | Arab corridors: SmaRT mean 3.69%, only 58% below 3%, 20% above 5% |
| Access-point dedupe (0.2.0) | 0.1.0 kept only the row cheapest at $200 per firm/pickup; on 16,927 duplicate groups that discarded a strictly faster variant costing ≤0.25pp more in **2.32%** of groups (Arab 1.96%), and the kept row was not cheapest at $500 in 3.53% (mean regret 0.028pp — small, printed). 0.2.0 keeps Pareto-undominated variants (182,340 vs 180,047 offers); headlines above re-run, schedule result unchanged at 1.72% vs 2.64% |

Prices are quarterly snapshots, not live quotes — SarfWazn is a
planning/audit optimiser and says so in every output. The liquidity
price λ is a household parameter, swept in the backtest
(λ=0: 1.35%, λ=0.2%/mo: 1.51%, λ=1%/mo: 2.00%), not hidden.

![Hidden margin and amount curve](docs/screenshots/02-hidden-margin-amount-curve.png)
![Arabic household plan, Saudi Arabia to Yemen](docs/screenshots/03-arabic-household-plan.png)
![Pareto dedupe benchmark, real RPW panel](docs/screenshots/04-pareto-dedupe.png)
*Screenshot 04 is a labelled rendering of the real benchmark output
in `docs/dedupe-pareto.json` (reproduce:
`scripts/dedupe_benchmark.py --xlsx <rpw workbook>`).*

### 0.3.0 — amount-dependent FX margin

RPW measures the FX margin at both $200 and $500; pre-0.3.0 SarfWazn
kept only the $200 margin, so modelled cost at the *measured* $500
point generally missed the published total whenever a provider's
margin differed by amount. Measured on the shipped 2025Q3 snapshot
(5,758 offers; pre-registered bars, `scripts/margin_curve_benchmark.py`,
`docs/margin-curve.json`): the margin differs by amount for 3.37% of
offers — a concentrated tail, not a broad shift (median error
0.00pp). Legacy modelled cost at $500 was off by >0.1pp for 2.52% of
offers and >0.5pp for 1.41% (max 3.01pp; Arab corridors 0.21% /
0.00%), and flipped the cheapest-at-$500 choice in 0.87% of 345
corridors (mean regret 0.0022pp, max 0.63pp; Arab corridors: no
flips). Of the pre-registered materiality bars, only the >0.5pp
share bar tripped; the >0.1pp-share and flip/regret bars did not —
printed, not hidden. 0.3.0 carries `margin500` (interpolated between
$200–$500, endpoint-clamped outside; no extrapolation of an
unmeasured margin), making modelled cost exact at both measured
points (max error <0.0001pp at $500 on the snapshot) while cost at
$200 is unchanged offer-by-offer and offers/files without
`margin500` behave exactly as 0.2.0.

Honest limit: only the shipped snapshot was measured this round. The
full-panel headline evaluation above was **not** re-run; numbers
anchored at $200 are unaffected in principle, but any headline priced
at amounts ≠ $200 (schedule batching, $500 regret, cheapest-by-amount)
could move under the fix — the Arab snapshot subset suggests the
effect is small there, but that is not a full-panel measurement and
the table above remains the 0.2.0 measurement until re-run.

![Margin-curve benchmark, shipped 2025Q3 snapshot](docs/screenshots/05-margin-curve.png)
*Screenshot 05 is a labelled rendering of the real benchmark output
in `docs/margin-curve.json` (reproduce:
`scripts/margin_curve_benchmark.py`).*

### 0.4.0 — strict request contract (no silent widening)

Pre-0.4.0 every door (API/worker/CLI/SDK) coerced instead of
validating, and some coercions silently *widened* the request.
Measured on the shipped 2025Q3 snapshot (pre-registered bars,
`scripts/request_contract_benchmark.py`, `docs/request-contract.json`;
legacy column is a labelled 0.3.0 reproduction matched against live
0.3.0 probes): `max_speed_days=0` became "unconstrained" (`0 or inf`)
and on ARE-EGY chose a 2-day bank-account product ($12.00/yr plan)
where instant-only costs $50.32; a typo'd `pickup_method` key was
ignored and on ARE-IND chose a bank-account product ($18.48) where
cash-only costs $31.36; a negative liquidity price (`lam=-0.05`)
flipped the timing penalty's sign and reported a total cost of
**-$125.60** on USA-PHL. Across a 30-mutation invalid grid the legacy
doors silently accepted or crashed unnamed on 19/28 reproduced cases.
0.4.0 routes every door through one strict parser
(`src/sarfwazn/request.py`): absent fields keep documented defaults,
present-but-invalid fields are refused by field name (HTTP 400 with
`field`, CLI exit 3, worker job failed by name, SDK refuses before
sending); unknown/typo keys are refused, never ignored;
`max_speed_days=0` is a real constraint (honestly infeasible when no
product arrives instantly); valid controls are unchanged. Headline
backtest numbers above are unchanged and were **not** re-run this
round — the fix only refuses requests that were previously
misinterpreted. 32 tests.

![Request-contract benchmark, shipped 2025Q3 snapshot](docs/screenshots/06-request-contract.png)
*Screenshot 06 is a labelled rendering of the real benchmark output
in `docs/request-contract.json` (reproduce:
`scripts/request_contract_benchmark.py`).*

### 0.5.0 — atomic job claim + HTTP integrity

Pre-0.5.0 the server enqueued a job and then ran the *oldest*
queued job, not the caller's: with one stale queued job ahead, a
valid plan POST returned `422 {"job_id": 3}` with no result. Worse,
workers selected-then-ran with no atomic claim over one unserialised
SQLite connection — measured live on unmodified 0.4.0
(pre-registered bars, `scripts/job_integrity_benchmark.py`,
`docs/job-integrity.json`), 10 worker threads draining 30 jobs
produced **88 job.finish audits**, sqlite
InterfaceError/SystemError, and 8/30 jobs in error. The same probe
found /metrics answering 200 without the Bearer token,
`/api/jobs?limit=5` 404 and `/health?x=1` 401 (query strings broke
routing), unbounded request bodies, unescaped console innerHTML,
and no security headers. 0.5.0 claims jobs atomically by id
(`UPDATE ... WHERE status='queued'`) under a store lock, runs
exactly the caller's job, honours the token on /metrics, routes
query strings, caps bodies at 5MB (413), escapes console rendering,
compares tokens in constant time, and sends
nosniff/DENY/no-referrer headers. Same probe after: stale-ahead POST
200 with a clean-identical result, **30/30 unique finishes, 0
errors**. Headline backtest declared unchanged, not re-run. 35 tests.

![Job-integrity benchmark output](docs/screenshots/07-job-integrity.png)
*Screenshot 07 is a labelled rendering of the real benchmark output
in `docs/job-integrity.json` (reproduce:
`scripts/job_integrity_benchmark.py`).*

### 0.6.0 — CI corridor-cost gate (distribution door)

Pre-0.6.0 SarfWazn could report corridor costs but could not *gate*
anything: measured live on 0.5.0, `sarfwazn gate` was an invalid
choice (exit 2), there was no `action.yml`, and `sdg` exited 0 on any
snapshot however expensive. 0.6.0 adds
`sarfwazn gate --baseline old.csv --candidate new.csv [--amount 200]
[--max-mean-smart-increase-pp 0.1]
[--max-corridor-smart-increase-pp 0.5]
[--max-above5-share-increase-pp 1] [--format text|json]`: it compares
the snapshots on their common corridors (added/removed corridors are
reported, never silently dropped) and exits 1 naming every violation
— mean SmaRT rise, worst single-corridor SmaRT rise (a mean
improvement cannot hide one corridor's collapse), and rise in the
share of corridors above the SDG 10.c 5% line; exit 0 passes, exit 3
refuses by name. A composite `action.yml` ships the same gate for
GitHub Actions, and this repo's CI runs it on the shipped fixtures
and asserts the regressed fixture fails. Fixture
(`examples/ci-gate/`, `scripts/ci_gate_benchmark.py`,
`docs/ci-gate.json`): 94 real 2025Q3 RPW offers over 8 corridors;
passing candidate identical to baseline (mean SmaRT 2.545%, exit 0);
regressed candidate is a labelled derived snapshot (SAU-YEM margin
+3pp, other corridors -0.1pp) and fails all three limits — mean
2.545% -> 2.833%, SAU-YEM 2.333% -> 5.333%, above-5% share
0.0% -> 12.5% (exit 1). Residual declared: a policy gate over
snapshot prices, thresholds are the operator's choice; corridors
present in only one snapshot are reported, not compared. Headline
backtest unchanged, not re-run. 37 tests. Not listed on the GitHub
Marketplace — that external listing is the owner's decision; the
action is usable today via `uses: sharifalmahmodi/sarfwazn@v0.9.0`.

![CI corridor-cost gate output](docs/screenshots/08-ci-gate.png)
*Screenshot 08 is a labelled rendering of the real gate output in
`docs/ci-gate.json` (reproduce: `scripts/ci_gate_benchmark.py`).*

### 0.7.0 — snapshot integrity (the gate cannot pass silently)

The 0.6.0 gate was only as honest as its input files, and the input
doors coerced without validating. Measured live on 0.6.0
(pre-registered bars, `scripts/snapshot_integrity_benchmark.py`,
94 real 2025Q3 offers over 8 corridors): a candidate CSV with the
regressed quarter appended to the previous period's rows **passed**
the gate (mean SmaRT 2.545% -> 2.272% — corridor analytics grouped
by corridor only, so the old cheap rows hid the SAU-YEM +3pp
regression); a candidate with `fee200=nan` on the SAU-YEM rows
**passed with mean SmaRT NaN** (every NaN comparison is False, so no
violation ever fired); and an appended corrupt row
(`fee200=-1000, margin=-0.5`) became the cheapest offer in the
snapshot at **-50.0% modelled cost**. 0.7.0 validates every row at
`load_csv`/`load_json` (finite numbers, FX margin a fraction in
(-1, 1), published totals and modelled cost at USD 200/500 inside
the documented RPW plausibility band (-2, 40)%, required text
non-empty, unknown columns/keys and missing fields refused by
row/field name — a typo'd JSON `fee_200` no longer leaves the fee at
its 0.0 default), and `corridor_report`, the gate and the snapshot
store refuse mixed-period snapshots by name and re-validate offers,
so SDK-constructed NaN rows cannot pass either; gate refusals name
baseline vs candidate (CLI exit 3). Same benchmark after: all three
refused by name, CLI exits 3/3; controls unchanged (shipped examples
load, 5,758 + 94x3 rows; gate pass/regressed means identical at
2.545% / 2.833%). Declared losses: files with unknown extra columns,
out-of-band totals or modelled costs, or mixed periods fed to
snapshot analytics/gate/store are now refused instead of silently
merged or coerced (multi-period panel files still load for
evaluation), and direct `Offer` construction still bypasses ingest
validation outside `corridor_report`/gate/store. Headline backtest
unchanged, not re-run. 40 tests.

![Snapshot-integrity benchmark output](docs/screenshots/09-snapshot-integrity.png)
*Screenshot 09 is a labelled rendering of the real benchmark output
in `docs/snapshot-integrity.json` (reproduce:
`scripts/snapshot_integrity_benchmark.py`).*

### 0.8.0 — domain integrity (construction cannot bypass validation)

0.7.0 validated the file doors, but direct `Offer` construction —
the SDK door, `dataclasses.replace` — bypassed all of it. Measured
live on unmodified 0.7.0 (pre-registered bars,
`scripts/domain_integrity_benchmark.py`, SAU-YEM baseline, 7 offers;
controls: cheapest MoneyGram 2.3%, SmaRT 2.333%, corridor avg
2.401%, plan total 30.4): `fee200=nan`/`inf` constructed and the
corridor average returned NaN silently; `fee200=True` became the
cheapest offer at 0.5% (SmaRT 1.7); `fee200="4.0"` crashed with an
unnamed TypeError in `cost()`; `margin=1.5` constructed (corridor
avg 21.14); a corrupt offer (`fee200=fee500=-1000, margin=-0.5`,
totals -50) became cheapest at **-50.0%** (SmaRT -15.133, corridor
avg -4.149) and `plan_schedule` chose it for a **-1200.0** total;
`total_pct_200=999`, `firm=""`, `period=""`, `margin500=nan` all
constructed silently. Direct `Constraints` construction bypassed
the 0.4.0 request contract the same way: `max_speed_days=nan` was
silently unconstrained, `max_speed_days=-1` silently excluded every
offer, `pickup_methods="Cash"` worked by substring accident, and
`max_speed_days="1"` crashed unnamed; `cost(nan)`/`cost(inf)`
returned NaN and `cost(True)` priced a USD 1 send. 0.8.0 moves the
exact 0.7.0 rules into the domain: `Offer.__post_init__` validates
every construction (required text non-empty, optional text strings,
numeric finite non-bool, margin/margin500 in (-1, 1), published
totals and modelled cost at USD 200/500 inside the documented
(-2, 40)% band) and refuses by field name; `ingest.validate_offer`
keeps its API as a location-prefixed re-check, file loads still
name row/item + field, implausible RPW rows still filter to `None`,
and a corrupt store payload now raises a named ValueError on
reconstruction. `Constraints.__post_init__` refuses bare strings,
non-string/empty entries, NaN/negative/string/bool `max_speed_days`
(+inf stays the unconstrained sentinel, lists normalise to tuples)
and any `min_coverage` but `""`/`"High"` (case-insensitive);
`fee`/`margin_at`/`cost` refuse a non-finite, non-positive, bool or
string `amount` by name, valid amounts byte-identical. Same
benchmark after: corrupt Offer grid refused 11/11, Constraints grid
11/11 with valid constraints unchanged, amount grid 24/24; controls
unchanged (examples load 5,758 + 94x3; SAU-YEM cheapest MoneyGram
2.3%, SmaRT 2.333%, corridor avg 2.401%, plan total 30.4).
Declared losses (breaking): corrupt direct construction now raises
instead of pricing, and bare-string/negative-speed `Constraints`
are refused; headline backtest unchanged, not re-run. 44 tests.

![Domain-integrity benchmark output](docs/screenshots/10-domain-integrity.png)
*Screenshot 10 is a labelled rendering of the real benchmark output
in `docs/domain-integrity.json` (reproduce:
`scripts/domain_integrity_benchmark.py`).*

### 0.9.0 — resource envelope (tiny inputs cannot amplify)

The 0.4.0 contract checked sign and type but set no upper bound, so
tiny inputs amplified into huge work. Measured live on unmodified
0.8.0 (pre-registered bars, `scripts/resource_envelope_benchmark.py`,
SAU-YEM baseline, 7 offers; controls: cheapest MoneyGram 2.3%,
SmaRT 2.333%, corridor avg 2.401%, plan total 30.4):
`savings_vs_average` accepted `months=12000` in 0.793s with no cap
anywhere, so a 20-byte `{"months": 10000000}` savings job — or CLI
`--months 10000000` — allocated a 10^7-entry needs list and ran the
DP over it; `plan_schedule` at T=240, `max_batch=240` took 0.976s
vs 0.013s at `max_batch=3` (75x, deviation sums are cubic-ish in the
batch window) with `max_batch` unbounded, so one tiny JSON could
multiply both amplifications; `split_send_gain`'s grid
`units=amount/step` was unbounded and quadratic per offer
(units=500: 0.259s; `amount=1e9, step=0.01` asks for a 10^11-entry
DP list from two numbers); and `Store.list_jobs(limit=-1)` /
`limit=10**9` returned every job row (300/300 in the probe).
0.9.0 adds named caps refused before allocation, at every door
(SDK, API/worker job, CLI exit 3, SDK client): horizon
`needs`/`months` <= 600 months, `max_batch` <= 36, split grid
<= 1000 units, `list_jobs` limit within 1..1000 — each far beyond
the documented use (12-month plans, `max_batch=3`, step 50 on
$1,000, `list_jobs(20)`), and boundary values stay accepted
(600-month plan and 600x36 batch measured in the benchmark;
1000-unit split grid 2.77s on 7 offers, stated not hidden).
Candidates measured and rejected, not capped: corridor analytics
are input-proportional (1,880 offers, 0.018s), EWMA is linear
(10^6 values, 0.080s), `fixed_batch` with `batch=10**9` is
horizon-bounded (0.000s at T=12), huge `lam`/amounts do not
overflow silently (`lam=1e308` plans monthly-only; needs summing
to inf are refused by name since 0.8.0), the HTTP body was already
5MB-capped in 0.5.0, and ingest is file-proportional. Controls
unchanged (examples load 5,758 + 94x3; SAU-YEM cheapest MoneyGram
2.3%, SmaRT 2.333%, corridor avg 2.401%, plan total 30.4).
Declared losses (breaking): horizons over 600 months, batch
windows over 36, split grids over 1000 units and job pages over
1000 rows are now refused by name instead of running; headline
backtest unchanged, not re-run. 49 tests.

![Resource-envelope benchmark output](docs/screenshots/11-resource-envelope.png)
*Screenshot 11 is a labelled rendering of the real benchmark output
in `docs/resource-envelope.json` (reproduce:
`scripts/resource_envelope_benchmark.py`).*

## Why this exists

Remittances are a lifeline measured in hundreds of billions of
dollars a year; Egypt alone received about $29.6bn in 2024 and Saudi
Arabia sent about $46.6bn (World Bank / IOM figures). The global
average cost of sending $200 was still about 6.4% in 2025 against the
SDG 10.c target of under 3% by 2030, with banks near 15%. Comparison
sites answer "who is cheapest for $200 today?" — a question no
household actually asks. Families send a *stream* of monthly needs,
often to unbanked recipients who need cash pickup, through prices
that are tiered by amount and split between a visible fee and a
hidden FX margin. SarfWazn optimises that real problem: provider ×
amount curve × payout/speed constraints × send timing × price
persistence, with an Arabic household sheet a family can follow, and
corridor analytics a regulator or NGO can audit. Yemen corridors are
thin in RPW (Saudi/UAE/US sources) and are treated as a case study,
not a headline.

## The system (not a script)

RPW ingest + snapshot registry with fingerprints · amount-aware
total-cost ranking (adapted SmaRT) · **SARFWAZN** exact DP schedule
optimiser with liquidity price, per-send cap and hard payout/speed/
coverage constraints · EWMA price-persistence forecast · SDG 10.c
corridor analytics · background worker job queue · SQLite store with
audit log (no recipient identity, no payment data, ever) · Arabic RTL
operations console · Python SDK · CLI with Arabic household sheet ·
Docker Compose self-hosting · optional Bearer-token auth · `/health`
and `/metrics`. Core is stdlib-only Python ≥3.10.

## Quickstart

```bash
pip install .
# Plan a year of $200/month, Saudi Arabia -> Yemen, cash pickup, real 2025Q3 snapshot
sarfwazn plan --offers examples/offers_2025q3.csv --corridor SAU-YEM --pickup Cash --arabic
sarfwazn sdg --offers examples/offers_2025q3.csv
sarfwazn gate --baseline examples/ci-gate/baseline.csv --candidate examples/ci-gate/candidate-pass.csv
sarfwazn regret --offers examples/offers_2025q3.csv --corridor ARE-EGY --amount 500
# Serve the API + Arabic console
sarfwazn serve --offers examples/offers_2025q3.csv --port 8766
```

```python
from sarfwazn import Constraints, plan_schedule
from sarfwazn.ingest import dedupe, load_csv

offers = [o for o in dedupe(load_csv("examples/offers_2025q3.csv"))
          if o.corridor == "SAU-YEM"]
total, sends = plan_schedule([200] * 12, offers, lam=0.005,
                             constraints=Constraints(pickup_methods=("Cash",)))
print(total, [(s.send_month, s.amount, s.offer.firm) for s in sends])
```

Full-history evaluation:

```bash
pip install openpyxl   # conversion step only
python3 scripts/fetch_rpw.py --out offers_rpw.csv
python3 scripts/evaluate.py --offers offers_rpw.csv --out docs/evaluation.json
python3 scripts/load_test.py   # ~2,300 plans/s, ~450 API plan POSTs/s locally
```

## Algorithm provenance

| Component | Origin | What changed / evidence |
|---|---|---|
| SmaRT corridor average | World Bank (ready) | Adapted: amount-interpolated total cost + constraint filtering; before/after = fee-only regret 0.914pp, $200-table regret 0.103pp, cash premium 0.450pp |
| EWMA persistence forecast | Ready method | Adapted to provider total-cost series; 3.236% vs 3.316% cheapest-last realised |
| **SARFWAZN** | **Original, from scratch, by Sharif Ahmed Mohammed Musaed AL-MAHMODI** | Joint partition DP over need stream × provider × amount curve × constraints × liquidity price; exact for its objective (brute-force-verified in tests); beats monthly/fixed-batch/fee-only/average baselines above |
| Split-send across providers | Tried, measured, **rejected** | Mean gain 0.000–0.001pp over best single provider (782 cq): extra legs pay extra fixed fees while margins are linear. Kept as `split_send_gain` guardrail |

No claim of world-first, cheapest-now, or guaranteed savings.
Novelty is stated as a documented gap in searched sources
(`docs/prior-art-and-market.md`): consumer cheapest-provider
comparison is solved (Monito, Wise); open, auditable, Arabic-first
*schedule* optimisation under payout constraints with SDG analytics
was not found in the sources searched.

## Who pays, honestly

Diaspora employers/payroll choosing a rail for many workers; NGOs
running cash assistance who must defend rail choice to donors;
consumer-protection and central-bank teams monitoring SDG 10.c.
Model: B2B API/analytics and self-hosted support — **never affiliate
commissions** (they would corrupt the ranking) and never custody of
funds. No customers or revenue are claimed; this is the measured
product and the sales pack in `docs/prior-art-and-market.md`.

## Limits

Quarterly snapshot prices, not live quotes · amount curve is
interpolated/extrapolated from the two measured RPW amounts ($200/
$500) · liquidity price λ is a household judgement, swept not assumed
· RPW corridors are policy-selected, Yemen coverage is thin · no
field pilot yet. Full list: `docs/operations-and-safety.md`.

## Data & attribution

The World Bank, Remittance Prices Worldwide, available at
http://remittanceprices.worldbank.org — CC BY 4.0. The bundled
`examples/offers_2025q3.csv` is one attributed snapshot subset; the
full workbook is fetched, never bundled. SarfWazn is not endorsed by
the World Bank.

## Author & AI disclosure

Designed and built by **Sharif Ahmed Mohammed Musaed AL-MAHMODI**
(Yemen), with AI assistance in research, implementation and
evaluation, disclosed here and in `CITATION.cff`. SARFWAZN is his
named algorithm; `docs/algorithms.md` contains the defence
explanation he can present himself. MIT licence.
