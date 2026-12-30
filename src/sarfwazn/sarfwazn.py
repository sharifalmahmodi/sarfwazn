"""SARFWAZN -- Schedule-Aware Remittance Frequency Weighting And
Zero-hidden-margin Navigation.

Original algorithm by Sharif Ahmed Mohammed Musaed AL-MAHMODI
(AI-assisted development disclosed in README/CITATION.cff).

The problem it solves, stated precisely
----------------------------------------
A migrant household does not send "USD 200" once; it sends a *stream*
of monthly needs (rent, food, school fees) through a corridor whose
provider prices are tiered in amount, split between an explicit fee
and a hidden FX margin, constrained by how the recipient can actually
collect (cash pickup for the unbanked, speed for emergencies), and
re-priced every quarter. Existing comparison tools answer a different
question -- "who is cheapest for USD 200 today?" -- and the first
design tried here, splitting one send across providers, was measured
and *rejected*: with linear-in-amount margins and tiered fees, split
gain over the best single provider averages 0.000-0.001pp across 782 Arab
corridor-quarters tested (2023+; max 0.107pp), because every extra leg pays another
fixed fee. The real, measured lever is *time*: batching k months of
need into one larger send dilutes the fixed fee (cheapest total cost
on Arab corridors averages 2.65% at USD 200, 1.89% at USD 400, 1.71%
at USD 500), at the price of the recipient holding cash early or
waiting late. SARFWAZN optimises that trade-off jointly with provider,
amount curve, payout constraints and price persistence.

Formulation
-----------
Needs n_0..n_{T-1} (USD per month). A plan partitions the horizon
into batches; a batch covering months i..i+k-1 (k <= max_batch) is
sent either at month i ("advance": month i+j's money is held j months)
or at month i+k-1 ("delay": month i+j's money arrives k-1-j months
late). Objective, minimised exactly by dynamic programming:

    sum over batches [ min over allowed offers o of cost_o(amount)
                       + lambda * sum_j need_{i+j} * deviation_j ]

where cost_o(x) = fee_o(x) + margin_o * x with fee_o the tiered
piecewise-linear curve through the two measured RPW points, and
lambda is the household's liquidity price (USD per USD-month of
timing deviation: holding risk, inflation, or waiting cost). Offers
are taken from the price snapshot of the send month when a quarterly
panel is supplied, or from a single snapshot for planning. An optional
per-send cap and hard Constraints (pickup, speed, coverage) apply
inside the inner minimisation, so an infeasible cheap offer can never
win. Complexity O(T * max_batch * 2 * |offers|); T=12, max_batch=3 is
microseconds-to-milliseconds. The DP is exact for the stated
objective: batches are contiguous and independent given the partition
(optimal substructure on the first uncovered month).

Why the ready methods are not enough
------------------------------------
Cheapest-today ignores batching and the amount curve. Fixed batching
("always send quarterly") ignores that the gain varies by corridor
and quarter -- in the 1,775-window backtest the optimal batch is
1 month 39% of the time, 2 months 28%, 3 months 33% at lambda=0.5%/mo.
Fee-only ranking loses 0.914pp to the hidden margin. SmaRT monitors;
it does not schedule. SARFWAZN's measured edge (docs/benchmarks.md):
1.72% total cost+liquidity vs 2.64% monthly cheapest, 2.03% fixed
quarterly batching, 5.29% corridor-average provider, on 1,775
rolling 12-month Arab-corridor windows, 2019-2025 real RPW prices.
"""
from __future__ import annotations

from .curve import filter_offers
from .domain import Constraints, Offer, Send
from .request import (MAX_BATCH_MONTHS, MAX_SPLIT_UNITS,
                      RequestContractError, finite_number, parse_needs,
                      whole_number)

INF = float("inf")


def _best_offer(offers, amount, constraints, cap):
    if cap is not None and amount > cap:
        return None
    allowed = filter_offers(offers, constraints)
    if not allowed:
        return None
    return min(allowed, key=lambda o: o.cost(amount))


