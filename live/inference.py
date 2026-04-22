from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from evaluation.mispricing import EdgeEstimate, estimate_edge


@dataclass(slots=True)
class InferenceOutput:
    market_id: str
    p_market: float
    p_model: float
    edge: EdgeEstimate


class LiveForecaster:
    def predict(self, market_id: str, p_market: float) -> InferenceOutput:
        samples = np.clip(np.random.normal(loc=p_market + 0.01, scale=0.03, size=100), 0, 1)
        edge = estimate_edge(samples, p_market)
        return InferenceOutput(market_id=market_id, p_market=p_market, p_model=edge.p_model, edge=edge)
