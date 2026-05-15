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


def test_entertainment_open_data_mocked_music_and_social_context(monkeypatch) -> None:
    from data.providers.entertainment import EntertainmentOpenDataClient, parse_entertainment_contract

    client = EntertainmentOpenDataClient()

    def fake_cached_json(cache_key, url, *, params=None, headers=None, allow_degraded=False):  # type: ignore[no-untyped-def]
        if cache_key.startswith("itunes:"):
            return {"results": [{"trackName": "Test Track", "artistName": "Test Artist", "kind": "song"}]}, False
        if cache_key.startswith("musicbrainz:"):
            return {"releases": [{"title": "Test Album", "date": "2026-04-01", "score": 95}]}, False
        return {"data": {"children": [{"data": {"title": "Test post", "subreddit": "Music", "score": 12, "num_comments": 3}}]}}, False

    monkeypatch.setattr(client, "cached_json", fake_cached_json)
    market = _market("KXMUSIC", "Will Taylor Swift be trending on Spotify?")

    result = client.fetch_context(parse_entertainment_contract(market))

    assert result.status == "active"
    assert result.data["itunes_result_count"] == 1
    assert result.data["musicbrainz_release_count"] == 1
    assert result.data["reddit_post_count"] == 1
    assert result.data["catalog_match_count"] == 2
    assert result.data["social_mentions"] == 1
    assert float(result.data["attention_score"]) > 0.0


def test_entertainment_parser_extracts_common_contract_forms() -> None:
    from data.providers.entertainment import parse_entertainment_contract

    youtube = parse_entertainment_contract(_market("KXYT", "Will the trailer reach 10M YouTube views?"))
    assert youtube.vertical == "creator"
    assert youtube.metric == "views"
    assert youtube.platform == "youtube"
    assert youtube.threshold_value == 10_000_000

    box_office = parse_entertainment_contract(_market("KXMOVIE", "Will Example Movie gross over $100M opening weekend?"))
    assert box_office.vertical == "film_tv"
    assert box_office.metric == "box_office"
    assert box_office.threshold_unit == "usd"

    awards = parse_entertainment_contract(_market("KXOSCARS", "Will Example Movie win Best Picture at the Oscars?"))
    assert awards.vertical == "awards"
    assert awards.metric == "award_win"
    assert awards.comparison == "win"


def test_entertainment_providers_normalize_missing_keys(monkeypatch) -> None:
    from data.providers.entertainment import EntertainmentOpenDataClient, parse_entertainment_contract

    monkeypatch.delenv("TMDB_API_KEY", raising=False)
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    monkeypatch.setenv("SOCIAL_TREND_REDDIT_ENABLED", "0")
    client = EntertainmentOpenDataClient()
    monkeypatch.setattr(client, "cached_json", lambda *args, **kwargs: ({"results": [], "data": {"children": []}, "items": []}, False))
    market = _market("KXYT", "Will the trailer reach 10M YouTube views?")

    result = client.fetch_context(parse_entertainment_contract(market))

    statuses = result.data["entertainment_provider_statuses"]
    assert statuses["youtube"] == "missing_key"
    assert statuses["tmdb"] in {"missing_key", "unsupported_contract"}
    assert "youtube_view_data" in result.missing_evidence


def test_youtube_direct_metric_provider_uses_video_statistics(monkeypatch) -> None:
    from data.providers.entertainment import EntertainmentOpenDataClient, parse_entertainment_contract

    monkeypatch.setenv("YOUTUBE_API_KEY", "test-key")
    client = EntertainmentOpenDataClient()

    def fake_cached_json(cache_key, url, *, params=None, headers=None, allow_degraded=False):  # type: ignore[no-untyped-def]
        if cache_key.startswith("youtube:search:"):
            return {"items": [{"id": {"videoId": "abc123xyz"}}]}, False
        if cache_key.startswith("youtube:videos:"):
            return {"items": [{"statistics": {"viewCount": "12000000", "likeCount": "5000"}, "snippet": {"title": "Trailer"}}]}, False
        return {"results": [], "data": {"children": []}, "items": []}, False

    monkeypatch.setattr(client, "cached_json", fake_cached_json)
    result = client.fetch_context(parse_entertainment_contract(_market("KXYT", "Will the trailer reach 10M YouTube views?")))

    assert result.data["youtube_view_count"] == 12_000_000
    assert result.data["direct_metric_name"] == "views"
    assert result.data["direct_metric_value"] == 12_000_000


def test_culture_adapter_combines_news_catalog_and_social(monkeypatch) -> None:
    from data.evidence_adapters import CultureEvidenceAdapter
    from data.providers.base import ProviderResult

    class FakeNewsClient:
        provider = "fake_news"

        def fetch_news(self, query, *, source_key):  # type: ignore[no-untyped-def]
            return ProviderResult(source_key=source_key, status="active", provider=self.provider, data={"article_count": 2, "source_count": 2}, freshness="2026-04-29T00:00:00+00:00")

    class FakeEntertainmentClient:
        provider = "fake_entertainment"

        def fetch_context(self, contract):  # type: ignore[no-untyped-def]
            return ProviderResult(
                source_key="entertainment_culture_data",
                status="active",
                provider=self.provider,
                data={"catalog_match_count": 3, "social_mentions": 4, "reddit_post_count": 4, "attention_score": 0.25},
                freshness="2026-04-29T00:00:00+00:00",
            )

    market = _market("KXGRAMMYS", "Will Taylor Swift win a Grammy and trend on TikTok?")
    output = CultureEvidenceAdapter(news_client=FakeNewsClient(), entertainment_client=FakeEntertainmentClient()).collect(market)  # type: ignore[arg-type]

    assert output.status == "active"
    assert output.evidence["article_count"] == 2
    assert output.evidence["catalog_match_count"] == 3
    assert output.evidence["social_mentions"] == 4
    assert "news_data" not in output.missing_evidence
    assert "social_trend_data" not in output.missing_evidence