def plan_schedule(needs, offers_by_month, lam: float = 0.005,
                  max_batch: int = 3, constraints: Constraints | None = None,
                  cap: float | None = None):
    """Exact SARFWAZN schedule.

    needs: list of monthly USD amounts (index = month).
    offers_by_month: dict month -> list[Offer] price snapshot, or a
        single list[Offer] reused for every month.
    lam: liquidity price per USD-month of timing deviation.
    Returns (total_objective, [Send, ...]).
    """
    # 0.4.0 request contract: a negative lambda would flip the sign of
    # the liquidity penalty and report a negative total cost; NaN needs
    # used to pass `n <= 0` (comparisons are False) and poison the DP.
    needs = parse_needs(needs)
    lam = finite_number("lam", lam, minimum=0.0)
    # 0.9.0: horizon (parse_needs) and batch window are capped
    # before the DP allocates; see request.py resource envelope.
    max_batch = whole_number("max_batch", max_batch, minimum=1,
                             maximum=MAX_BATCH_MONTHS)
    if cap is not None:
        cap = finite_number("cap", cap, minimum=0.0, exclusive_minimum=True)
    T = len(needs)

    def offers_at(month):
        if isinstance(offers_by_month, dict):
            # nearest available snapshot at or before the month
            keys = [m for m in offers_by_month if m <= month]
            if not keys:
                keys = [min(offers_by_month)]
            return offers_by_month[max(keys)]
        return offers_by_month

    dp = [INF] * (T + 1)
    dp[0] = 0.0
    back = [None] * (T + 1)
    for i in range(T):
        if dp[i] == INF:
            continue
        amount = 0.0
        for k in range(1, max_batch + 1):
            if i + k > T:
                break
            amount += needs[i + k - 1]
            deviation = sum(needs[i + j] * j for j in range(k))  # advance
            deviation_delay = sum(needs[i + j] * (k - 1 - j) for j in range(k))
            for send_month, dev, timing in (
                    (i, deviation, "advance"),
                    (i + k - 1, deviation_delay, "delay")):
                if k == 1 and timing == "delay":
                    continue
                offer = _best_offer(offers_at(send_month), amount, constraints, cap)
                if offer is None:
                    continue
                penalty = lam * dev
                value = dp[i] + offer.cost(amount) + penalty
                if value < dp[i + k] - 1e-9:
                    dp[i + k] = value
                    back[i + k] = (i, Send(
                        send_month=send_month,
                        covers_months=tuple(range(i, i + k)),
                        amount=amount, offer=offer,
                        cost=offer.cost(amount),
                        liquidity_penalty=penalty, timing=timing))
    if dp[T] == INF:
        raise ValueError("no feasible schedule under the given constraints/cap")
    sends = []
    j = T
    while j > 0:
        i, send = back[j]
        sends.append(send)
        j = i
    return dp[T], list(reversed(sends))


def monthly_baseline(needs, offers_by_month, constraints=None):
    """Send every month separately, cheapest amount-aware provider."""
    return plan_schedule(needs, offers_by_month, lam=0.0, max_batch=1,
                         constraints=constraints)


def fixed_batch_baseline(needs, offers_by_month, batch: int = 3,
                         lam: float = 0.005, constraints=None):
    """Always batch exactly `batch` months (last batch may be shorter)."""
    needs = parse_needs(needs)
    batch = whole_number("batch", batch, minimum=1)
    lam = finite_number("lam", lam, minimum=0.0)
    sends, total = [], 0.0
    i = 0
    while i < len(needs):
        chunk = needs[i:i + batch]
        amount = sum(chunk)
        offers = (offers_by_month[i] if isinstance(offers_by_month, dict)
                  else offers_by_month)
        offer = _best_offer(offers, amount, constraints, None)
        if offer is None:
            raise ValueError("no feasible offer")
        penalty = lam * sum(chunk[j] * j for j in range(len(chunk)))
        send = Send(i, tuple(range(i, i + len(chunk))), amount, offer,
                    offer.cost(amount), penalty, "advance")
        sends.append(send)
        total += send.total
        i += batch
    return total, sends


def split_send_gain(offers, amount: float, step: float = 50.0,
                    min_chunk: float = 100.0) -> float:
    """Measured negative result, kept as a guardrail.

    Exact DP for splitting one send across providers. On real RPW
    prices the gain over the best single provider is 0.000pp (every
    extra leg pays another fixed fee while margins are linear), which
    is why SARFWAZN optimises over time instead of across providers.
    Returns gain in percentage points of `amount` (>= 0 by construction).
    """
    amount = finite_number("amount", amount, minimum=0.0,
                           exclusive_minimum=True)
    step = finite_number("step", step, minimum=0.0, exclusive_minimum=True)
    min_chunk = finite_number("min_chunk", min_chunk, minimum=0.0,
                              exclusive_minimum=True)
    if not offers:
        raise RequestContractError("offers", "must be non-empty")
    units = int(round(amount / step))
    if units > MAX_SPLIT_UNITS:
        # 0.9.0: refuse before allocating the DP grid; the grid is
        # quadratic in units per offer (0.8.0: units=500, 0.259s).
        raise RequestContractError(
            "step", f"amount/step grid is {units} units; limit is "
                    f"{MAX_SPLIT_UNITS} units (resource envelope) -- "
                    "increase step or reduce amount")
    minu = int(round(min_chunk / step))
    dp = [INF] * (units + 1)
    dp[0] = 0.0
    for offer in offers:
        ndp = dp[:]
        for u in range(units + 1):
            if dp[u] == INF:
                continue
            for c in range(minu, units - u + 1):
                v = dp[u] + offer.cost(c * step)
                if v < ndp[u + c]:
                    ndp[u + c] = v
        dp = ndp
    single = min(o.cost(amount) for o in offers)
    return max(0.0, (single - dp[units]) / amount * 100.0)
