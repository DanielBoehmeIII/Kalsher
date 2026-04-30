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


def test_kalshi_client_computes_p_market_from_orderbook(monkeypatch, tmp_path: Path) -> None:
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
    market = KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")).get_active_markets(limit=1)[0]
    assert round(market.p_market, 4) == 0.42
    assert market.previous_p_market is None
    assert market.rolling_mean_p_market is None
    assert market.rolling_std_p_market is None
    assert market.previous_deviation is None
    assert market.last_snapshot_ts is None
    assert market.prior_snapshot_count == 0


def test_kalshi_client_prefers_price_fields_in_required_order() -> None:
    assert KalshiClient._compute_p_market(yes_bid=0.40, yes_ask=0.44, last_price=0.47)[0] == 0.47
    assert round(KalshiClient._compute_p_market(yes_bid=0.40, yes_ask=0.44, last_price=None)[0] or 0.0, 4) == 0.42
    ask_quote = KalshiClient._compute_p_market(yes_bid=None, yes_ask=0.44, last_price=None)
    bid_quote = KalshiClient._compute_p_market(yes_bid=0.40, yes_ask=None, last_price=None)
    assert ask_quote[0] == 0.44
    assert ask_quote[2] == "single_sided_yes_ask"
    assert ask_quote[4] == "low"
    assert bid_quote[0] == 0.40
    assert bid_quote[2] == "single_sided_yes_bid"


def test_kalshi_client_normalizes_price_units() -> None:
    assert KalshiClient._normalize_price(1) == 0.01
    assert KalshiClient._normalize_price(50) == 0.50
    assert KalshiClient._normalize_price(99) == 0.99
    assert KalshiClient._normalize_price(0.52) == 0.52
    assert KalshiClient._normalize_price("0.52", dollars=True) == 0.52


def test_kalshi_client_rejects_junk_wide_quote_without_last_price() -> None:
    assert KalshiClient._compute_p_market(yes_bid=0.0, yes_ask=1.0, last_price=None)[0] is None
    assert KalshiClient._compute_p_market(yes_bid=0.0, yes_ask=1.0, last_price=0.37)[0] == 0.37
    assert KalshiClient._is_junk_wide_quote(0.0, 1.0) is True


def test_kalshi_client_deprioritizes_junk_quotes(monkeypatch, tmp_path: Path) -> None:
    def fake_get(*args, **kwargs):  # type: ignore[no-untyped-def]
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "JUNK-TEST",
                        "title": "Will junk dominate?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid": 0,
                        "yes_ask": 100,
                        "volume": "999999",
                    },
                    {
                        "ticker": "REAL-TEST",
                        "title": "Will real quote rank first?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid_dollars": "0.31",
                        "yes_ask_dollars": "0.35",
                        "volume": "10",
                    },
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    markets = KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")).get_active_markets(limit=2)
    assert markets[0].market_id == "REAL-TEST"
    assert markets[0].quote_status == "usable"
    assert markets[1].market_id == "JUNK-TEST"
    assert markets[1].p_market is None
    assert markets[1].quote_status == "insufficient_data"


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


def test_kalshi_client_matches_history_by_market_id_when_ticker_missing(monkeypatch, tmp_path: Path) -> None:
    snapshots_path = tmp_path / "snapshots.parquet"
    pd.DataFrame(
        [
            {"market_id": "MARKET-ID-TEST", "ts": "2026-04-24T00:00:00Z", "p_market": 0.41},
        ]
    ).to_parquet(snapshots_path, index=False)

    def fake_get(*args, **kwargs):  # type: ignore[no-untyped-def]
        return MockResponse(
            {
                "markets": [
                    {
                        "market_id": "MARKET-ID-TEST",
                        "title": "Will identifier history match?",
                        "market_type": "binary",
                        "status": "open",
                        "last_price": 44,
                        "volume": "1200",
                    }
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    market = KalshiClient(snapshots_path=str(snapshots_path)).get_active_markets(limit=1)[0]
    assert market.market_id == "MARKET-ID-TEST"
    assert market.p_market == 0.44
    assert market.previous_p_market == 0.41


def test_kalshi_client_paginates_markets(monkeypatch, tmp_path: Path) -> None:
    calls: list[dict[str, Any]] = []

    def fake_get(url, params, timeout):  # type: ignore[no-untyped-def]
        calls.append(dict(params))
        if len(calls) == 1:
            return MockResponse(
                {
                    "markets": [
                        {
                            "ticker": "PAGE-ONE",
                            "title": "Will first page load?",
                            "status": "open",
                            "yes_bid": 40,
                            "yes_ask": 44,
                            "volume": "1200",
                        }
                    ],
                    "cursor": "next-page",
                }
            )
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "PAGE-TWO",
                        "title": "Will second page load?",
                        "status": "open",
                        "yes_bid": 50,
                        "yes_ask": 54,
                        "volume": "1200",
                    }
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    client = KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet"))
    markets = client.get_active_markets(limit=2, max_pages=3)

    assert {market.market_id for market in markets} == {"PAGE-ONE", "PAGE-TWO"}
    assert calls[1]["cursor"] == "next-page"
    assert client.last_diagnostics["pages_fetched"] == 2
    assert client.last_diagnostics["markets_fetched"] == 2


def test_kalshi_client_marks_closed_markets_unrankable(monkeypatch, tmp_path: Path) -> None:
    def fake_get(*args, **kwargs):  # type: ignore[no-untyped-def]
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "CLOSED-TEST",
                        "title": "Will closed market rank?",
                        "status": "closed",
                        "yes_bid": 40,
                        "yes_ask": 44,
                        "volume": "1200",
                    }
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    market = KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")).get_active_markets(limit=1)[0]

    assert market.lifecycle_status == "closed"
    assert market.is_active is False
    assert market.quote_status == "inactive"
    assert market.has_rankable_quote is False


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
