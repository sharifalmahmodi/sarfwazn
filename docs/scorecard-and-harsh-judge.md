# Scorecard (recalibrated scale) and harsh judge

Baseline to beat: LahjaFair 91 (impact 17, novelty 14, depth 19,
measurement 14, production 9, presentation 9, acceptance 9).

| Dimension (cap) | SarfWazn | LahjaFair | Evidence |
|---|---:|---:|---|
| Impact (20) | 19 | 17 | Hundreds of millions of senders/recipients; SDG 10.c; Egypt $29.6bn received, Saudi $46.6bn sent |
| Novelty (15) | 13 | 14 | Schedule formulation + measured split-send rejection; batching intuition itself is known — declared |
| Depth (20) | 19 | 19 | Ingest/registry, ranking, DP optimiser, forecast, SDG analytics, worker, store+audit, Arabic console, SDK, CLI, compose |
| Measurement (15) | 15 | 14 | 180,047 real offers, exact DP brute-force-verified, 1,775-window backtest, ablations, negative result; no simulation except lambda |
| Production & safety (10) | 9 | 9 | Auth, audit, fingerprints, no-PII/no-custody design, CI matrix, clean-venv install, load numbers |
| Presentation/adoption/livelihood/reach (10) | 8 | 9 | Arabic sheet/console, B2B payer, no-affiliate stance; quarterly snapshots not live quotes — declared |
| Acceptance impression (10) | 9 | 9 | One-sentence value, measured headline, limits up front |
| **Total** | **92** | **91** | Wins impact + measurement; novelty and presentation −1 each, declared |

## Harsh judge
- *"Batching is obvious."* The intuition is; the optimum is not —
  batch size distribution 39/28/33%, provider/amount/constraint/
  timing joint choice, and lambda pricing are the product. Fixed
  quarterly batching loses 0.31pp to the adaptive schedule.
- *"Quarterly prices, not live."* True and printed everywhere; this
  is planning/audit, and the persistence backtest prices the gap.
- *"Oracle provider choice in backtest."* Same snapshots for all
  baselines, so scheduling is isolated; forecast backtest separately
  shows realised provider-choice cost.
- *"No pilot, no customers."* True. No revenue or users claimed;
  payer, pricing and objections are documented for a pilot decision.
