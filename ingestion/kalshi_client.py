from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

import random

from data_models.schemas import MarketSnapshot


@dataclass(slots=True)
class KalshiClient:
    """Stub client for local research/dev.

    Replace `stream_snapshots` with authenticated API/WebSocket adapters.
    """

    seed: int = 7

    def stream_snapshots(self, market_id: str, n: int = 100) -> Iterable[MarketSnapshot]:
        rng = random.Random(self.seed)
        p = 0.5
        for i in range(n):
            p = max(0.01, min(0.99, p + rng.uniform(-0.02, 0.02)))
            spread = 0.02 + rng.uniform(0.0, 0.03)
            ts = datetime.now(timezone.utc)
            yield MarketSnapshot(
                market_id=market_id,
                ts=ts,
                yes_bid=max(0.0, p - spread / 2),
                yes_ask=min(1.0, p + spread / 2),
                no_bid=max(0.0, 1 - (p + spread / 2)),
                no_ask=min(1.0, 1 - (p - spread / 2)),
                volume=max(1.0, 100 + rng.gauss(0, 10)),
                depth_yes=max(1.0, 60 + rng.gauss(0, 8)),
                depth_no=max(1.0, 55 + rng.gauss(0, 8)),
                open_interest=max(1.0, 200 + rng.gauss(0, 20)),
            )
            _ = i
