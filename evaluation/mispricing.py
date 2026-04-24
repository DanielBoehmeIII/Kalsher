from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class EdgeEstimate:
    p_model: float
    p_market: float
    edge: float
    sigma: float
    zscore: float
    tradeable: bool
    signal: str


def estimate_edge(p_model: float, p_market: float) -> EdgeEstimate:
    edge = p_model - p_market
    tradeable = bool(abs(edge) > 0.02)
    if edge > 0.02:
        signal = "BUY_YES"
    elif edge < -0.02:
        signal = "BUY_NO"
    else:
        signal = "HOLD"
    return EdgeEstimate(
        p_model=p_model,
        p_market=p_market,
        edge=edge,
        sigma=0.0,
        zscore=0.0,
        tradeable=tradeable,
        signal=signal,
    )
