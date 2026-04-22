from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import random

from data_models.schemas import ExternalObservation, MarketCategory


@dataclass(slots=True)
class ExternalConnector:
    source: str
    category: MarketCategory
    seed: int = 13

    def latest(self) -> ExternalObservation:
        rng = random.Random(self.seed)
        now = datetime.now(timezone.utc)
        payload = {
            "forecast_prob": max(0.01, min(0.99, 0.5 + rng.uniform(-0.2, 0.2))),
            "dispersion": abs(rng.gauss(0.08, 0.03)),
            "sentiment": rng.uniform(-1, 1),
        }
        return ExternalObservation(
            source=self.source,
            category=self.category,
            observed_at=now - timedelta(minutes=2),
            available_at=now - timedelta(minutes=1),
            payload=payload,
        )
