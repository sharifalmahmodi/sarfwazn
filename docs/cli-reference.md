# CLI reference

- `sarfwazn plan --offers CSV --corridor SAU-YEM [--monthly 200]
  [--months 12] [--lam 0.005] [--max-batch 3] [--cap USD]
  [--pickup Cash] [--max-speed-days 1] [--arabic]`
- `sarfwazn corridors --offers CSV [--amount 200]` — SDG corridor table (JSON)
- `sarfwazn sdg --offers CSV [--amount 200]` — SDG 10.c summary (JSON)
- `sarfwazn regret --offers CSV --corridor ARE-EGY [--amount 500]`
- `sarfwazn ingest --offers CSV --name NAME [--db sarfwazn.db]`
- `sarfwazn serve [--db sarfwazn.db] [--offers CSV] [--host --port]`
  API: GET / /health /metrics /api/snapshots /api/jobs;
  POST /api/plan /api/corridors /api/sdg /api/regret /api/savings.
  Optional Bearer token via SARFWAZN_TOKEN.

Request contract (0.4.0): absent fields keep defaults; present-but-invalid
fields are refused by field name -- CLI exit 3, HTTP 400 with `field`,
worker job failed by name. Unknown/typo keys are refused, never ignored.
`--max-speed-days 0` means only instant products (honestly infeasible if
none qualify); `--lam` must be >= 0; amounts/months must be positive.
