from __future__ import annotations

from pathlib import Path
from typing import Any

import requests

from data.kalshi_client import ActiveMarket, KalshiClient


class MockResponse:
    def __init__(self, payload: dict[str, Any], status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"status={self.status_code}")

    def json(self) -> dict[str, Any]:
        return self.payload


def test_scan_filters_junk_quotes_from_ranked_results(monkeypatch, tmp_path: Path) -> None:
    from api import main as api_main

    def fake_get(*args, **kwargs):  # type: ignore[no-untyped-def]
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "JUNK-API",
                        "title": "Will junk quote rank?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid": 0,
                        "yes_ask": 100,
                        "volume": "500000",
                    }
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    monkeypatch.setenv("KALSHI_ENTERTAINMENT_DISCOVERY_ENABLED", "0")
    monkeypatch.setattr(api_main, "kalshi_client", KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    payload = api_main.scan()

    assert payload["ranked_count"] == 0
    assert payload["ranked_markets"] == []
    assert payload["message"] is not None
    assert payload["markets"][0]["quote_status"] == "insufficient_data"
    assert payload["markets"][0]["p_market"] is None


def test_scan_excludes_zero_one_quotes_with_last_price_from_ranked_results(monkeypatch, tmp_path: Path) -> None:
    from api import main as api_main

    def fake_get(*args, **kwargs):  # type: ignore[no-untyped-def]
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "WIDE-LAST-API",
                        "title": "Will wide quote rank?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid": 0,
                        "yes_ask": 100,
                        "last_price": 37,
                        "volume": "500000",
                    }
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    monkeypatch.setenv("KALSHI_ENTERTAINMENT_DISCOVERY_ENABLED", "0")
    monkeypatch.setattr(api_main, "kalshi_client", KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    payload = api_main.scan()

    assert payload["ranked_count"] == 0
    assert payload["markets"][0]["p_market"] == 0.37
    assert payload["markets"][0]["quote_status"] == "usable"
    assert payload["markets"][0]["rankable_quote"] is False


def test_scan_reports_visible_category_mapping_and_raw_category_counts(monkeypatch, tmp_path: Path) -> None:
    from api import main as api_main

    def fake_get(*args: Any, **kwargs: Any) -> MockResponse:
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "TRENDING-BTC-API",
                        "title": "Will Bitcoin be above $100,000?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid_dollars": "0.49",
                        "yes_ask_dollars": "0.51",
                        "volume": "1200",
                        "category": "Trending",
                    },
                    {
                        "ticker": "ECON-API",
                        "title": "Will CPI inflation be above 3%?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid_dollars": "0.49",
                        "yes_ask_dollars": "0.51",
                        "volume": "1200",
                        "category": "Economics",
                    },
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    monkeypatch.setattr(api_main, "kalshi_client", KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    payload = api_main.scan()
    by_id = {market["market_id"]: market for market in payload["markets"]}

    assert by_id["TRENDING-BTC-API"]["visible_category"] == "Trending"
    assert by_id["TRENDING-BTC-API"]["internal_domain"] == "crypto"
    assert by_id["TRENDING-BTC-API"]["category_reclassified"] is True
    assert by_id["ECON-API"]["internal_domain"] == "macro/economics"
    assert payload["domain_counts"]["crypto"] == 1
    assert payload["domain_counts"]["macro/economics"] == 1
    assert payload["raw_kalshi_category_counts"]["Trending"] == 1
    assert payload["raw_kalshi_category_counts"]["Economics"] == 1


def test_scan_exposes_entertainment_diagnostics(monkeypatch, tmp_path: Path) -> None:
    from api import main as api_main

    def fake_get(*args: Any, **kwargs: Any) -> MockResponse:
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "KXYOUTUBE-VIEWS",
                        "title": "Will the trailer reach 10M YouTube views?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid_dollars": "0.49",
                        "yes_ask_dollars": "0.51",
                        "volume": "1200",
                        "category": "Culture",
                    }
                ]
            }
        )

    class FakeEvidenceAdapters:
        def collect(self, market: ActiveMarket) -> dict[str, object]:
            return {
                "culture_news_data": {
                    "source_status": "active",
                    "direct_metric_name": "views",
                    "direct_metric_value": 12_000_000,
                    "direct_metric_provider": "youtube",
                    "entertainment_provider_statuses": {"youtube": "active", "tmdb": "unsupported_contract"},
                }
            }

        def status_snapshot(self) -> dict[str, object]:
            return {"statuses": {"culture_news_data": "active"}, "errors": {}, "missing_evidence": {}}

        def env_key_presence(self) -> dict[str, bool]:
            return {}

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    monkeypatch.setattr(api_main, "kalshi_client", KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")))
    monkeypatch.setattr(api_main, "evidence_adapters", FakeEvidenceAdapters())
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    payload = api_main.scan()
    summary = api_main.scan_summary()

    assert payload["entertainment_market_count"] == 1
    assert payload["entertainment_scored_count"] == 1
    assert payload["entertainment_direct_metric_count"] == 1
    assert payload["entertainment_provider_status_by_source"]["youtube"]["active"] == 1
    assert payload["entertainment_discovery_enabled"] is True
    assert "entertainment_market_count" in summary


def test_second_scan_populates_general_market_history_inputs(monkeypatch, tmp_path: Path) -> None:
    from api import main as api_main

    calls = 0

    def fake_get(*args: Any, **kwargs: Any) -> MockResponse:
        nonlocal calls
        calls += 1
        if calls == 1:
            bid, ask = "0.40", "0.44"
        else:
            bid, ask = "0.50", "0.54"
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "SPORT-API-HISTORY",
                        "title": "Will the home team win?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid_dollars": bid,
                        "yes_ask_dollars": ask,
                        "volume": "1200",
                    }
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    monkeypatch.setattr(api_main, "kalshi_client", KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    first_payload = api_main.scan()
    second_payload = api_main.scan()

    first_market = first_payload["markets"][0]
    second_market = second_payload["markets"][0]
    second_inputs = second_market["signal_inputs"]

    assert first_market["market_id"] == "SPORT-API-HISTORY"
    assert first_market["stable_id"] == "SPORT-API-HISTORY"
    assert round(first_market["p_market"], 4) == 0.42
    assert round(second_market["p_market"], 4) == 0.52
    assert round(second_inputs["previous_p_market"], 4) == 0.42
    assert round(second_inputs["momentum"], 4) == 0.10
    assert round(second_inputs["rolling_mean"], 4) == 0.42
    assert round(second_inputs["deviation"], 4) == 0.10
    assert second_market["prior_snapshot_count"] == 1
    assert second_market["snapshot_signal_status"] == "active"
    assert second_market["p_model"] != second_market["p_market"]
    assert second_market["microstructure_adj"] is not None
    assert second_payload["pages_fetched"] == 1
    assert second_payload["markets_fetched"] == 1
    assert second_payload["active_markets"] == 1
    assert second_payload["usable_quotes"] == 1
    assert second_payload["rankable_quotes"] == 1
    assert second_payload["live_models"] == 1
    assert second_payload["domain_counts"]["sports"] == 1
    assert second_payload["domain_model_status_counts"]["no_adjustment"] == 1
    assert second_payload["missing_model_counts"] == {}
    assert second_payload["unsupported_domain_count"] == 0
    assert second_payload["markets_with_snapshot_adj"] == 1
    assert second_payload["markets_with_any_adjustment"] == 1


def test_first_scan_does_not_use_live_snapshot_as_history(monkeypatch, tmp_path: Path) -> None:
    from api import main as api_main

    def fake_get(*args: Any, **kwargs: Any) -> MockResponse:
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "SPORT-API-SEED",
                        "title": "Will the away team win?",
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
    monkeypatch.setattr(api_main, "kalshi_client", KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    payload = api_main.scan()
    market = payload["markets"][0]
    inputs = market["signal_inputs"]

    assert market["status"] == "ok"
    assert market["domain"] == "sports"
    assert market["reason"] is not None
    assert "external_sports_data" in market["missing_evidence_sources"]
    assert market["domain_signal_status"] == "no_adjustment"
    assert market["sports_form"] == "single_game_result"
    assert market["evidence_sources_used"] == ["kalshi", "sports_structure", "kalshi_quote"]
    assert market["domain_signal_adjustment"] == 0.0
    assert market["snapshot_signal_adjustment"] == 0.0
    assert market["prior_snapshot_count"] == 0
    assert market["snapshot_signal_status"] == "insufficient_history"
    assert inputs["previous_p_market"] is None
    assert inputs["momentum"] is None
    assert inputs["rolling_mean"] is None
    assert inputs["deviation"] is None
    assert "none have sufficient model inputs" not in (payload["message"] or "")


def test_scan_survives_missing_optional_evidence_keys(monkeypatch, tmp_path: Path) -> None:
    from api import main as api_main
    from data.evidence_adapters import DomainEvidenceAdapters

    optional_keys = [
        "SPORTS_ODDS_API_KEY",
        "SPORTS_PLAYER_STATS_API_KEY",
        "SPORTS_TEAM_STATS_API_KEY",
        "SPORTS_INJURY_API_KEY",
        "SPORTS_SCHEDULE_API_KEY",
        "POLLING_AVERAGES_API_KEY",
        "ELECTION_FORECAST_API_KEY",
        "APPROVAL_RATINGS_API_KEY",
        "PREDICTION_MARKET_COMPARISON_API_KEY",
        "WEATHER_API_KEY",
        "NOAA_API_KEY",
        "HURRICANE_DATA_API_KEY",
        "CLIMATE_NORMALS_API_KEY",
        "FINANCIAL_MARKET_DATA_API_KEY",
        "STOCK_QUOTE_API_KEY",
        "EARNINGS_CALENDAR_API_KEY",
        "OPTIONS_IV_API_KEY",
        "COMPANY_FUNDAMENTALS_API_KEY",
        "CULTURE_NEWS_API_KEY",
        "BOX_OFFICE_API_KEY",
        "MUSIC_CHART_API_KEY",
        "SOCIAL_TREND_API_KEY",
        "AWARDS_PREDICTION_API_KEY",
        "LEGAL_NEWS_API_KEY",
        "GOVERNMENT_FEEDS_API_KEY",
        "COURT_DOCKET_API_KEY",
        "GEOPOLITICAL_DATA_API_KEY",
        "REGULATORY_FEEDS_API_KEY",
        "COMMODITY_PRICE_API_KEY",
        "FUTURES_MARKET_DATA_API_KEY",
        "ENERGY_MARKET_DATA_API_KEY",
    ]
    for key in optional_keys:
        monkeypatch.delenv(key, raising=False)

    def fake_get(*args: Any, **kwargs: Any) -> MockResponse:
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "KXMVESPORTS-NOKEY",
                        "title": "Will the player score over 20 points?",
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
    monkeypatch.setattr(api_main, "kalshi_client", KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")))
    monkeypatch.setattr(api_main, "evidence_adapters", DomainEvidenceAdapters())
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    payload = api_main.scan()

    assert payload["count"] == 1
    assert payload["markets"][0]["status"] == "ok"
    assert payload["markets"][0]["external_evidence_status"]["sports_evidence"] == "missing_key"
    assert "external_sports_data" in payload["markets"][0]["missing_evidence_sources"]
    assert payload["external_evidence_status"]["statuses"]["sports_evidence"] == "missing_key"
    assert payload["external_evidence_status"]["errors"]["sports_evidence"] is None


def test_second_scan_unchanged_prices_has_valid_neutral_history(monkeypatch, tmp_path: Path) -> None:
    from api import main as api_main

    def fake_get(*args: Any, **kwargs: Any) -> MockResponse:
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "KXMVESPORTS-UNCHANGED",
                        "title": "Will the player score over 20 points?",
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
    monkeypatch.setattr(api_main, "kalshi_client", KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    api_main.scan()
    second_payload = api_main.scan()
    market = second_payload["markets"][0]
    inputs = market["signal_inputs"]

    assert market["domain"] == "sports"
    assert market["prior_snapshot_count"] == 1
    assert market["snapshot_signal_status"] == "flat_history"
    assert round(inputs["previous_p_market"], 4) == 0.42
    assert round(inputs["momentum"], 4) == 0.0
    assert round(inputs["rolling_mean"], 4) == 0.42
    assert round(inputs["deviation"], 4) == 0.0
    assert market["p_model"] == market["p_market"]


def test_third_scan_changed_prices_produces_nonzero_deviation_with_std(monkeypatch, tmp_path: Path) -> None:
    from api import main as api_main

    quotes = iter([("0.40", "0.44"), ("0.44", "0.48"), ("0.50", "0.54")])

    def fake_get(*args: Any, **kwargs: Any) -> MockResponse:
        bid, ask = next(quotes)
        return MockResponse(
            {
                "markets": [
                    {
                        "ticker": "KXMVESPORTS-MOVE",
                        "title": "Will the team win the NBA game?",
                        "market_type": "binary",
                        "status": "open",
                        "yes_bid_dollars": bid,
                        "yes_ask_dollars": ask,
                        "volume": "1200",
                    }
                ]
            }
        )

    monkeypatch.setattr("data.kalshi_client.requests.get", fake_get)
    monkeypatch.setenv("KALSHI_ENTERTAINMENT_DISCOVERY_ENABLED", "0")
    monkeypatch.setattr(api_main, "kalshi_client", KalshiClient(snapshots_path=str(tmp_path / "snapshots.parquet")))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    api_main.scan()
    api_main.scan()
    third_payload = api_main.scan()
    market = third_payload["markets"][0]
    inputs = market["signal_inputs"]

    assert market["domain"] == "sports"
    assert market["prior_snapshot_count"] == 2
    assert market["snapshot_signal_status"] == "active"
    assert round(inputs["previous_p_market"], 4) == 0.46
    assert round(inputs["momentum"], 4) == 0.06
    assert round(inputs["deviation"], 4) == 0.08
    assert inputs["rolling_std"] is not None
    assert market["p_model"] != market["p_market"]


def test_scan_ranking_prefers_high_confidence_tradeable_edges(monkeypatch, tmp_path: Path) -> None:
    from api import main as api_main

    markets = [
        {
            "market_id": "LOW-CONFIDENCE",
            "title": "Low confidence",
            "market_type": "general",
            "asset_class": "general",
            "status": "ok",
            "reason": None,
            "yes_bid": 0.49,
            "yes_ask": 0.51,
            "volume": 1000.0,
            "p_market": 0.50,
            "p_model": 0.56,
            "edge": 0.06,
            "signal": "BUY_YES",
            "tradeable": True,
            "signal_adjustment": 0.06,
            "signal_inputs": {},
            "data_sources": {},
            "confidence": 0.6,
            "position_size": 0.6,
            "quote_status": "usable",
            "quote_reason": None,
            "rankable_quote": True,
        },
        {
            "market_id": "HIGH-CONFIDENCE",
            "title": "High confidence",
            "market_type": "general",
            "asset_class": "general",
            "status": "ok",
            "reason": None,
            "yes_bid": 0.39,
            "yes_ask": 0.41,
            "volume": 100.0,
            "p_market": 0.40,
            "p_model": 0.50,
            "edge": 0.10,
            "signal": "BUY_YES",
            "tradeable": True,
            "signal_adjustment": 0.10,
            "signal_inputs": {},
            "data_sources": {},
            "confidence": 1.0,
            "position_size": 1.0,
            "quote_status": "usable",
            "quote_reason": None,
            "rankable_quote": True,
        },
        {
            "market_id": "NOT-TRADEABLE",
            "title": "Not tradeable",
            "market_type": "general",
            "asset_class": "general",
            "status": "ok",
            "reason": None,
            "yes_bid": 0.29,
            "yes_ask": 0.31,
            "volume": 10000.0,
            "p_market": 0.30,
            "p_model": 0.39,
            "edge": 0.09,
            "signal": "HOLD",
            "tradeable": False,
            "signal_adjustment": 0.09,
            "signal_inputs": {},
            "data_sources": {},
            "confidence": 0.9,
            "position_size": 0.0,
            "quote_status": "usable",
            "quote_reason": None,
            "rankable_quote": True,
        },
    ]

    monkeypatch.setattr(api_main.kalshi_client, "get_active_markets", lambda limit: [object(), object(), object()])
    monkeypatch.setattr(api_main, "_build_prediction", lambda *args, **kwargs: markets.pop(0))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    payload = api_main.scan()

    assert [item["market_id"] for item in payload["ranked_markets"]] == [
        "HIGH-CONFIDENCE",
        "LOW-CONFIDENCE",
    ]


def test_scan_ranking_prefers_expected_profit_after_required_edge(monkeypatch) -> None:
    from api import main as api_main

    markets = [
        {
            "market_id": "HIGH-GROSS-LOW-NET",
            "title": "Higher gross edge",
            "status": "ok",
            "yes_bid": 0.49,
            "yes_ask": 0.51,
            "volume": 1000.0,
            "p_market": 0.50,
            "edge": 0.12,
            "tradeable": True,
            "signal_inputs": {"required_edge": 0.10},
            "confidence": 1.0,
            "position_size": 1.0,
            "quote_status": "usable",
            "rankable_quote": True,
        },
        {
            "market_id": "LOWER-GROSS-HIGH-NET",
            "title": "Higher net edge",
            "status": "ok",
            "yes_bid": 0.39,
            "yes_ask": 0.41,
            "volume": 1000.0,
            "p_market": 0.40,
            "edge": 0.08,
            "tradeable": True,
            "signal_inputs": {"required_edge": 0.02},
            "confidence": 1.0,
            "position_size": 1.0,
            "quote_status": "usable",
            "rankable_quote": True,
        },
    ]

    monkeypatch.setattr(api_main.kalshi_client, "get_active_markets", lambda limit: [object(), object()])
    monkeypatch.setattr(api_main, "_build_prediction", lambda *args, **kwargs: markets.pop(0))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    payload = api_main.scan()

    assert [item["market_id"] for item in payload["ranked_markets"]] == [
        "LOWER-GROSS-HIGH-NET",
        "HIGH-GROSS-LOW-NET",
    ]


def test_scan_summary_exposes_trade_blockers(monkeypatch) -> None:
    from api import main as api_main

    markets = [
        {
            "market_id": "BLOCKED",
            "title": "Blocked edge",
            "status": "ok",
            "domain_signal_status": "model_missing",
            "quote_status": "spread_too_wide",
            "quote_reason": "spread too wide",
            "rankable_quote": False,
            "volume": 0.0,
            "p_market": 0.5,
            "edge": 0.01,
            "required_edge": 0.03,
            "tradeable": False,
            "missing_evidence_sources": ["unknown_domain_model_missing", "sports_odds"],
        }
    ]

    monkeypatch.setattr(api_main.kalshi_client, "get_active_markets", lambda limit: [object()])
    monkeypatch.setattr(api_main, "_build_prediction", lambda *args, **kwargs: markets.pop(0))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    payload = api_main.scan_summary()

    assert payload["blocker_counts"]["model_missing"] == 1
    assert payload["blocker_counts"]["spread_too_wide"] == 1
    assert payload["blocker_counts"]["edge_below_threshold"] == 1
    assert payload["trade_blocker_counts"]["nonrankable_quote"] == 1
    assert payload["nonrankable_but_edge"] == 1
    assert payload["top_missing_evidence"][0] == ("unknown_domain_model_missing", 1)


def test_near_misses_rank_when_tradeable_count_zero(monkeypatch) -> None:
    from api import main as api_main

    markets = [
        {
            "market_id": "CLOSE",
            "title": "Close edge",
            "status": "ok",
            "yes_bid": 0.49,
            "yes_ask": 0.51,
            "volume": 1000.0,
            "p_market": 0.50,
            "p_model": 0.56,
            "edge": 0.06,
            "required_edge": 0.07,
            "tradeable": False,
            "signal": "HOLD",
            "signal_inputs": {"required_edge": 0.07},
            "confidence": 0.8,
            "quote_status": "usable",
            "rankable_quote": True,
            "missing_evidence_sources": ["sports_odds"],
        },
        {
            "market_id": "FAR",
            "title": "Far edge",
            "status": "ok",
            "yes_bid": 0.49,
            "yes_ask": 0.51,
            "volume": 1000.0,
            "p_market": 0.50,
            "p_model": 0.52,
            "edge": 0.02,
            "required_edge": 0.07,
            "tradeable": False,
            "signal": "HOLD",
            "signal_inputs": {"required_edge": 0.07},
            "confidence": 0.8,
            "quote_status": "usable",
            "rankable_quote": True,
            "missing_evidence_sources": ["sports_odds"],
        },
    ]

    monkeypatch.setattr(api_main.kalshi_client, "get_active_markets", lambda limit: [object(), object()])
    monkeypatch.setattr(api_main, "_build_prediction", lambda *args, **kwargs: markets.pop(0))
    monkeypatch.setattr(api_main, "_resolve_macro_signals", lambda: (None, "fail:test"))
    monkeypatch.setattr(api_main, "_resolve_crypto_signals", lambda: (None, "fail:test"))

    payload = api_main.scan()

    assert payload["ranked_count"] == 0
    assert payload["near_miss_count"] == 2
    assert [item["market_id"] for item in payload["near_misses"]] == ["CLOSE", "FAR"]
    assert payload["near_misses"][0]["edge_ratio"] > payload["near_misses"][1]["edge_ratio"]
    assert "sports_odds" in payload["near_misses"][0]["what_would_improve"]


def test_nonrankable_quotes_are_penalized_in_near_miss_rank_score(monkeypatch) -> None:
    from api import main as api_main

    rankable = {
        "market_id": "RANKABLE",
        "status": "ok",
        "yes_bid": 0.49,
        "yes_ask": 0.51,
        "volume": 1000.0,
        "p_market": 0.50,
        "p_model": 0.55,
        "edge": 0.05,
        "required_edge": 0.06,
        "tradeable": False,
        "signal_inputs": {"required_edge": 0.06},
        "confidence": 0.8,
        "quote_status": "usable",
        "rankable_quote": True,
    }
    nonrankable = {**rankable, "market_id": "NONRANKABLE", "rankable_quote": False}

    rankable_score = api_main._edge_metrics(rankable)["rank_score"]
    nonrankable_score = api_main._edge_metrics(nonrankable)["rank_score"]

    assert nonrankable_score < rankable_score


def test_evidence_adapter_statuses_do_not_expose_secret_values(monkeypatch) -> None:
    from data.evidence_adapters import DomainEvidenceAdapters

    monkeypatch.setenv("SPORTS_ODDS_API_KEY", "secret-value")
    adapters = DomainEvidenceAdapters()
    snapshot = adapters.status_snapshot()

    assert snapshot["statuses"]["sports_evidence"] == "configured"
    assert "secret-value" not in str(snapshot)
    assert adapters.env_key_presence()["SPORTS_ODDS_API_KEY"] is True
    assert snapshot["provider_slots"]["sports_evidence"][0]["env_key_present"] is True


def test_sports_adapter_missing_key_behavior(monkeypatch) -> None:
    from data.evidence_adapters import SportsEvidenceAdapter
    from data.kalshi_client import ActiveMarket

    for key in ("SPORTS_ODDS_API_KEY", "SPORTS_STATS_API_KEY", "SPORTS_INJURY_API_KEY", "SPORTS_SCHEDULE_API_KEY"):
        monkeypatch.delenv(key, raising=False)

    market = ActiveMarket(
        market_id="KXNBA-TEST",
        title="Will the Knicks beat the Celtics?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=1000.0,
    )
    output = SportsEvidenceAdapter().collect(market)

    assert output.status == "missing_key"
    assert output.missing_evidence == [
        "injury_reports",
        "player_stats",
        "schedule_metadata",
        "sports_odds",
        "team_stats",
    ]
    assert output.evidence["odds_status"] == "missing_key"


def test_sports_odds_mocked_response_converts_to_implied_probability(monkeypatch) -> None:
    from data.evidence_adapters import SportsContract, SportsOddsProviderClient

    client = SportsOddsProviderClient()
    result = client._extract_probability(
        [
            {
                "home_team": "New York Knicks",
                "away_team": "Boston Celtics",
                "commence_time": "2026-04-29T23:00:00Z",
                "bookmakers": [
                    {
                        "markets": [
                            {
                                "key": "h2h",
                                "outcomes": [
                                    {"name": "New York Knicks", "price": -150},
                                    {"name": "Boston Celtics", "price": 130},
                                ],
                            }
                        ]
                    }
                ],
            }
        ],
        SportsContract(
            sport="basketball",
            league="NBA",
            market_form="single_game_result",
            teams=["Knicks"],
            parse_confidence=0.9,
        ),
    )

    assert result.status == "active"
    assert abs(float(result.data["implied_probability"]) - 0.579832) < 0.0001
    assert result.data["book_count"] == 2


def test_sports_provider_probability_creates_capped_domain_adjustment() -> None:
    from data.kalshi_client import ActiveMarket
    from live.inference import LiveForecaster

    market = ActiveMarket(
        market_id="KXNBA-TEST",
        title="Will the Knicks beat the Celtics?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=1000.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail:test",
        crypto_status="fail:test",
        external_datasets={
            "sports_evidence": {
                "source_status": "active",
                "implied_probability": 0.90,
                "confidence": 0.90,
                "missing_evidence": [],
                "provider_freshness": "2026-04-29T00:00:00+00:00",
            }
        },
    )

    assert output.domain_signal_adjustment == 0.03
    assert output.domain_debug is not None
    assert output.domain_debug["external_prob"] == 0.9
    assert output.domain_missing_evidence == []


def test_domain_models_do_not_import_direct_http_clients() -> None:
    source = Path("live/inference.py").read_text()

    assert "import requests" not in source
    assert "import httpx" not in source
    assert "requests.get" not in source
    assert "httpx." not in source
