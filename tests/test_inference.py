from __future__ import annotations

from datetime import datetime, timedelta, timezone

from data.crypto_client import CryptoSignals
from data.kalshi_client import ActiveMarket
from data.macro_client import MacroSignals
from live.inference import LiveForecaster, SignalInputs


def test_compute_signal_adjustment_uses_required_formula() -> None:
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

    assert macro_adjustment == 0.05 * 0.06 - 0.05 * 0.01
    assert crypto_adjustment == 0.1 * 0.2
    assert commodity_adjustment == 0.03 * 0.06
    assert general_adjustment == 0.02 * 0.1 + 0.01 * 0.2 - 0.01


def test_macro_market_returns_insufficient_data_without_macro_signals() -> None:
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

    assert output.status == "insufficient_data"
    assert output.signal == "insufficient_data"
    assert output.reason == "macro_data_unavailable"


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
    assert output.signal_inputs.momentum == 0.15
    assert output.p_model == 0.615
    assert output.signal == "HOLD"


def test_general_market_stays_tradeable_without_external_signals() -> None:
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
    assert output.market_type == "general"
    assert output.asset_class == "general"
    assert round(output.signal_inputs.momentum or 0.0, 4) == 0.05
    assert round(output.signal_inputs.volatility or 0.0, 4) == 0.02
    assert round(output.signal_inputs.deviation or 0.0, 4) == 0.03
    assert round(output.signal_inputs.rolling_std or 0.0, 4) == 0.01
    assert (output.signal_inputs.deviation_speed or 0.0) > 1.0
    assert output.signal_inputs.regime_classification == "strong_momentum"
    assert round(output.signal_inputs.dislocation_signal or 0.0, 4) == -0.075
    assert round(output.signal_adjustment or 0.0, 4) == -0.0738
    assert round(output.p_model or 0.0, 4) == 0.4462
    assert output.reason is None


def test_general_market_without_history_uses_zero_adjustment() -> None:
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
    assert output.signal_inputs.momentum is None
    assert round(output.signal_inputs.volatility or 0.0, 4) == 0.02
    assert output.signal_inputs.deviation is None
    assert output.signal_inputs.deviation_speed is None
    assert output.signal_inputs.rolling_std is None
    assert output.signal_inputs.dislocation_signal is None
    assert output.signal_inputs.regime_classification is None
    assert output.signal_adjustment == 0.0
    assert output.p_model == 0.52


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
    assert output.signal_inputs.regime_classification == "strong_momentum"
    assert output.signal_inputs.dislocation_signal is None
    assert round(output.signal_adjustment or 0.0, 4) == 0.0006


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
        volume=250.0,
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
    )

    assert output.signal_inputs.regime_classification == "weak_momentum"
    assert round(output.signal_inputs.dislocation_signal or 0.0, 4) == -0.1875
