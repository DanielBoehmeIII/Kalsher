from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import re

import numpy as np

from data.crypto_client import CryptoSignals
from data.kalshi_client import ActiveMarket
from data.macro_client import MacroSignals
from evaluation.mispricing import EdgeEstimate, estimate_edge


@dataclass(slots=True)
class SignalInputs:
    inflation_trend: float | None = None
    rate_trend: float | None = None
    momentum: float | None = None
    volatility: float | None = None
    deviation: float | None = None
    deviation_speed: float | None = None
    rolling_std: float | None = None
    dislocation_signal: float | None = None
    regime_classification: str | None = None

    def to_dict(self) -> dict[str, float | str | None]:
        return asdict(self)


@dataclass(slots=True)
class DataSources:
    kalshi: str
    macro: str
    crypto: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(slots=True)
class InferenceOutput:
    market_id: str
    title: str
    market_type: str
    asset_class: str
    p_market: float
    p_model: float | None
    edge: EdgeEstimate | None
    signal: str
    tradeable: bool
    signal_adjustment: float | None
    signal_inputs: SignalInputs
    data_sources: DataSources
    status: str
    reason: str | None
    yes_bid: float | None
    yes_ask: float | None
    volume: float | None


class LiveForecaster:
    GENERAL_DISLOCATION_K = 0.05
    GENERAL_STRONG_MOMENTUM_MULTIPLIER = 0.5
    GENERAL_WEAK_MOMENTUM_MULTIPLIER = 1.25
    GENERAL_SPIKE_SPEED_MULTIPLIER = 1.0

    @staticmethod
    def _market_label(market: ActiveMarket) -> str:
        return f"{market.market_id} {market.market_type} {market.title}".upper()

    @classmethod
    def _market_tokens(cls, market: ActiveMarket) -> set[str]:
        return set(re.findall(r"[A-Z0-9]+", cls._market_label(market)))

    @classmethod
    def infer_market_type(cls, market: ActiveMarket) -> str:
        market_label = cls._market_label(market)
        tokens = cls._market_tokens(market)
        if {"BTC", "ETH", "CRYPTO"} & tokens:
            return "crypto"
        if {"WTI", "GOLD", "CRUDE", "SILVER", "COPPER"} & tokens:
            return "commodities"
        if " OIL " in f" {market_label} ":
            return "commodities"
        if {"FED", "CPI", "NFP", "UNEMP", "RECESSION", "GDP", "INFLATION", "FEDFUNDS"} & tokens:
            return "macro"
        return "general"

    @classmethod
    def infer_asset_class(cls, market: ActiveMarket) -> str:
        return cls.infer_market_type(market)

    @staticmethod
    def _clip_probability(value: float) -> float:
        return float(np.clip(value, 0.01, 0.99))

    @classmethod
    def _resolve_crypto_momentum(cls, market: ActiveMarket, crypto_signals: CryptoSignals) -> float | None:
        tokens = cls._market_tokens(market)
        if "BTC" in tokens:
            return crypto_signals.btc_momentum
        if "ETH" in tokens:
            return crypto_signals.eth_momentum
        return None

    @classmethod
    def _classify_general_regime(cls, momentum: float | None, rolling_std: float | None) -> str:
        if momentum is None or rolling_std is None or rolling_std <= 0.0:
            return "unknown"
        if abs(momentum) >= rolling_std:
            return "strong_momentum"
        return "weak_momentum"

    @classmethod
    def _regime_multiplier(cls, regime_classification: str | None) -> float:
        if regime_classification == "strong_momentum":
            return cls.GENERAL_STRONG_MOMENTUM_MULTIPLIER
        if regime_classification == "weak_momentum":
            return cls.GENERAL_WEAK_MOMENTUM_MULTIPLIER
        return 1.0

    @classmethod
    def _compute_deviation_speed(
        cls,
        market: ActiveMarket,
        current_deviation: float,
        as_of: datetime | None = None,
    ) -> float | None:
        if market.previous_deviation is None or market.last_snapshot_ts is None:
            return None
        reference_time = as_of or datetime.now(timezone.utc)
        elapsed_seconds = (reference_time - market.last_snapshot_ts).total_seconds()
        if elapsed_seconds <= 0.0:
            return None
        return (current_deviation - market.previous_deviation) / elapsed_seconds

    @classmethod
    def predict(
        cls,
        market: ActiveMarket,
        macro_signals: MacroSignals | None,
        crypto_signals: CryptoSignals | None,
        macro_status: str,
        crypto_status: str,
        as_of: datetime | None = None,
    ) -> InferenceOutput:
        market_type = cls.infer_market_type(market)
        asset_class = market_type
        data_sources = DataSources(kalshi="live", macro="not_required", crypto="not_required")
        signal_inputs = SignalInputs()

        if asset_class in {"macro", "commodities"}:
            data_sources.macro = macro_status
            if macro_signals is None:
                return InferenceOutput(
                    market_id=market.market_id,
                    title=market.title,
                    market_type=market_type,
                    asset_class=asset_class,
                    p_market=market.p_market,
                    p_model=None,
                    edge=None,
                    signal="insufficient_data",
                    tradeable=False,
                    signal_adjustment=None,
                    signal_inputs=signal_inputs,
                    data_sources=data_sources,
                    status="insufficient_data",
                    reason="macro_data_unavailable",
                    yes_bid=market.yes_bid,
                    yes_ask=market.yes_ask,
                    volume=market.volume,
                )
            signal_inputs.inflation_trend = macro_signals.inflation_trend
            signal_inputs.rate_trend = macro_signals.rate_trend

        if asset_class == "crypto":
            data_sources.crypto = crypto_status
            if crypto_signals is None:
                return InferenceOutput(
                    market_id=market.market_id,
                    title=market.title,
                    market_type=market_type,
                    asset_class=asset_class,
                    p_market=market.p_market,
                    p_model=None,
                    edge=None,
                    signal="insufficient_data",
                    tradeable=False,
                    signal_adjustment=None,
                    signal_inputs=signal_inputs,
                    data_sources=data_sources,
                    status="insufficient_data",
                    reason="crypto_data_unavailable",
                    yes_bid=market.yes_bid,
                    yes_ask=market.yes_ask,
                    volume=market.volume,
                )
            momentum = cls._resolve_crypto_momentum(market, crypto_signals)
            if momentum is None:
                return InferenceOutput(
                    market_id=market.market_id,
                    title=market.title,
                    market_type=market_type,
                    asset_class=asset_class,
                    p_market=market.p_market,
                    p_model=None,
                    edge=None,
                    signal="insufficient_data",
                    tradeable=False,
                    signal_adjustment=None,
                    signal_inputs=signal_inputs,
                    data_sources=data_sources,
                    status="insufficient_data",
                    reason="unsupported_crypto_asset",
                    yes_bid=market.yes_bid,
                    yes_ask=market.yes_ask,
                    volume=market.volume,
                )
            signal_inputs.momentum = momentum

        if asset_class == "general":
            if market.previous_p_market is not None:
                signal_inputs.momentum = market.p_market - market.previous_p_market
            signal_inputs.volatility = abs(market.p_market - 0.5)
            if market.rolling_mean_p_market is not None:
                signal_inputs.deviation = market.p_market - market.rolling_mean_p_market
                signal_inputs.rolling_std = market.rolling_std_p_market
                signal_inputs.deviation_speed = cls._compute_deviation_speed(
                    market,
                    signal_inputs.deviation,
                    as_of=as_of,
                )
                signal_inputs.regime_classification = cls._classify_general_regime(
                    momentum=signal_inputs.momentum,
                    rolling_std=signal_inputs.rolling_std,
                )
                threshold = float(signal_inputs.rolling_std or 0.0)
                speed_threshold = threshold * cls.GENERAL_SPIKE_SPEED_MULTIPLIER
                if (
                    threshold > 0.0
                    and signal_inputs.deviation_speed is not None
                    and abs(signal_inputs.deviation) > threshold
                    and abs(signal_inputs.deviation_speed) > speed_threshold
                ):
                    normalized_deviation = signal_inputs.deviation / threshold
                    regime_multiplier = cls._regime_multiplier(signal_inputs.regime_classification)
                    signal_inputs.dislocation_signal = -cls.GENERAL_DISLOCATION_K * normalized_deviation * regime_multiplier

        signal_adjustment = cls.compute_signal_adjustment(asset_class=asset_class, signal_inputs=signal_inputs)
        p_model = cls._clip_probability(market.p_market + signal_adjustment)
        edge = estimate_edge(p_model=p_model, p_market=market.p_market)
        return InferenceOutput(
            market_id=market.market_id,
            title=market.title,
            market_type=market_type,
            asset_class=asset_class,
            p_market=market.p_market,
            p_model=p_model,
            edge=edge,
            signal=edge.signal,
            tradeable=edge.tradeable,
            signal_adjustment=signal_adjustment,
            signal_inputs=signal_inputs,
            data_sources=data_sources,
            status="ok",
            reason=None,
            yes_bid=market.yes_bid,
            yes_ask=market.yes_ask,
            volume=market.volume,
        )

    @staticmethod
    def compute_signal_adjustment(asset_class: str, signal_inputs: SignalInputs) -> float:
        components = LiveForecaster.compute_signal_components(asset_class=asset_class, signal_inputs=signal_inputs)
        return float(sum(components.values()))

    @staticmethod
    def compute_signal_components(asset_class: str, signal_inputs: SignalInputs) -> dict[str, float]:
        inflation_trend = float(signal_inputs.inflation_trend or 0.0)
        rate_trend = float(signal_inputs.rate_trend or 0.0)
        momentum = float(signal_inputs.momentum or 0.0)
        volatility = float(signal_inputs.volatility or 0.0)
        dislocation_signal = float(signal_inputs.dislocation_signal or 0.0)
        if asset_class == "macro":
            return {
                "macro_component": 0.05 * inflation_trend - 0.05 * rate_trend,
                "momentum_component": 0.0,
                "volatility_component": 0.0,
                "dislocation_component": 0.0,
            }
        if asset_class == "crypto":
            return {
                "macro_component": 0.0,
                "momentum_component": 0.1 * momentum,
                "volatility_component": 0.0,
                "dislocation_component": 0.0,
            }
        if asset_class == "commodities":
            return {
                "macro_component": 0.03 * inflation_trend,
                "momentum_component": 0.0,
                "volatility_component": 0.0,
                "dislocation_component": 0.0,
            }
        if asset_class == "general" and signal_inputs.momentum is not None:
            return {
                "macro_component": 0.0,
                "momentum_component": 0.02 * momentum,
                "volatility_component": 0.01 * volatility,
                "dislocation_component": dislocation_signal,
            }
        return {
            "macro_component": 0.0,
            "momentum_component": 0.0,
            "volatility_component": 0.0,
            "dislocation_component": 0.0,
        }
