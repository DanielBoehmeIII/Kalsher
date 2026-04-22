from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(slots=True)
class EdgeEstimate:
    p_model: float
    p_market: float
    edge: float
    sigma: float
    zscore: float
    tradeable: bool


def estimate_edge(p_model_samples: np.ndarray, p_market: float, fee_bps: float = 20.0, min_z: float = 1.0) -> EdgeEstimate:
    p_model = float(np.mean(p_model_samples))
    sigma = float(np.std(p_model_samples) + 1e-6)
    edge = p_model - p_market
    fee = fee_bps / 10000.0
    net_edge = abs(edge) - fee
    zscore = edge / sigma
    tradeable = bool(net_edge > 0 and abs(zscore) >= min_z)
    return EdgeEstimate(p_model=p_model, p_market=p_market, edge=edge, sigma=sigma, zscore=zscore, tradeable=tradeable)
