from __future__ import annotations

import time

from data.crypto_client import CryptoClient
from data.kalshi_client import KalshiClient
from data.macro_client import MacroClient
from live.inference import LiveForecaster


def run_loop(iterations: int = 5, sleep_s: float = 0.2) -> None:
    forecaster = LiveForecaster()
    kalshi_client = KalshiClient()
    macro_client = MacroClient()
    crypto_client = CryptoClient()
    for i in range(iterations):
        markets = kalshi_client.get_active_markets(limit=1)
        macro_signals = macro_client.get_macro_signals()
        crypto_signals = crypto_client.get_crypto_signals()
        out = forecaster.predict(
            market=markets[0],
            macro_signals=macro_signals,
            crypto_signals=crypto_signals,
            macro_status="fred",
            crypto_status="coingecko",
        )
        print(i, out.market_id, out.p_model, out.signal, out.reason)
        time.sleep(sleep_s)


if __name__ == "__main__":
    run_loop()
