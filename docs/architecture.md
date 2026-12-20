# Architecture

Layers (stdlib-only core, Python >=3.10):

- `domain.py` — Offer (fee curve + margin), Constraints, Need, Send.
- `curve.py` — adapted SmaRT: amount-aware total-cost ranking,
  constraint filtering, regret report.
- `sarfwazn.py` — SARFWAZN exact DP scheduler + baselines +
  split-send guardrail.
- `forecast.py` — EWMA price-persistence provider choice.
- `analytics.py` — SDG 10.c corridor reports and savings estimates.
- `ingest.py` — RPW row conversion, CSV/JSON snapshots, dedupe.
- `store.py` — SQLite snapshots/offers/jobs/audit; snapshot
  fingerprints; no recipient identity or payment data anywhere.
- `worker.py` — job queue execution (plan/corridors/sdg/regret/savings).
- `server.py` — HTTP API + Arabic RTL console, optional Bearer token,
  /health, /metrics.
- `client.py` — Python SDK. `cli.py` — plan/corridors/sdg/regret/
  ingest/serve, Arabic household sheet via `report.py`.

Data flow: fetch RPW -> snapshot registry -> plan/analytics jobs ->
Arabic sheet / API JSON / SDG report. Deployment: `docker compose up`
(single service, SQLite volume); migration = new snapshot ingest,
rollback = point at previous snapshot id (snapshots are immutable).
