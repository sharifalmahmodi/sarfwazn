# Algorithms: provenance, formulation, defence

## Provenance table (honest source of every algorithm)

| Algorithm | Class | Source / modification |
|---|---|---|
| SmaRT corridor average | Ready, adapted | World Bank definition (mean of 3 cheapest total costs at $200). Adapted to arbitrary amount via each offer's fee curve and to hard payout/speed/coverage constraints. Before/after measured: fee-only regret 0.914pp, $200-table regret at $500 0.103pp, cash premium 0.450pp (787 Arab corridor-quarters, 2023+). |
| Amount fee curve | Ready idea, adapted | Piecewise-linear fee through the two measured RPW points ($200, $500), slope-extrapolated, floored at 0; FX margin carried at both measured amounts since 0.3.0 (interpolated $200–$500, endpoint-clamped outside; docs/margin-curve.json), negative margins preserved. A fixed-fee assumption was rejected because real schedules are tiered. |
| EWMA persistence forecast | Ready, adapted | Exponentially-weighted mean of each provider's total-cost history (alpha 0.35). Realised 3.236% vs 3.316% cheapest-last vs 2.712% oracle (1,933 Arab corridor-quarters, 2019+). Shrinkage-to-mean and volatility penalties measured worse; documented, not shipped as defaults. |
| **SARFWAZN** | **From scratch, original** | See below. Named algorithm by Sharif Ahmed Mohammed Musaed AL-MAHMODI. |
| Split-send allocation | Tried, rejected | Exact DP across providers: mean gain 0.000-0.001pp, max 0.107pp (782 cq). Negative result kept in code as a guardrail so nobody re-sells it. |

## SARFWAZN formulation

**Name:** Schedule-Aware Remittance Frequency Weighting And
Zero-hidden-margin Navigation. No exact collision found in searched
web/GitHub/PyPI sources at build time (Dec 2026); "sarf" (صرف,
currency exchange) + "wazn" (وزن, weighing) is the Arabic root pair.

**Problem.** Needs n_0..n_{T-1}; offers with tiered fee curves and
linear FX margins; hard constraints (pickup, speed, coverage, cap);
liquidity price lambda per USD-month of timing deviation. Partition
the horizon into contiguous batches of at most max_batch months; a
batch is sent at its first month (advance: recipient holds) or last
month (delay: recipient waits), by the cheapest allowed offer at the
batch amount, in that month's price snapshot.

**Objective.** Minimise sum over batches of
`min_o cost_o(amount) + lambda * sum_j need_{i+j} * deviation_j`.

**Algorithm.** Exact dynamic programming on the first uncovered
month: O(T * max_batch * 2 * |offers|). Optimal substructure holds
because batches are contiguous and independent given the partition.
Verified against brute-force enumeration on random instances in
`tests/test_sarfwazn.py`. Edge cases: infeasible constraints/cap
raise instead of silently relaxing; negative margins and zero fees
are first-class; lambda -> large recovers monthly sending,
lambda = 0 recovers pure fee-dilution batching.

**Why ready methods fail here.** Cheapest-today ignores timing and
amount; fixed batching ignores corridor/quarter variation (optimal
batch distribution 39/28/33%); fee-only ranking is blind to the
margin (0.914pp regret); SmaRT monitors a corridor, it does not
schedule a household; split-send is provably worthless under linear
margins + fixed fees, which we measured rather than assumed.

**Ablations (1,775 windows, docs/evaluation.json).** No batching
(monthly cheapest) 2.64%; fixed batch-2 2.10%, batch-3 2.03%;
SARFWAZN lambda sweep 1.35/1.51/1.72/2.00% at 0/0.2/0.5/1.0%/mo;
cash-only SARFWAZN 2.11%; fee-only monthly 3.58%; corridor-average
5.29%. The adaptive partition + provider/amount/constraint choice is
worth ~0.31pp over the best fixed rule at the same lambda.

## Defence explanation (Sharif can present this)

"I measured the obvious idea first — splitting one send across
providers — and it is worth exactly nothing, because margins are
linear and every extra leg pays another fixed fee. The money is in
time and in the hidden margin. SARFWAZN weighs three things together
that comparison sites treat separately: the total cost curve by
amount, the recipient's real constraints, and the household's price
of waiting or holding cash. It is an exact DP, so for the stated
objective there is no better schedule; the only judgement left to
the family is lambda, and I show the whole lambda sweep instead of
hiding it. On 1,775 real 12-month windows it costs 1.72% against
2.64% for monthly cheapest and 5.29% for the average provider."
