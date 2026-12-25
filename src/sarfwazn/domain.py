"""Core domain: remittance offers and their amount-dependent total cost.

An offer is one provider product on one corridor in one price snapshot
(World Bank Remittance Prices Worldwide measures the cost of sending
USD 200 and USD 500, split into an explicit fee and an FX margin).
SarfWazn never holds or transmits money: it is a planning, audit and
analytics system over published prices.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

ARAB_COUNTRIES = {
    "DZA", "BHR", "COM", "DJI", "EGY", "IRQ", "JOR", "KWT", "LBN", "LBY",
    "MRT", "MAR", "OMN", "PSE", "QAT", "SAU", "SOM", "SDN", "SYR", "TUN",
    "ARE", "YEM",
}

SPEED_DAYS = {
    "less than one hour": 0.04,
    "same day": 0.5,
    "next day": 1.0,
    "2 days": 2.0,
    "3-5 days": 4.0,
    "6 days or more": 7.0,
}


@dataclass(frozen=True)
class Offer:
    """One provider product on one corridor in one snapshot.

    fee200 / fee500 are the explicit fee in USD at the two measured
    amounts; margin / margin500 are the FX margin as a fraction of
    the amount sent at USD 200 / USD 500 (either can be negative when
    a provider prices inside the interbank rate, which RPW does
    record). margin500=None means "not measured separately" and falls
    back to margin at every amount -- exactly the pre-0.3.0 model.
    total_pct_200 / total_pct_500 are kept for auditing against the
    published figures.
    """

    period: str
    source_code: str
    source_name: str
    dest_code: str
    dest_name: str
    firm: str
    firm_type: str = ""
    pickup_method: str = "Cash"
    payment_instrument: str = ""
    speed: str = ""
    coverage: str = ""
    fee200: float = 0.0
    fee500: float = 0.0
    margin: float = 0.0
    total_pct_200: float = 0.0
    total_pct_500: float = 0.0
    margin500: float | None = None

    @property
    def corridor(self) -> str:
        return f"{self.source_code}-{self.dest_code}"

    @property
    def key(self) -> str:
        return f"{self.firm}|{self.pickup_method}|{self.payment_instrument}"

    @property
    def speed_days(self) -> float:
        return SPEED_DAYS.get(self.speed.strip().lower(), 3.0)

    @property
    def is_arab_corridor(self) -> bool:
        return self.source_code in ARAB_COUNTRIES or self.dest_code in ARAB_COUNTRIES

    def fee(self, amount: float) -> float:
        """Explicit fee at an arbitrary amount.

        Piecewise-linear through the two measured points (200, fee200)
        and (500, fee500), slope-extrapolated outside, floored at zero.
        This is the adapted amount curve: a fixed-fee assumption would
        overstate small sends and understate large ones, because real
        fee schedules are tiered.
        """
        if amount <= 0:
            raise ValueError("amount must be positive")
        slope = (self.fee500 - self.fee200) / 300.0
        return max(self.fee200 + slope * (amount - 200.0), 0.0)

    def margin_at(self, amount: float) -> float:
        """FX margin fraction at an arbitrary amount (0.3.0).

        RPW measures the margin at both USD 200 and USD 500, and the
        two differ for many providers; pre-0.3.0 SarfWazn kept only
        the 200 margin, so modelled cost at the *measured* 500 point
        generally missed the published total. Now: linear
        interpolation between (200, margin) and (500, margin500),
        endpoint-clamped outside [200, 500]. Clamping, not slope
        extrapolation, because an unmeasured margin must not be
        invented beyond the measured range -- the fee curve keeps its
        documented slope extrapolation (a fee schedule's slope is
        structural), but a margin is a pricing choice that can step
        at tiers we cannot see. margin500=None (old files, unmeasured)
        returns margin everywhere: byte-identical to 0.2.0.
        """
        if self.margin500 is None or amount <= 200.0:
            return self.margin
        if amount >= 500.0:
            return self.margin500
        t = (amount - 200.0) / 300.0
        return self.margin + t * (self.margin500 - self.margin)

    def cost(self, amount: float) -> float:
        """Total cost in USD: explicit fee + FX margin on the amount."""
        return self.fee(amount) + self.margin_at(amount) * amount

    def cost_pct(self, amount: float) -> float:
        return 100.0 * self.cost(amount) / amount

    def fee_pct(self, amount: float) -> float:
        return 100.0 * self.fee(amount) / amount

    def to_dict(self) -> dict:
        return {
            "period": self.period, "corridor": self.corridor,
            "source": self.source_name, "dest": self.dest_name,
            "firm": self.firm, "firm_type": self.firm_type,
            "pickup_method": self.pickup_method, "speed": self.speed,
            "fee200": round(self.fee200, 4), "fee500": round(self.fee500, 4),
            "margin_pct": round(100 * self.margin, 4),
            "margin500_pct": (None if self.margin500 is None
                              else round(100 * self.margin500, 4)),
            "total_pct_200": round(self.total_pct_200, 4),
            "total_pct_500": round(self.total_pct_500, 4),
        }


@dataclass
class Constraints:
    """Hard constraints a real recipient imposes on the choice."""

    pickup_methods: tuple = ()          # e.g. ("Cash",) for unbanked recipients
    max_speed_days: float = math.inf
    firm_types: tuple = ()              # e.g. exclude ("Bank",)
    exclude_firms: tuple = ()
    min_coverage: str = ""              # "High" requires high receiving coverage

    def allows(self, offer: Offer) -> bool:
        if self.pickup_methods and offer.pickup_method not in self.pickup_methods:
            return False
        if offer.speed_days > self.max_speed_days:
            return False
        if self.firm_types and offer.firm_type not in self.firm_types:
            return False
        if offer.firm in self.exclude_firms:
            return False
        if self.min_coverage.strip().lower() == "high" and offer.coverage.strip().lower() != "high":
            return False
        return True

    def describe(self) -> str:
        parts = []
        if self.pickup_methods:
            parts.append("pickup=" + "/".join(self.pickup_methods))
        if self.max_speed_days != math.inf:
            parts.append(f"speed<={self.max_speed_days:g}d")
        if self.firm_types:
            parts.append("types=" + "/".join(self.firm_types))
        if self.min_coverage:
            parts.append(f"coverage>={self.min_coverage}")
        return ", ".join(parts) or "unconstrained"


@dataclass
class Need:
    """One month of household need in a send schedule."""

    month: int
    amount: float


@dataclass
class Send:
    """One planned send inside a SARFWAZN schedule."""

    send_month: int
    covers_months: tuple
    amount: float
    offer: Offer
    cost: float
    liquidity_penalty: float
    timing: str  # "advance" (recipient holds) or "delay" (recipient waits)

    @property
    def total(self) -> float:
        return self.cost + self.liquidity_penalty

    def to_dict(self) -> dict:
        return {
            "send_month": self.send_month,
            "covers_months": list(self.covers_months),
            "amount": round(self.amount, 2),
            "firm": self.offer.firm,
            "pickup_method": self.offer.pickup_method,
            "speed": self.offer.speed,
            "cost": round(self.cost, 2),
            "cost_pct": round(100 * self.cost / self.amount, 3),
            "liquidity_penalty": round(self.liquidity_penalty, 2),
            "timing": self.timing,
        }
