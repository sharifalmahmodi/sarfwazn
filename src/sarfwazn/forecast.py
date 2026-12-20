"""Price-persistence forecasting for provider choice.

RPW snapshots are quarterly; a plan made today is executed against
next quarter's prices. Choosing last quarter's cheapest provider is
the naive rule. On Arab corridors (1,933 corridor-quarters, 2019+,
candidates present in both quarters) it realises 3.316% at USD 200
against a 2.712% oracle. An EWMA forecast of each provider's total
cost (half-life ~2 quarters) realises 3.241% -- a measured 0.075pp
improvement, small and stated as such. Shrinking toward the provider
mean and adding a volatility penalty were both measured worse and are
kept only as documented ablations in docs/benchmarks.md.
"""
from __future__ import annotations


def ewma(values, alpha: float = 0.35) -> float:
    if not values:
        raise ValueError("no history")
    out = values[0]
    for v in values[1:]:
        out = alpha * v + (1 - alpha) * out
    return out


def forecast_costs(history: dict, alpha: float = 0.35) -> dict:
    """history: provider key -> [total cost % oldest..newest]."""
    return {k: ewma(v, alpha) for k, v in history.items() if v}


def pick_by_forecast(history: dict, alpha: float = 0.35) -> str:
    forecasts = forecast_costs(history, alpha)
    if not forecasts:
        raise ValueError("no history")
    return min(forecasts, key=forecasts.get)


def pick_cheapest_last(history: dict) -> str:
    latest = {k: v[-1] for k, v in history.items() if v}
    if not latest:
        raise ValueError("no history")
    return min(latest, key=latest.get)
