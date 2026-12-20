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
