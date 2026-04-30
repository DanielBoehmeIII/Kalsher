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
    confidence = min(abs(edge.edge) / 0.1, 1.0)
    if not edge.tradeable:
        return Signal(action="HOLD", confidence=confidence, reason="Edge below cost-adjusted threshold")
    if edge.edge > 0.0:
        return Signal(action="BUY_YES", confidence=confidence, reason="Cost-adjusted edge above threshold")
    return Signal(action="BUY_NO", confidence=confidence, reason="Cost-adjusted edge below threshold")
