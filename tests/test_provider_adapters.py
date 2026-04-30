from __future__ import annotations

from data.kalshi_client import ActiveMarket


def _market(market_id: str, title: str) -> ActiveMarket:
    return ActiveMarket(
        market_id=market_id,
        title=title,
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=1000.0,
    )


def test_open_meteo_valid_mocked_forecast_produces_probability(monkeypatch) -> None:
    from data.providers.open_meteo import OpenMeteoWeatherClient, parse_weather_contract

    client = OpenMeteoWeatherClient()

    def fake_cached_json(cache_key, url, *, params=None, headers=None, allow_degraded=False):  # type: ignore[no-untyped-def]
        if "geocode" in cache_key:
            return {"results": [{"name": "New York", "latitude": 40.7, "longitude": -74.0}]}, False
        return {"daily": {"temperature_2m_max": [85.0]}}, False

    monkeypatch.setattr(client, "cached_json", fake_cached_json)
    market = _market("WEATHER-NYC", "Will temperature in New York today be above 80 degrees?")

    result = client.fetch_probability(parse_weather_contract(market))

    assert result.status == "active"
    assert result.data["weather_location"] == "New York"
    assert result.data["weather_forecast_value"] == 85.0
    assert float(result.data["weather_probability"]) > 0.5


def test_open_meteo_missing_location_is_insufficient_data() -> None:
    from data.providers.open_meteo import OpenMeteoWeatherClient, parse_weather_contract

    market = _market("WEATHER-NOLOC", "Will temperature be above 80 degrees today?")

    result = OpenMeteoWeatherClient().fetch_probability(parse_weather_contract(market))

    assert result.status == "insufficient_data"
    assert "weather_location" in result.missing_evidence


def test_gdelt_mocked_response_normalizes_article_count(monkeypatch) -> None:
    from data.providers.gdelt import GdeltNewsClient, parse_news_query

    client = GdeltNewsClient()

    def fake_cached_json(*args, **kwargs):  # type: ignore[no-untyped-def]
        return {
            "articles": [
                {"title": "Story 1", "url": "https://example.test/1", "sourceDomain": "example.test", "seendate": "20260429120000"},
                {"title": "Story 2", "url": "https://news.test/2", "sourceDomain": "news.test", "seendate": "20260429110000"},
            ]
        }, False

    monkeypatch.setattr(client, "cached_json", fake_cached_json)
    market = _market("NEWS", "Will OpenAI announce a new product?")

    result = client.fetch_news(parse_news_query(market), source_key="culture_news_data")

    assert result.status == "active"
    assert result.data["article_count"] == 2
    assert result.data["source_count"] == 2
    assert result.data["top_articles"]


def test_alpha_vantage_missing_key_is_nonfatal(monkeypatch) -> None:
    from data.providers.alpha_vantage import AlphaVantageFinancialClient, parse_price_contract

    monkeypatch.delenv("ALPHA_VANTAGE_API_KEY", raising=False)
    market = _market("AAPL", "Will AAPL close above $200?")

    result = AlphaVantageFinancialClient().fetch_quote(parse_price_contract(market))

    assert result.status == "missing_key"
    assert "stock_index_quotes" in result.missing_evidence


def test_alpha_vantage_mocked_quote_normalizes_price(monkeypatch) -> None:
    from data.providers.alpha_vantage import AlphaVantageFinancialClient, parse_price_contract

    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "secret")
    client = AlphaVantageFinancialClient()
    monkeypatch.setattr(client, "cached_json", lambda *args, **kwargs: ({"Global Quote": {"05. price": "210.00"}}, False))
    market = _market("AAPL", "Will AAPL close above $200?")

    result = client.fetch_quote(parse_price_contract(market))

    assert result.status == "active"
    assert result.data["financial_price"] == 210.0
    assert float(result.data["probability"]) > 0.5


def test_weather_adapter_does_not_call_open_meteo_for_non_weather() -> None:
    from data.evidence_adapters import WeatherEvidenceAdapter

    class FailingClient:
        def fetch_probability(self, contract):  # type: ignore[no-untyped-def]
            raise AssertionError("provider should not be called")

    market = _market("AAPL", "Will AAPL close above $200?")
    output = WeatherEvidenceAdapter(weather_client=FailingClient()).collect(market)  # type: ignore[arg-type]

    assert output.status == "not_applicable"
