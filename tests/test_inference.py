from __future__ import annotations

from datetime import datetime, timedelta, timezone

from data.crypto_client import CryptoSignals
from data.kalshi_client import ActiveMarket
from data.macro_client import MacroSignals
from live.inference import (
    DomainModelContext,
    DomainModelRegistry,
    FinancialDomainModel,
    LegalGeoDomainModel,
    LiveForecaster,
    MarketDomain,
    PoliticsDomainModel,
    SignalInputs,
    SportsDomainModel,
    TechnologyScienceDomainModel,
    WeatherDomainModel,
)


def test_compute_signal_adjustment_uses_weighted_signal_strength() -> None:
    macro_adjustment = LiveForecaster.compute_signal_adjustment(
        asset_class="macro",
        signal_inputs=SignalInputs(inflation_trend=0.06, rate_trend=0.01),
    )
    crypto_adjustment = LiveForecaster.compute_signal_adjustment(
        asset_class="crypto",
        signal_inputs=SignalInputs(momentum=0.2),
    )
    commodity_adjustment = LiveForecaster.compute_signal_adjustment(
        asset_class="commodities",
        signal_inputs=SignalInputs(inflation_trend=0.06),
    )
    general_adjustment = LiveForecaster.compute_signal_adjustment(
        asset_class="general",
        signal_inputs=SignalInputs(momentum=0.1, volatility=0.2, dislocation_signal=-0.01),
    )

    assert round(macro_adjustment, 4) == 0.025
    assert round(crypto_adjustment, 4) == 0.1
    assert round(commodity_adjustment, 4) == 0.03
    assert round(general_adjustment, 4) == 0.028


