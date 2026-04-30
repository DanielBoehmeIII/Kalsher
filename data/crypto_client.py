from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import time

import requests

from data.exceptions import DataUnavailableError


COINGECKO_MARKET_CHART_URL = "https://api.coingecko.com/api/v3/coins/{coin_id}/market_chart"


@dataclass(slots=True)
class CryptoSignals:
    btc_momentum: float
    eth_momentum: float
    btc_price: float | None = None
    eth_price: float | None = None
    btc_change_24h: float | None = None
    eth_change_24h: float | None = None
    status: str = "live"
    freshness: str | None = None


class CryptoClient:
    def __init__(self, timeout: float = 10.0, cache_ttl_s: float = 60.0) -> None:
        self.timeout = timeout
        self.cache_ttl_s = cache_ttl_s
        self._cached_signals: CryptoSignals | None = None
        self._cached_at: float | None = None

    def get_crypto_signals(self) -> CryptoSignals:
        now = time.monotonic()
        if (
            self._cached_signals is not None
            and self._cached_at is not None
            and now - self._cached_at < self.cache_ttl_s
        ):
            return self._cached_signals

        btc_price, btc_24h, btc_7d = self._fetch_market("bitcoin")
        eth_price, eth_24h, eth_7d = self._fetch_market("ethereum")
        signals = CryptoSignals(
            btc_momentum=btc_7d,
            eth_momentum=eth_7d,
            btc_price=btc_price,
            eth_price=eth_price,
            btc_change_24h=btc_24h,
            eth_change_24h=eth_24h,
            freshness=datetime.now(timezone.utc).isoformat(),
        )
        self._cached_signals = signals
        self._cached_at = now
        return signals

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

    def _fetch_market(self, coin_id: str) -> tuple[float | None, float | None, float]:
        try:
            response = requests.get(
                "https://api.coingecko.com/api/v3/coins/markets",
                params={
                    "vs_currency": "usd",
                    "ids": coin_id,
                    "price_change_percentage": "24h,7d",
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return None, None, self._fetch_momentum(coin_id)
        if not isinstance(payload, list) or not payload:
            return None, None, self._fetch_momentum(coin_id)
        row = payload[0]
        if not isinstance(row, dict):
            return None, None, self._fetch_momentum(coin_id)
        price = _float(row.get("current_price"))
        change_24h = _float(row.get("price_change_percentage_24h_in_currency") or row.get("price_change_percentage_24h"))
        change_7d = _float(row.get("price_change_percentage_7d_in_currency"))
        momentum = float(change_7d) / 100.0 if change_7d is not None else self._fetch_momentum(coin_id)
        return price, None if change_24h is None else float(change_24h) / 100.0, momentum


def _float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
