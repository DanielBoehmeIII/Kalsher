from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import requests

from data.crypto_client import CryptoClient
from data.kalshi_client import KalshiClient
from data.macro_client import MacroClient


class MockResponse:
    def __init__(self, payload: dict[str, Any], status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"status={self.status_code}")

    def json(self) -> dict[str, Any]:
        return self.payload


def test_kalshi_client_computes_p_market_from_orderbook(monkeypatch) -> None:
    def fake_get(*args, **kwargs):  # type: ignore[no-untyped-def]
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "BTC-TEST",
                        "title": "Will BTC rise?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid_dollars": "0.40",
                        "yes_ask_dollars": "0.44",
                        "volume": "1200",
                    }
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    market = KalshiClient().get_active_markets(limit=1)[0]
    assert round(market.p_market, 4) == 0.42
    assert market.previous_p_market is None
    assert market.rolling_mean_p_market is None
    assert market.rolling_std_p_market is None
    assert market.previous_deviation is None
    assert market.last_snapshot_ts is None


def test_kalshi_client_loads_previous_probability_from_snapshots(monkeypatch, tmp_path: Path) -> None:
    snapshots_path = tmp_path / "snapshots.parquet"
    pd.DataFrame(
        [
            {"market_id": "BTC-TEST", "ts": "2026-04-24T00:00:00Z", "yes_bid": 0.20, "yes_ask": 0.24},
            {"market_id": "BTC-TEST", "ts": "2026-04-24T00:05:00Z", "yes_bid": 0.30, "yes_ask": 0.34},
        ]
    ).to_parquet(snapshots_path, index=False)

    def fake_get(*args, **kwargs):  # type: ignore[no-untyped-def]
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "BTC-TEST",
                        "title": "Will BTC rise?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid_dollars": "0.40",
                        "yes_ask_dollars": "0.44",
                        "volume": "1200",
                    }
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    market = KalshiClient(snapshots_path=str(snapshots_path)).get_active_markets(limit=1)[0]
    assert round(market.previous_p_market or 0.0, 4) == 0.32
    assert round(market.rolling_mean_p_market or 0.0, 4) == 0.27
    assert round(market.rolling_std_p_market or 0.0, 4) == 0.05
    assert round(market.previous_deviation or 0.0, 4) == 0.05
    assert market.last_snapshot_ts is not None


def test_macro_client_computes_trends(monkeypatch) -> None:
    series_payloads = {
        "CPIAUCSL": {"observations": [{"value": "100"}, {"value": "101"}, {"value": "102"}, {"value": "103"}]},
        "FEDFUNDS": {"observations": [{"value": "4.0"}, {"value": "4.1"}, {"value": "4.2"}, {"value": "4.3"}]},
    }

    def fake_get(url, params, timeout):  # type: ignore[no-untyped-def]
        return MockResponse(series_payloads[params["series_id"]])

    monkeypatch.setattr("data.macro_client.requests.get", fake_get)
    signals = MacroClient(api_key="test-key").get_macro_signals()
    assert round(signals.inflation_trend, 4) == 0.03
    assert round(signals.rate_trend, 4) == 0.1


def test_crypto_client_computes_momentum(monkeypatch) -> None:
    payloads = {
        "bitcoin": {"prices": [[0, 100.0], [1, 110.0]]},
        "ethereum": {"prices": [[0, 200.0], [1, 180.0]]},
    }

    def fake_get(url, params, timeout):  # type: ignore[no-untyped-def]
        coin_id = url.split("/coins/")[1].split("/")[0]
        return MockResponse(payloads[coin_id])

    monkeypatch.setattr("data.crypto_client.requests.get", fake_get)
    signals = CryptoClient().get_crypto_signals()
    assert signals.btc_momentum == 0.1
    assert signals.eth_momentum == -0.1
