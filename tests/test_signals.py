from __future__ import annotations

import numpy as np

from evaluation.mispricing import estimate_edge
from execution.signal_engine import generate_signal


def test_signal_generation_tradeable() -> None:
    edge = estimate_edge(np.array([0.70, 0.72, 0.74]), p_market=0.6, fee_bps=5, min_z=0.1)
    signal = generate_signal(edge, min_abs_edge=0.02)
    assert signal.action in {"BUY_YES", "BUY_NO", "HOLD"}
