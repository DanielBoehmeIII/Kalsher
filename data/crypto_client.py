from __future__ import annotations

from dataclasses import dataclass

import requests

from data.exceptions import DataUnavailableError


COINGECKO_MARKET_CHART_URL = "https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart"


@dataclass(slots=True)
class CryptoSignals:
    btc_momentum: float
    eth_momentum: float


class CryptoClient:
    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout

    def get_crypto_signals(self) -> CryptoSignals:
        return CryptoSignals(
            btc_momentum=self._fetch_momentum("bitcoin"),
            eth_momentum=self._fetch_momentum("ethereum"),
        )

    def _fetch_momentum(self, coin_id: str) -> float:
        try:
            response = requests.get(
                COINGECKO_MARKET_CHART_URL.format(coin_id=coin_id),
                params={"vs_currency": "usd", "days": 7, "interval": "daily"},
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise DataUnavailableError(f"coingecko_request_failed:{coin_id}:{exc}") from exc

        prices = response.json().get("prices", [])
        if len(prices) < 2:
            raise DataUnavailableError(f"coingecko_insufficient_history:{coin_id}")

        start_price = float(prices[0][1])
        end_price = float(prices[-1][1])
        if start_price == 0.0:
            raise DataUnavailableError(f"coingecko_invalid_base_price:{coin_id}")
        return (end_price - start_price) / start_price
