from __future__ import annotations

from dataclasses import dataclass

from evaluation.mispricing import EdgeEstimate


@dataclass(slots=True)
class Signal:
    action: str
    confidence: float
    reason: str


def generate_signal(edge: EdgeEstimate | None) -> Signal:
    if edge is None:
        return Signal(action="insufficient_data", confidence=0.0, reason="Missing required live data")
    if edge.edge > 0.02:
        return Signal(action="BUY_YES", confidence=min(0.99, abs(edge.edge) / 0.1), reason="Edge above threshold")
    if edge.edge < -0.02:
        return Signal(action="BUY_NO", confidence=min(0.99, abs(edge.edge) / 0.1), reason="Edge below threshold")
    return Signal(action="HOLD", confidence=max(0.0, 1.0 - abs(edge.edge) / 0.02), reason="Edge below threshold")
