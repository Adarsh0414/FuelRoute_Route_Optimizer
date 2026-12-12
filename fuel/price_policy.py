"""Deterministic rule for turning several listed prices into one price per station.

The CSV has no timestamp, so we cannot tell which of a station's prices is the newest.
We therefore apply an explicit, documented policy and keep every source row for provenance.

* ``min``    - lowest listed price. Optimistic ("lowest listed record"); the default because the
               assessment is cost-focused.
* ``median`` - median listed price. A more neutral alternative.

We never silently average prices.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from statistics import median

from .constants import PRICE_POLICIES, PRICE_POLICY_MEDIAN, PRICE_POLICY_MIN, PRICE_QUANTUM

POLICY_DESCRIPTIONS = {
    PRICE_POLICY_MIN: "minimum listed price per physical station (lowest listed record; "
    "no price timestamp is available)",
    PRICE_POLICY_MEDIAN: "median listed price per physical station (no price timestamp is "
    "available)",
}


def validate_policy(policy: str) -> str:
    if policy not in PRICE_POLICIES:
        raise ValueError(
            f"Unknown price policy {policy!r}. Choose one of: {', '.join(PRICE_POLICIES)}"
        )
    return policy


def select_price(prices: Sequence[Decimal], policy: str = PRICE_POLICY_MIN) -> Decimal:
    """Return the single price chosen for a station under ``policy`` (8 decimal places)."""
    validate_policy(policy)
    if not prices:
        raise ValueError("Cannot select a price from an empty list")
    if policy == PRICE_POLICY_MIN:
        chosen = min(prices)
    else:
        chosen = median(sorted(prices))
    return Decimal(chosen).quantize(PRICE_QUANTUM)