def test_macro_market_routes_to_fred_and_labels_missing_source() -> None:
    market = ActiveMarket(
        market_id="CPI-REAL",
        title="Will CPI print above 3%?",
        market_type="binary",
        status="open",
        yes_bid=0.41,
        yes_ask=0.43,
        p_market=0.42,
        volume=1000.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert output.status == "ok"
    assert output.domain == MarketDomain.MACRO
    assert output.data_sources.macro == "fail"
    assert "fred" in output.missing_evidence_sources
    assert output.domain_signal_adjustment == 0.0
    assert output.p_model == output.p_market
    assert output.reason is not None
    assert "missing fred" in output.reason


def test_macro_market_uses_fred_signal_when_available() -> None:
    market = ActiveMarket(
        market_id="FED-RATE-REAL",
        title="Will the Fed cut rates this year?",
        market_type="binary",
        status="open",
        yes_bid=0.51,
        yes_ask=0.53,
        p_market=0.52,
        volume=1000.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=MacroSignals(inflation_trend=0.06, rate_trend=0.01),
        crypto_signals=CryptoSignals(btc_momentum=0.50, eth_momentum=0.50),
        macro_status="fred",
        crypto_status="coingecko",
    )

    assert output.domain == MarketDomain.MACRO
    assert "fred" in output.evidence_sources_used
    assert output.domain_model_name == "MacroDomainModel"
    assert output.domain_signal_status == "active"
    assert "coingecko" not in output.evidence_sources_used
    assert output.domain_signal_adjustment != 0.0
    assert output.snapshot_signal_adjustment == 0.0
    assert output.p_model != output.p_market


def test_crypto_market_uses_real_momentum_input() -> None:
    market = ActiveMarket(
        market_id="BTC-REAL",
        title="Will BTC trade above 100000?",
        market_type="binary",
        status="open",
        yes_bid=0.59,
        yes_ask=0.61,
        p_market=0.60,
        volume=5000.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=MacroSignals(inflation_trend=0.02, rate_trend=0.01),
        crypto_signals=CryptoSignals(btc_momentum=0.15, eth_momentum=-0.05),
        macro_status="fred",
        crypto_status="coingecko",
    )

    assert output.status == "ok"
    assert output.domain == "crypto"
    assert output.domain_model_name == "CryptoDomainModel"
    assert output.domain_signal_status == "active"
    assert "coingecko" in output.evidence_sources_used
    assert output.signal_inputs.momentum == 0.15
    assert round(output.domain_signal_adjustment or 0.0, 4) == 0.075
    assert round(output.p_model or 0.0, 4) == 0.675
    assert output.signal == "BUY_YES"
    assert output.tradeable is True
    assert round(output.signal_inputs.required_edge or 0.0, 4) == 0.023


def test_registry_selects_correct_model_by_domain() -> None:
    registry = DomainModelRegistry()

    assert registry.get(MarketDomain.CRYPTO).__class__.__name__ == "CryptoDomainModel"
    assert registry.get(MarketDomain.MACRO).__class__.__name__ == "MacroDomainModel"
    assert registry.get("rates").__class__.__name__ == "MacroDomainModel"
    assert registry.get(MarketDomain.SPORTS).__class__.__name__ == "SportsDomainModel"
    assert registry.get(MarketDomain.FINANCIAL).__class__.__name__ == "FinancialDomainModel"
    assert registry.get(MarketDomain.LEGAL_GEO).__class__.__name__ == "LegalGeoDomainModel"
    assert registry.get("not-a-domain").__class__.__name__ == "UnknownDomainModel"


def _domain_context(external_datasets: dict[str, object] | None = None) -> DomainModelContext:
    return DomainModelContext(
        macro_signals=None,
        crypto_signals=None,
        snapshot_features={},
        current_time=datetime.now(timezone.utc),
        source_statuses={"macro": "fail:test", "crypto": "fail:test", "snapshots": "seeded"},
        external_datasets=external_datasets or {},
        config={},
        signal_inputs=SignalInputs(),
        compute_adjustment=LiveForecaster.compute_signal_adjustment,
        crypto_momentum_resolver=LiveForecaster._resolve_crypto_momentum,
    )


def test_unknown_domain_model_reports_missing_without_adjustment() -> None:
    market = ActiveMarket(
        market_id="UNKNOWN-REAL",
        title="Will a generic event happen?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=1000.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=MacroSignals(inflation_trend=0.50, rate_trend=-0.50),
        crypto_signals=CryptoSignals(btc_momentum=0.50, eth_momentum=0.50),
        macro_status="fred",
        crypto_status="coingecko",
    )

    assert output.domain == "general/unknown"
    assert output.domain_model_name == "UnknownDomainModel"
    assert output.domain_signal_status == "model_missing"
    assert "unknown_domain_model_missing" in output.domain_missing_evidence
    assert output.domain_signal_adjustment == 0.0


def test_real_looking_kalshi_sports_markets_classify_as_sports() -> None:
    markets = [
        ActiveMarket(
            market_id="KXMVESPORTS-26APR28-NBA",
            title="Will the player score over 20 points?",
            market_type="binary",
            status="open",
            yes_bid=0.41,
            yes_ask=0.43,
            p_market=0.42,
            volume=1000.0,
        ),
        ActiveMarket(
            market_id="KXPARLAY-MLB-001",
            title="Will the Dodgers win and the Yankees game go under?",
            market_type="binary",
            status="open",
            yes_bid=0.31,
            yes_ask=0.33,
            p_market=0.32,
            volume=1000.0,
            tags=("sports", "multigame"),
        ),
    ]

    assert [LiveForecaster.classify_market_domain(market) for market in markets] == [
        "sports",
        "sports",
    ]


def test_common_domain_classification_rules_cover_requested_categories() -> None:
    cases = [
        ("PRES-2028", "Will a Democrat win the presidential election?", MarketDomain.POLITICS),
        ("CPI-2026", "Will CPI inflation be above 3%?", MarketDomain.MACRO),
        ("BTC-2026", "Will Bitcoin be above $100,000?", MarketDomain.CRYPTO),
        ("WX-NYC", "Will NYC get over 3 inches of snow?", MarketDomain.WEATHER),
        ("WTI-2026", "Will WTI crude oil close above $90?", MarketDomain.COMMODITIES),
        ("OSCARS-2026", "Will this movie win best picture at the Oscars?", MarketDomain.CULTURE),
        ("SPY-2026", "Will the S&P 500 close above 6000?", MarketDomain.FINANCIAL),
        ("SCOTUS-2026", "Will the Supreme Court issue a ruling?", MarketDomain.LEGAL_GEO),
    ]
    for market_id, title, expected in cases:
        market = ActiveMarket(
            market_id=market_id,
            title=title,
            market_type="binary",
            status="open",
            yes_bid=0.49,
            yes_ask=0.51,
            p_market=0.50,
            volume=1000.0,
        )
        assert LiveForecaster.classify_market_domain(market) == expected


def test_visible_kalshi_categories_map_to_internal_domains() -> None:
    cases = [
        ("Elections", "Will a Democrat win the presidential election?", MarketDomain.POLITICS, False),
        ("Politics", "Will Congress pass the bill?", MarketDomain.POLITICS, False),
        ("Climate", "Will global temperatures set a record?", MarketDomain.WEATHER, False),
        ("Economics", "Will CPI inflation be above 3%?", MarketDomain.MACRO, False),
        ("Financials", "Will the S&P 500 close above 6000?", MarketDomain.FINANCIAL, False),
        ("Tech & Science", "Will SpaceX launch Starship?", MarketDomain.TECHNOLOGY, False),
        ("Trending", "Will Bitcoin be above $100,000?", MarketDomain.CRYPTO, True),
        ("Trending", "Will the Lakers win the NBA Finals?", MarketDomain.SPORTS, True),
        ("Trending", "Will Bitcoin trend above $100,000?", MarketDomain.CRYPTO, True),
        ("Trending", "Will Nvidia earnings beat expectations?", MarketDomain.FINANCIAL, True),
        ("Culture", "Will Taylor Swift reach #1 on Spotify?", MarketDomain.CULTURE, False),
        ("Culture", "Will a trailer reach 10M YouTube views?", MarketDomain.CULTURE, False),
        ("Culture", "Will Netflix renew the show?", MarketDomain.CULTURE, False),
        ("Mentions", "Will Trump win the Republican primary?", MarketDomain.POLITICS, True),
        ("Mentions", "Will Nvidia earnings beat expectations?", MarketDomain.FINANCIAL, True),
        ("Companies", "Will Nvidia earnings beat expectations?", MarketDomain.FINANCIAL, False),
        ("Companies", "Will Nvidia launch a new AI chip?", MarketDomain.TECHNOLOGY, True),
    ]
    for category, title, expected_domain, expected_reclassified in cases:
        market = ActiveMarket(
            market_id=f"{category}-TEST",
            title=title,
            market_type="binary",
            status="open",
            yes_bid=0.49,
            yes_ask=0.51,
            p_market=0.50,
            volume=1000.0,
            category=category,
        )
        classification = LiveForecaster.classify_market(market)

        assert classification.visible_category == category
        assert classification.internal_domain == expected_domain
        assert classification.category_reclassified is expected_reclassified


def test_required_edge_is_dynamic_by_market_type() -> None:
    signal_inputs = SignalInputs(spread_cost=0.01, rolling_std=0.02)

    assert round(LiveForecaster.compute_required_edge(signal_inputs, market_type="crypto"), 4) == 0.023
    assert round(LiveForecaster.compute_required_edge(signal_inputs, market_type="general"), 4) == 0.026
    assert round(LiveForecaster.compute_required_edge(signal_inputs, market_type="macro"), 4) == 0.029
    assert round(LiveForecaster.compute_required_edge(signal_inputs, market_type="commodities"), 4) == 0.030


def test_general_market_uses_cost_adjusted_threshold() -> None:
    market = ActiveMarket(
        market_id="WEATHER-REAL",
        title="Will it rain in NYC tomorrow?",
        market_type="binary",
        status="open",
        yes_bid=0.51,
        yes_ask=0.53,
        p_market=0.52,
        previous_p_market=0.47,
        rolling_mean_p_market=0.49,
        rolling_std_p_market=0.01,
        previous_deviation=0.0,
        last_snapshot_ts=datetime.now(timezone.utc) - timedelta(milliseconds=10),
        prior_snapshot_count=2,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert output.status == "ok"
    assert output.market_type == "weather/climate"
    assert output.asset_class == "weather/climate"
    assert output.domain == "weather/climate"
    assert "weather_data" in output.missing_evidence_sources
    assert "snapshots" in output.evidence_sources_used
    assert round(output.signal_inputs.momentum or 0.0, 4) == 0.05
    assert round(output.signal_inputs.volatility or 0.0, 4) == 0.02
    assert round(output.signal_inputs.deviation or 0.0, 4) == 0.03
    assert round(output.signal_inputs.rolling_std or 0.0, 4) == 0.01
    assert (output.signal_inputs.deviation_speed or 0.0) > 1.0
    assert output.signal_inputs.regime_classification == "low_vol"
    assert round(output.signal_inputs.dislocation_signal or 0.0, 4) == -0.15
    assert round(output.signal_inputs.required_edge or 0.0, 4) == 0.0195
    assert round(output.snapshot_signal_adjustment or 0.0, 4) == -0.015
    assert round(output.microstructure_signal_adjustment or 0.0, 4) == 0.0008
    assert round(output.signal_adjustment or 0.0, 4) == -0.0143
    assert round(output.p_model or 0.0, 4) == 0.5058
    assert output.tradeable is False
    assert output.position_size == 0.0
    assert output.reason is not None
    assert "below required" in output.reason


def test_general_market_without_history_uses_neutral_live_history_seed() -> None:
    market = ActiveMarket(
        market_id="WEATHER-NO-HISTORY",
        title="Will it rain in NYC tomorrow?",
        market_type="binary",
        status="open",
        yes_bid=0.51,
        yes_ask=0.53,
        p_market=0.52,
        previous_p_market=None,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert output.status == "ok"
    assert output.reason is not None
    assert "weather_data" in output.missing_evidence_sources
    assert output.snapshot_signal_status == "insufficient_history"
    assert "snapshot_history" in output.missing_evidence_sources
    assert output.signal_inputs.previous_p_market is None
    assert output.signal_inputs.momentum is None
    assert round(output.signal_inputs.volatility or 0.0, 4) == 0.02
    assert output.signal_inputs.rolling_mean is None
    assert output.signal_inputs.deviation is None
    assert output.signal_inputs.deviation_speed is None
    assert output.signal_inputs.rolling_std is None
    assert output.signal_inputs.dislocation_signal is None
    assert output.signal_inputs.regime_classification == "unknown"
    assert round(output.signal_adjustment or 0.0, 4) == 0.0
    assert round(output.p_model or 0.0, 4) == 0.52
    assert output.edge is not None
    assert output.tradeable is False


def test_sports_market_uses_sports_structure_and_not_macro_or_crypto() -> None:
    market = ActiveMarket(
        market_id="KXNBA-GAME",
        title="Will the home team win the NBA game?",
        market_type="binary",
        status="open",
        yes_bid=0.41,
        yes_ask=0.43,
        p_market=0.42,
        previous_p_market=0.32,
        rolling_mean_p_market=0.52,
        rolling_std_p_market=0.03,
        prior_snapshot_count=2,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=MacroSignals(inflation_trend=0.50, rate_trend=-0.50),
        crypto_signals=CryptoSignals(btc_momentum=0.50, eth_momentum=0.50),
        macro_status="fred",
        crypto_status="coingecko",
    )

    assert output.domain == "sports"
    assert output.data_sources.macro == "not_required"
    assert output.data_sources.crypto == "not_required"
    assert "fred" not in output.evidence_sources_used
    assert "coingecko" not in output.evidence_sources_used
    assert "snapshots" in output.evidence_sources_used
    assert "external_sports_data" in output.missing_evidence_sources
    assert "sports_structure" in output.domain_evidence_used
    assert output.domain_signal_status == "no_adjustment"
    assert output.domain_signal_adjustment == 0.0
    assert output.snapshot_signal_adjustment != 0.0
    assert output.p_model != output.p_market


def test_sports_title_classification_and_threshold_extraction() -> None:
    market = ActiveMarket(
        market_id="KXNBA-PROP",
        title="Will LeBron James score over 20.5 points?",
        market_type="binary",
        status="open",
        yes_bid=0.41,
        yes_ask=0.43,
        p_market=0.42,
        volume=1000.0,
    )

    structure = SportsDomainModel.parse_market(market)

    assert structure.sport == "basketball"
    assert structure.market_form == "player_prop"
    assert "OVER 20.5" in structure.thresholds
    assert structure.participants == ["LeBron James"]


def test_multi_leg_parlay_parsing() -> None:
    market = ActiveMarket(
        market_id="KXPARLAY-NBA-001",
        title="Will the Knicks win and Celtics win and Lakers score over 110.5 points?",
        market_type="binary",
        status="open",
        yes_bid=0.80,
        yes_ask=0.82,
        p_market=0.81,
        volume=1000.0,
        tags=("sports", "multigame"),
    )

    structure = SportsDomainModel.parse_market(market)

    assert structure.market_form == "multi_leg_parlay"
    assert structure.legs_count >= 3
    assert structure.complexity_score >= 5
    assert "OVER 110.5" in structure.thresholds


def test_complex_high_probability_parlay_gets_small_negative_domain_adj() -> None:
    market = ActiveMarket(
        market_id="KXPARLAY-NBA-HIGH",
        title="Will Knicks win and Celtics win and Lakers score over 110.5 points?",
        market_type="binary",
        status="open",
        yes_bid=0.80,
        yes_ask=0.82,
        p_market=0.81,
        volume=1000.0,
        tags=("sports", "multigame"),
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=MacroSignals(inflation_trend=0.50, rate_trend=-0.50),
        crypto_signals=CryptoSignals(btc_momentum=0.50, eth_momentum=0.50),
        macro_status="fred",
        crypto_status="coingecko",
    )

    assert output.domain_signal_status == "active"
    assert -0.03 < (output.domain_signal_adjustment or 0.0) < 0.0
    assert "complex_high_probability_parlay" in output.domain_explanation
    assert "fred" not in output.evidence_sources_used
    assert "coingecko" not in output.evidence_sources_used


def test_simple_sports_market_gets_no_adjustment() -> None:
    market = ActiveMarket(
        market_id="KXNBA-GAME-SIMPLE",
        title="Will the Knicks win?",
        market_type="binary",
        status="open",
        yes_bid=0.54,
        yes_ask=0.56,
        p_market=0.55,
        volume=1000.0,
    )

    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert output.domain_signal_status == "no_adjustment"
    assert output.domain_signal_adjustment == 0.0


def test_wide_spread_suppresses_sports_domain_adj() -> None:
    market = ActiveMarket(
        market_id="KXPARLAY-NBA-WIDE",
        title="Will Knicks win and Celtics win and Lakers score over 110.5 points?",
        market_type="binary",
        status="open",
        yes_bid=0.60,
        yes_ask=0.90,
        p_market=0.75,
        volume=1000.0,
        tags=("sports", "multigame"),
    )

    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert output.domain_signal_status == "no_adjustment"
    assert output.domain_signal_adjustment == 0.0
    assert "quote quality is too poor" in output.domain_explanation


def test_sports_domain_model_never_uses_fred_or_coingecko() -> None:
    market = ActiveMarket(
        market_id="KXPARLAY-NFL-HIGH",
        title="Will Chiefs win and Bills win and Ravens score over 24.5 points?",
        market_type="binary",
        status="open",
        yes_bid=0.80,
        yes_ask=0.82,
        p_market=0.81,
        volume=1000.0,
        tags=("sports", "multigame"),
    )

    output = LiveForecaster.predict(
        market=market,
        macro_signals=MacroSignals(inflation_trend=0.50, rate_trend=-0.50),
        crypto_signals=CryptoSignals(btc_momentum=0.50, eth_momentum=0.50),
        macro_status="fred",
        crypto_status="coingecko",
    )

    assert output.data_sources.macro == "not_required"
    assert output.data_sources.crypto == "not_required"
    assert "fred" not in output.evidence_sources_used
    assert "coingecko" not in output.evidence_sources_used
    assert output.domain_evidence_used == ["sports_structure", "kalshi_quote"]


def test_politics_model_no_fake_adjustment_without_polling() -> None:
    market = ActiveMarket(
        market_id="PRES-NO-POLLS",
        title="Will a Republican win the presidential election?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=1000.0,
    )
    signal = PoliticsDomainModel().evaluate(market, _domain_context())

    assert signal.status == "no_adjustment"
    assert signal.adjustment == 0.0
    assert "polling_data" in signal.missing_evidence
    assert signal.debug is not None
    assert signal.debug["parsed_market_type"] == "presidential"


def test_politics_forecast_probability_produces_nonzero_adjustment() -> None:
    market = ActiveMarket(
        market_id="PRES-POLLS",
        title="Will a Democrat win the presidential election?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=1000.0,
    )
    signal = PoliticsDomainModel().evaluate(market, _domain_context({"polling_data": {"probability": 0.60}}))

    assert signal.status == "active"
    assert round(signal.adjustment, 4) == 0.02
    assert signal.confidence > 0.0


def test_weather_model_reports_missing_weather_data_without_fake_adjustment() -> None:
    market = ActiveMarket(
        market_id="WX-MISSING",
        title="Will NYC get over 3 inches of snow?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=1000.0,
    )
    signal = WeatherDomainModel().evaluate(market, _domain_context())

    assert signal.status == "no_adjustment"
    assert signal.adjustment == 0.0
    assert "weather_data" in signal.missing_evidence


def test_financial_external_probability_can_adjust_but_missing_data_does_not() -> None:
    market = ActiveMarket(
        market_id="SPY-TEST",
        title="Will the S&P 500 close above 6000?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=1000.0,
    )
    missing = FinancialDomainModel().evaluate(market, _domain_context())
    active = FinancialDomainModel().evaluate(market, _domain_context({"financial_market_data": {"probability": 0.40}}))

    assert missing.status == "no_adjustment"
    assert missing.adjustment == 0.0
    assert "financial_market_data" in missing.missing_evidence
    assert active.status == "active"
    assert round(active.adjustment, 4) == -0.02


def test_technology_science_model_shell_reports_missing_evidence_without_fake_adjustment() -> None:
    market = ActiveMarket(
        market_id="TECH-MISSING",
        title="Will Nvidia launch a new AI chip?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=1000.0,
        category="Tech & Science",
    )
    signal = TechnologyScienceDomainModel().evaluate(market, _domain_context())

    assert signal.status == "no_adjustment"
    assert signal.adjustment == 0.0
    assert "tech_news_data" in signal.missing_evidence
    assert any(source in signal.missing_evidence for source in ("company_data", "product_data"))


def test_legal_geo_model_reports_missing_news_without_fake_adjustment() -> None:
    market = ActiveMarket(
        market_id="SCOTUS-MISSING",
        title="Will the Supreme Court issue a ruling by June?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=1000.0,
    )
    signal = LegalGeoDomainModel().evaluate(market, _domain_context())

    assert signal.status == "no_adjustment"
    assert signal.adjustment == 0.0
    assert "legal_geo_news_data" in signal.missing_evidence


def test_total_adj_combines_sports_domain_snapshot_and_microstructure_output() -> None:
    market = ActiveMarket(
        market_id="KXPARLAY-NBA-HISTORY",
        title="Will Knicks win and Celtics win and Lakers score over 110.5 points?",
        market_type="binary",
        status="open",
        yes_bid=0.80,
        yes_ask=0.82,
        p_market=0.81,
        previous_p_market=0.76,
        rolling_mean_p_market=0.74,
        rolling_std_p_market=0.02,
        prior_snapshot_count=2,
        volume=1000.0,
        tags=("sports", "multigame"),
    )

    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    expected = (
        (output.domain_signal_adjustment or 0.0)
        + (output.snapshot_signal_adjustment or 0.0)
        + (output.microstructure_signal_adjustment or 0.0)
    )
    assert output.domain_signal_adjustment != 0.0
    assert output.snapshot_signal_adjustment != 0.0
    assert output.microstructure_signal_adjustment is not None
    assert round(output.total_signal_adjustment or 0.0, 4) == round(expected, 4)


def test_p_model_combines_domain_snapshot_and_microstructure_adjustments() -> None:
    market = ActiveMarket(
        market_id="BTC-HISTORY",
        title="Will BTC trade above 100000?",
        market_type="binary",
        status="open",
        yes_bid=0.51,
        yes_ask=0.53,
        p_market=0.52,
        previous_p_market=0.47,
        rolling_mean_p_market=0.49,
        rolling_std_p_market=0.01,
        prior_snapshot_count=2,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=CryptoSignals(btc_momentum=0.10, eth_momentum=0.0),
        macro_status="fail",
        crypto_status="coingecko",
    )

    expected = (
        (output.p_market or 0.0)
        + (output.domain_signal_adjustment or 0.0)
        + (output.snapshot_signal_adjustment or 0.0)
        + (output.microstructure_signal_adjustment or 0.0)
    )
    assert output.domain_signal_adjustment != 0.0
    assert output.snapshot_signal_adjustment != 0.0
    assert output.microstructure_signal_adjustment != 0.0
    assert round(output.p_model or 0.0, 4) == round(expected, 4)


def test_culture_market_without_history_stays_at_market_probability() -> None:
    market = ActiveMarket(
        market_id="KXOSCARS-PICTURE",
        title="Will this movie win best picture at the Oscars?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=MacroSignals(inflation_trend=0.50, rate_trend=-0.50),
        crypto_signals=CryptoSignals(btc_momentum=0.50, eth_momentum=0.50),
        macro_status="fred",
        crypto_status="coingecko",
    )

    assert output.domain == "entertainment/culture"
    assert output.data_sources.macro == "not_required"
    assert output.data_sources.crypto == "not_required"
    assert output.evidence_sources_used == ["kalshi", "kalshi_contract"]
    assert "culture_news_data" in output.missing_evidence_sources
    assert "snapshot_history" in output.missing_evidence_sources
    assert output.domain_signal_adjustment == 0.0
    assert output.snapshot_signal_adjustment == 0.0
    assert output.p_model == output.p_market


def test_entertainment_model_scores_only_direct_comparable_metric() -> None:
    market = ActiveMarket(
        market_id="KXYOUTUBE-VIEWS",
        title="Will the trailer reach 10M YouTube views?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
        external_datasets={
            "culture_news_data": {
                "source_status": "active",
                "direct_metric_name": "views",
                "direct_metric_value": 12_000_000,
                "direct_metric_provider": "youtube",
                "entertainment_provider_statuses": {"youtube": "active"},
            }
        },
    )

    assert output.domain_signal_status == "active"
    assert output.domain_signal_adjustment is not None
    assert output.domain_signal_adjustment > 0.0
    assert output.domain_debug is not None
    assert output.domain_debug["entertainment_evidence_status"] == "direct_metric_available"


def test_entertainment_awards_context_does_not_create_edge() -> None:
    market = ActiveMarket(
        market_id="KXOSCARS-BESTPICTURE",
        title="Will this movie win Best Picture at the Oscars?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
        external_datasets={
            "culture_news_data": {
                "source_status": "active",
                "article_count": 25,
                "social_mentions": 100,
                "attention_score": 0.4,
                "entertainment_provider_statuses": {"tmdb": "active", "wikimedia_pageviews": "active"},
                "missing_evidence": ["awards_prediction_data"],
            }
        },
    )

    assert output.domain_signal_status == "no_adjustment"
    assert output.domain_signal_adjustment == 0.0
    assert "awards_probability_provider_missing" in output.domain_missing_evidence


def test_general_market_does_not_apply_dislocation_inside_threshold() -> None:
    market = ActiveMarket(
        market_id="WEATHER-STABLE",
        title="Will it rain in NYC tomorrow?",
        market_type="binary",
        status="open",
        yes_bid=0.51,
        yes_ask=0.53,
        p_market=0.52,
        previous_p_market=0.50,
        rolling_mean_p_market=0.515,
        rolling_std_p_market=0.01,
        previous_deviation=0.004,
        last_snapshot_ts=datetime.now(timezone.utc) - timedelta(milliseconds=10),
        prior_snapshot_count=2,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert round(output.signal_inputs.deviation or 0.0, 4) == 0.005
    assert output.signal_inputs.regime_classification == "low_vol"
    assert output.signal_inputs.dislocation_signal is None
    assert round(output.snapshot_signal_adjustment or 0.0, 4) == 0.0025
    assert round(output.microstructure_signal_adjustment or 0.0, 4) == -0.0001
    assert round(output.signal_adjustment or 0.0, 4) == 0.0024


def test_general_market_weak_momentum_increases_mean_reversion() -> None:
    market = ActiveMarket(
        market_id="WEATHER-WEAK",
        title="Will it rain in NYC tomorrow?",
        market_type="binary",
        status="open",
        yes_bid=0.51,
        yes_ask=0.53,
        p_market=0.52,
        previous_p_market=0.515,
        rolling_mean_p_market=0.49,
        rolling_std_p_market=0.01,
        previous_deviation=0.0,
        last_snapshot_ts=datetime.now(timezone.utc) - timedelta(milliseconds=10),
        prior_snapshot_count=2,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert output.signal_inputs.regime_classification == "low_vol"
    assert round(output.signal_inputs.dislocation_signal or 0.0, 4) == -0.15


def test_no_trade_when_edge_is_below_required_edge() -> None:
    market = ActiveMarket(
        market_id="GENERAL-WEAK",
        title="Will a small move persist?",
        market_type="binary",
        status="open",
        yes_bid=0.49,
        yes_ask=0.51,
        p_market=0.50,
        previous_p_market=0.49,
        rolling_mean_p_market=0.495,
        rolling_std_p_market=0.02,
        prior_snapshot_count=2,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert abs(output.edge.edge) < (output.signal_inputs.required_edge or 0.0)
    assert output.tradeable is False
    assert output.signal == "HOLD"


def test_trade_when_strong_signals_align_after_costs() -> None:
    market = ActiveMarket(
        market_id="GENERAL-STRONG",
        title="Will a dislocated market recover?",
        market_type="binary",
        status="open",
        yes_bid=0.41,
        yes_ask=0.43,
        p_market=0.42,
        previous_p_market=0.32,
        rolling_mean_p_market=0.52,
        rolling_std_p_market=0.03,
        prior_snapshot_count=2,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert output.edge.edge > (output.signal_inputs.required_edge or 0.0)
    assert output.signal == "BUY_YES"
    assert output.tradeable is True
    assert output.position_size > 0.0


def test_high_volatility_suppresses_trades() -> None:
    market = ActiveMarket(
        market_id="GENERAL-HIGH-VOL",
        title="Will a noisy dislocated market recover?",
        market_type="binary",
        status="open",
        yes_bid=0.41,
        yes_ask=0.43,
        p_market=0.42,
        previous_p_market=0.32,
        rolling_mean_p_market=0.52,
        rolling_std_p_market=0.20,
        prior_snapshot_count=2,
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert output.signal_inputs.regime_classification == "high_vol"
    assert output.signal == "HOLD"
    assert output.tradeable is False
