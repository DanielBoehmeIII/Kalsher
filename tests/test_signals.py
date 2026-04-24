from __future__ import annotations

from evaluation.mispricing import estimate_edge
from execution.signal_engine import generate_signal


def test_signal_generation_uses_edge_thresholds() -> None:
    buy_yes = generate_signal(estimate_edge(p_model=0.65, p_market=0.60))
    buy_no = generate_signal(estimate_edge(p_model=0.55, p_market=0.60))
    hold = generate_signal(estimate_edge(p_model=0.615, p_market=0.60))

    assert buy_yes.action == "BUY_YES"
    assert buy_no.action == "BUY_NO"
    assert hold.action == "HOLD"


def test_signal_generation_handles_missing_live_data() -> None:
    signal = generate_signal(None)
    assert signal.action == "insufficient_data"
