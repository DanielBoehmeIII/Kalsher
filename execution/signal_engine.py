from __future__ import annotations

from dataclasses import dataclass

from evaluation.mispricing import EdgeEstimate


@dataclass(slots=True)
class Signal:
    action: str
    confidence: float
    reason: str


def generate_signal(edge: EdgeEstimate, min_abs_edge: float = 0.02) -> Signal:
    if not edge.tradeable or abs(edge.edge) < min_abs_edge:
        return Signal(action="HOLD", confidence=max(0.0, 1 - abs(edge.zscore)), reason="Edge/uncertainty filter")
    action = "BUY_YES" if edge.edge > 0 else "BUY_NO"
    confidence = min(0.99, abs(edge.zscore) / 3)
    return Signal(action=action, confidence=confidence, reason="Tradeable mispricing")
