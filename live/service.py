from __future__ import annotations

import time

from execution.signal_engine import generate_signal
from live.inference import LiveForecaster


def run_loop(iterations: int = 5, sleep_s: float = 0.2) -> None:
    f = LiveForecaster()
    for i in range(iterations):
        out = f.predict("MKT-DEMO", p_market=0.5)
        signal = generate_signal(out.edge)
        print(i, out.p_model, out.edge.edge, signal.action)
        time.sleep(sleep_s)


if __name__ == "__main__":
    run_loop()
