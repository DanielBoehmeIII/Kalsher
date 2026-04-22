from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any


class MarketCategory(str, Enum):
    WEATHER = "weather"
    MACRO = "macro"
    NEWS = "news"
    GENERIC = "generic"


@dataclass(slots=True)
class MarketSnapshot:
    market_id: str
    ts: datetime
    yes_bid: float
    yes_ask: float
    no_bid: float
    no_ask: float
    volume: float
    depth_yes: float
    depth_no: float
    open_interest: float | None = None

    @property
    def mid_probability(self) -> float:
        return max(0.0, min(1.0, (self.yes_bid + self.yes_ask) / 2.0))


@dataclass(slots=True)
class MarketMeta:
    market_id: str
    event_id: str
    category: MarketCategory
    listed_at: datetime
    expires_at: datetime
    resolves_at: datetime
    strike_description: str


@dataclass(slots=True)
class ExternalObservation:
    source: str
    category: MarketCategory
    observed_at: datetime
    available_at: datetime
    payload: dict[str, Any]
