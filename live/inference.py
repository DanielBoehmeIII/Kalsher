from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import re
from typing import Callable, Protocol

import numpy as np

from data.crypto_client import CryptoSignals
from data.kalshi_client import ActiveMarket
from data.macro_client import MacroSignals
from data.providers.entertainment import parse_entertainment_contract
from evaluation.mispricing import EdgeEstimate, estimate_edge


class MarketDomain:
    CRYPTO = "crypto"
    MACRO = "macro/economics"
    COMMODITIES = "commodities"
    SPORTS = "sports"
    POLITICS = "politics/elections"
    CULTURE = "entertainment/culture"
    WEATHER = "weather/climate"
    FINANCIAL = "financial/markets"
    TECHNOLOGY = "technology/science"
    LEGAL_GEO = "legal/regulatory/geopolitical"
    UNKNOWN = "general/unknown"


@dataclass(slots=True)
class SignalInputs:
    inflation_trend: float | None = None
    rate_trend: float | None = None
    previous_p_market: float | None = None
    momentum: float | None = None
    volatility: float | None = None
    rolling_mean: float | None = None
    deviation: float | None = None
    deviation_speed: float | None = None
    rolling_std: float | None = None
    dislocation_signal: float | None = None
    regime_classification: str | None = None
    spread_cost: float | None = None
    uncertainty: float | None = None
    required_edge: float | None = None
    signal_strength: float | None = None
    prior_snapshot_count: int | None = None

    def to_dict(self) -> dict[str, float | str | None]:
        return asdict(self)


@dataclass(slots=True)
class DataSources:
    kalshi: str
    macro: str
    crypto: str
    snapshots: str = "not_required"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(slots=True)
class DomainSignal:
    domain: str
    model_name: str
    status: str
    adjustment: float
    confidence: float
    evidence_used: list[str]
    missing_evidence: list[str]
    explanation: str
    debug: dict[str, float | int | str | list[str] | None] | None = None


@dataclass(frozen=True, slots=True)
class DomainClassification:
    visible_category: str | None
    internal_domain: str
    category_mapping_reason: str
    category_reclassified: bool


@dataclass(frozen=True, slots=True)
class SportsMarketStructure:
    sport: str
    market_form: str
    participants: list[str]
    thresholds: list[str]
    side: str | None
    complexity_score: int
    legs_count: int
    parse_quality: float

    def to_debug(self) -> dict[str, float | int | str | list[str] | None]:
        return {
            "sport": self.sport,
            "sport_type": self.sport,
            "sports_form": self.market_form,
            "parsed_market_type": self.market_form,
            "participants": self.participants,
            "thresholds": self.thresholds,
            "stat_thresholds": self.thresholds,
            "side": self.side,
            "complexity_score": self.complexity_score,
            "legs_count": self.legs_count,
            "leg_count": self.legs_count,
            "parse_quality": self.parse_quality,
        }


@dataclass(slots=True)
class DomainModelContext:
    macro_signals: MacroSignals | None
    crypto_signals: CryptoSignals | None
    snapshot_features: dict[str, float | int | str | None]
    current_time: datetime
    source_statuses: dict[str, str]
    external_datasets: dict[str, object]
    config: dict[str, object]
    signal_inputs: SignalInputs
    compute_adjustment: Callable[[str, SignalInputs], float]
    crypto_momentum_resolver: Callable[[ActiveMarket, CryptoSignals], float | None]


class DomainModel(Protocol):
    domain: str
    required_sources: list[str]

    def supports(self, market: ActiveMarket) -> bool:
        ...

    def evaluate(self, market: ActiveMarket, context: DomainModelContext) -> DomainSignal:
        ...


class BaseDomainModel:
    domain = MarketDomain.UNKNOWN
    required_sources: list[str] = []

    @property
    def name(self) -> str:
        return self.__class__.__name__

    def supports(self, market: ActiveMarket) -> bool:
        return True

    def _missing_signal(self, missing_evidence: str, explanation: str) -> DomainSignal:
        return DomainSignal(
            domain=self.domain,
            model_name=self.name,
            status="model_missing",
            adjustment=0.0,
            confidence=0.0,
            evidence_used=[],
            missing_evidence=[missing_evidence],
            explanation=explanation,
        )

    @staticmethod
    def _label(market: ActiveMarket) -> str:
        tags = " ".join(market.tags or ())
        return (
            f"{market.market_id} {market.stable_id} {market.market_type} {market.title} "
            f"{market.subtitle or ''} {market.category or ''} {tags}"
        ).upper()

    @staticmethod
    def _tokens(label: str) -> set[str]:
        return set(re.findall(r"[A-Z0-9]+", label))

    @staticmethod
    def _thresholds(label: str) -> list[str]:
        patterns = [
            r"\b(?:ABOVE|BELOW|OVER|UNDER|AT LEAST|MORE THAN|LESS THAN|GREATER THAN)\s+\$?\d+(?:,\d{3})*(?:\.\d+)?%?",
            r"\$\d+(?:,\d{3})*(?:\.\d+)?[BMK]?\b",
            r"\b\d+(?:,\d{3})*(?:\.\d+)?%\b",
        ]
        values: list[str] = []
        for pattern in patterns:
            for match in re.findall(pattern, label):
                cleaned = re.sub(r"\s+", " ", match.strip())
                if cleaned not in values:
                    values.append(cleaned)
        return values

    @staticmethod
    def _direction(label: str) -> str | None:
        if re.search(r"\b(ABOVE|OVER|MORE THAN|GREATER THAN|AT LEAST|HIGHER)\b", label):
            return "above"
        if re.search(r"\b(BELOW|UNDER|LESS THAN|LOWER|FEWER THAN)\b", label):
            return "below"
        if re.search(r"\b(RISE|INCREASE|HIKE|RAISE|UP)\b", label):
            return "increase"
        if re.search(r"\b(FALL|DECREASE|CUT|LOWER|DOWN)\b", label):
            return "decrease"
        return None

    @staticmethod
    def _quote_quality(market: ActiveMarket) -> float:
        if not market.has_rankable_quote or market.yes_bid is None or market.yes_ask is None:
            return 0.0
        spread = max(float(market.yes_ask) - float(market.yes_bid), 0.0)
        spread_quality = max(0.0, 1.0 - spread / 0.20)
        volume_quality = min(1.0, max(0.10, float(market.volume or 0.0) / 2000.0))
        return min(spread_quality, volume_quality)

    def _debug_base(
        self,
        parsed_market_type: str,
        evidence_quality: float,
        adjustment_reason: str,
        missing_data_reason: str,
        confidence_rationale: str,
        extra: dict[str, float | int | str | list[str] | None] | None = None,
    ) -> dict[str, float | int | str | list[str] | None]:
        debug: dict[str, float | int | str | list[str] | None] = {
            "parsed_market_type": parsed_market_type,
            "evidence_quality": round(float(evidence_quality), 4),
            "adjustment_reason": adjustment_reason,
            "missing_data_reason": missing_data_reason,
            "confidence_rationale": confidence_rationale,
        }
        if extra:
            debug.update(extra)
        return debug


class MacroDomainModel(BaseDomainModel):
    domain = MarketDomain.MACRO
    required_sources = ["fred"]

    INDICATORS = {
        "cpi": {"CPI", "INFLATION"},
        "pce": {"PCE"},
        "fed_funds": {"FED", "FEDERAL", "FUNDS", "RATE", "RATES", "INTEREST"},
        "unemployment": {"UNEMPLOYMENT", "UNEMP", "UNRATE"},
        "jobs": {"JOBS", "PAYROLLS", "NFP"},
        "gdp": {"GDP"},
        "recession": {"RECESSION"},
        "treasury_yield": {"TREASURY", "YIELD", "YIELDS"},
        "mortgage_rate": {"MORTGAGE"},
        "retail_sales": {"RETAIL", "SALES"},
    }

    @classmethod
    def parse_market(cls, market: ActiveMarket) -> dict[str, float | int | str | list[str] | None]:
        label = cls._label(market)
        tokens = cls._tokens(label)
        indicator = "generic_macro"
        for candidate, keywords in cls.INDICATORS.items():
            if keywords & tokens:
                indicator = candidate
                break
        thresholds = cls._thresholds(label)
        return {
            "parsed_market_type": indicator,
            "indicator": indicator,
            "thresholds": thresholds,
            "direction": cls._direction(label),
        }

    def evaluate(self, market: ActiveMarket, context: DomainModelContext) -> DomainSignal:
        parsed = self.parse_market(market)
        if context.macro_signals is None:
            return DomainSignal(
                domain=self.domain,
                model_name=self.name,
                status="source_failed",
                adjustment=0.0,
                confidence=0.0,
                evidence_used=[],
                missing_evidence=["fred"],
                explanation="FRED macro signal unavailable for macro domain model.",
                debug=self._debug_base(
                    str(parsed["parsed_market_type"]),
                    0.0,
                    "no_adjustment",
                    "fred_unavailable",
                    "confidence is zero because FRED signals are unavailable",
                    parsed,
                ),
            )
        context.signal_inputs.inflation_trend = context.macro_signals.inflation_trend
        context.signal_inputs.rate_trend = context.macro_signals.rate_trend
        adjustment = context.compute_adjustment(self.domain, context.signal_inputs)
        evidence_quality = 0.45 if parsed["thresholds"] else 0.30
        return DomainSignal(
            domain=self.domain,
            model_name=self.name,
            status="active",
            adjustment=adjustment,
            confidence=min(max(abs(adjustment) / 0.10, 0.05), evidence_quality),
            evidence_used=["fred"],
            missing_evidence=[],
            explanation="Macro model used FRED inflation and rate trend signals.",
            debug=self._debug_base(
                str(parsed["parsed_market_type"]),
                evidence_quality,
                "fred_macro_trend_tilt",
                "",
                "confidence is capped because this is a broad macro trend hook, not a calibrated release model",
                {
                    **parsed,
                "inflation_trend": context.signal_inputs.inflation_trend,
                "rate_trend": context.signal_inputs.rate_trend,
                },
            ),
        )


class CommodityDomainModel(BaseDomainModel):
    domain = MarketDomain.COMMODITIES
    COMMODITY_KEYWORDS = {
        "oil": {"OIL", "WTI", "BRENT", "CRUDE", "BARREL"},
        "natural_gas": {"NATGAS", "NATURAL", "GAS"},
        "gasoline": {"GASOLINE", "GALLON"},
        "gold": {"GOLD"},
        "silver": {"SILVER"},
        "copper": {"COPPER"},
        "wheat": {"WHEAT"},
        "corn": {"CORN"},
        "soybeans": {"SOY", "SOYBEANS"},
        "electricity": {"ELECTRICITY", "POWER", "ENERGY"},
    }

    @classmethod
    def parse_market(cls, market: ActiveMarket) -> dict[str, float | int | str | list[str] | None]:
        label = cls._label(market)
        tokens = cls._tokens(label)
        commodity = "generic_commodity"
        for candidate, keywords in cls.COMMODITY_KEYWORDS.items():
            if keywords & tokens:
                commodity = candidate
                break
        form = "price_above_below" if cls._direction(label) or cls._thresholds(label) else "generic_commodity"
        if {"OPEC", "INVENTORY", "STOCKPILE", "PRODUCTION"} & tokens:
            form = "supply_inventory"
        return {
            "parsed_market_type": form,
            "commodity": commodity,
            "thresholds": cls._thresholds(label),
            "direction": cls._direction(label),
        }

    def evaluate(self, market: ActiveMarket, context: DomainModelContext) -> DomainSignal:
        parsed = self.parse_market(market)
        source = context.external_datasets.get("commodity_price_data")
        if isinstance(source, dict) and source.get("available") and parsed["thresholds"]:
            source_prob = source.get("probability")
            if isinstance(source_prob, int | float) and market.p_market is not None:
                adjustment = float(np.clip((float(source_prob) - market.p_market) * 0.20, -0.03, 0.03))
                return DomainSignal(
                    domain=self.domain,
                    model_name=self.name,
                    status="active",
                    adjustment=adjustment,
                    confidence=0.35,
                    evidence_used=["commodity_price_data"],
                    missing_evidence=[],
                    explanation="Commodity model used configured commodity price data against parsed contract threshold.",
                    debug=self._debug_base(
                        str(parsed["parsed_market_type"]),
                        0.70,
                        "commodity_price_threshold_compare",
                        "",
                        "confidence capped pending calibration",
                        {
                            **parsed,
                            "commodity_price": source.get("financial_price"),
                            "distance_to_threshold": source.get("distance_to_threshold"),
                            "provider_freshness": source.get("provider_freshness"),
                        },
                    ),
                )
        return DomainSignal(
            domain=self.domain,
            model_name=self.name,
            status="insufficient_data",
            adjustment=0.0,
            confidence=0.0,
            evidence_used=["kalshi_contract"],
            missing_evidence=["commodity_price_data"],
            explanation="Commodity contract parsed, but no direct commodity price data source is configured; FRED alone was not used to create an edge.",
            debug=self._debug_base(str(parsed["parsed_market_type"]), 0.10, "no_adjustment", "commodity_price_data_unavailable", "confidence is zero without direct commodity evidence", parsed),
        )


class CryptoDomainModel(BaseDomainModel):
    domain = MarketDomain.CRYPTO
    required_sources = ["coingecko"]

    @classmethod
    def parse_market(cls, market: ActiveMarket) -> dict[str, float | int | str | list[str] | None]:
        label = cls._label(market)
        tokens = cls._tokens(label)
        asset = "generic_crypto"
        if {"BTC", "BITCOIN"} & tokens:
            asset = "BTC"
        elif {"ETH", "ETHEREUM"} & tokens:
            asset = "ETH"
        elif "SOL" in tokens or "SOLANA" in tokens:
            asset = "SOL"
        elif "DOGE" in tokens or "DOGECOIN" in tokens:
            asset = "DOGE"
        if {"ETF", "APPROVAL", "SEC", "REGULATION", "BAN"} & tokens:
            form = "regulatory"
        elif cls._thresholds(label):
            form = "price_above_below"
        elif {"MARKET", "CAP", "DOMINANCE"} & tokens:
            form = "market_cap"
        else:
            form = "generic_crypto"
        return {
            "parsed_market_type": form,
            "asset": asset,
            "thresholds": cls._thresholds(label),
            "direction": cls._direction(label),
        }

    def evaluate(self, market: ActiveMarket, context: DomainModelContext) -> DomainSignal:
        parsed = self.parse_market(market)
        if context.crypto_signals is None:
            return DomainSignal(
                domain=self.domain,
                model_name=self.name,
                status="source_failed",
                adjustment=0.0,
                confidence=0.0,
                evidence_used=[],
                missing_evidence=["coingecko"],
                explanation="CoinGecko crypto signal unavailable for crypto domain model.",
                debug=self._debug_base(str(parsed["parsed_market_type"]), 0.0, "no_adjustment", "coingecko_unavailable", "confidence is zero because CoinGecko is unavailable", parsed),
            )
        momentum = context.crypto_momentum_resolver(market, context.crypto_signals)
        if momentum is None:
            return DomainSignal(
                domain=self.domain,
                model_name=self.name,
                status="insufficient_data",
                adjustment=0.0,
                confidence=0.0,
                evidence_used=[],
                missing_evidence=["coingecko_asset_mapping"],
                explanation="Crypto market did not map to a supported CoinGecko asset.",
                debug=self._debug_base(str(parsed["parsed_market_type"]), 0.0, "no_adjustment", "asset_mapping_unavailable", "confidence is zero without a supported CoinGecko asset", parsed),
            )
        if parsed["parsed_market_type"] == "regulatory":
            return DomainSignal(
                domain=self.domain,
                model_name=self.name,
                status="insufficient_data",
                adjustment=0.0,
                confidence=0.0,
                evidence_used=["kalshi_contract"],
                missing_evidence=["crypto_news", "regulatory_data"],
                explanation="Crypto regulatory/event market parsed; spot momentum was not used as evidence for a regulatory outcome.",
                debug=self._debug_base("regulatory", 0.10, "no_adjustment", "regulatory_data_unavailable", "confidence is zero without regulatory evidence", parsed),
            )
        threshold_value = self._first_numeric_threshold(parsed["thresholds"] if isinstance(parsed["thresholds"], list) else [])
        spot_price = self._spot_price(str(parsed["asset"]), context.crypto_signals)
        if parsed["parsed_market_type"] == "price_above_below" and threshold_value is not None and spot_price is not None and parsed["direction"] in {"above", "below"}:
            distance = spot_price - threshold_value
            if parsed["direction"] == "below":
                distance = -distance
            source_prob = 1.0 / (1.0 + np.exp(-(distance / max(abs(threshold_value) * 0.04, 1.0))))
            adjustment = float(np.clip((float(source_prob) - market.p_market) * 0.12, -0.025, 0.025))
            context.signal_inputs.momentum = momentum
            return DomainSignal(
                domain=self.domain,
                model_name=self.name,
                status="active",
                adjustment=adjustment,
                confidence=0.30,
                evidence_used=["coingecko"],
                missing_evidence=[],
                explanation="Crypto model used CoinGecko spot price and momentum for a parsed price-threshold contract.",
                debug=self._debug_base(
                    str(parsed["parsed_market_type"]),
                    0.55,
                    "coingecko_price_threshold_compare",
                    "",
                    "confidence is low because spot price is an uncalibrated proxy for a deadline contract",
                    {
                        **parsed,
                        "crypto_spot_price": spot_price,
                        "threshold": threshold_value,
                        "distance_to_threshold": round(distance, 6),
                        "external_prob": round(float(source_prob), 6),
                        "momentum": momentum,
                        "provider_freshness": context.crypto_signals.freshness,
                    },
                ),
            )
        context.signal_inputs.momentum = momentum
        adjustment = context.compute_adjustment(self.domain, context.signal_inputs)
        return DomainSignal(
            domain=self.domain,
            model_name=self.name,
            status="active",
            adjustment=adjustment,
            confidence=min(abs(adjustment) / 0.10, 1.0),
            evidence_used=["coingecko"],
            missing_evidence=[],
            explanation="Crypto model used CoinGecko asset momentum.",
            debug=self._debug_base(str(parsed["parsed_market_type"]), 0.45, "coingecko_asset_momentum", "", "confidence reflects uncalibrated momentum evidence only", {**parsed, "momentum": momentum}),
        )

    @staticmethod
    def _first_numeric_threshold(thresholds: list[str]) -> float | None:
        for threshold in thresholds:
            match = re.search(r"\$?(\d+(?:,\d{3})*(?:\.\d+)?)", threshold)
            if match:
                return float(match.group(1).replace(",", ""))
        return None

    @staticmethod
    def _spot_price(asset: str, signals: CryptoSignals) -> float | None:
        if asset == "BTC":
            return signals.btc_price
        if asset == "ETH":
            return signals.eth_price
        return None


class SportsDomainModel(BaseDomainModel):
    domain = MarketDomain.SPORTS
    MAX_ABS_ADJUSTMENT = 0.025
    WIDE_SPREAD = 0.15
    LOW_VOLUME = 10.0

    SPORT_KEYWORDS = {
        "basketball": {"NBA", "WNBA", "NCAAB", "BASKETBALL"},
        "football": {"NFL", "NCAAF", "FOOTBALL", "SUPERBOWL", "SUPER", "BOWL"},
        "baseball": {"MLB", "BASEBALL"},
        "hockey": {"NHL", "HOCKEY"},
        "soccer": {"SOCCER", "EPL", "MLS", "FIFA", "UEFA", "CHAMPIONS", "PREMIER"},
        "tennis": {"TENNIS", "ATP", "WTA"},
    }
    FORM_KEYWORDS = {
        "multi_game_parlay": {"PARLAY", "MULTIGAME", "MULTI", "LEG"},
        "player_prop": {"PLAYER", "POINT", "POINTS", "REBOUND", "REBOUNDS", "ASSIST", "ASSISTS", "GOAL", "GOALS", "HIT", "HITS", "STRIKEOUT", "STRIKEOUTS"},
        "spread": {"SPREAD", "COVER", "COVERS", "BY"},
        "over_under": {"OVER", "UNDER", "TOTAL"},
        "team_result": {"WIN", "WINS", "BEAT", "DEFEAT", "CHAMPION", "TITLE"},
    }
    STOP_PARTICIPANT_TOKENS = {
        "WILL", "THE", "A", "AN", "AND", "OR", "TO", "IN", "ON", "BY", "OVER", "UNDER", "YES", "NO",
        "TEAM", "PLAYER", "GAME", "MATCH", "SCORE", "WIN", "WINS", "BEAT", "GO", "HAVE", "GET", "MORE",
        "THAN", "AT", "LEAST", "ANY", "THIS", "THAT", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT",
        "NOV", "DEC", "JAN", "FEB", "MAR", "NBA", "NFL", "MLB", "NHL", "WNBA", "SOCCER", "TENNIS",
        "SPORT", "SPORTS", "PARLAY", "MULTIGAME", "POINT", "POINTS", "GOAL", "GOALS", "RUN", "RUNS",
    }

    def evaluate(self, market: ActiveMarket, context: DomainModelContext) -> DomainSignal:
        structure = self.parse_market(market)
        debug = structure.to_debug()
        debug.update(
            {
                "quote_spread": self._quote_spread(market),
                "rankable_quote": "true" if market.has_rankable_quote else "false",
                "volume": market.volume,
                "evidence_quality": 0.0,
                "adjustment_reason": "no_adjustment",
                "missing_data_reason": "external_sports_data_unavailable",
                "confidence_rationale": "confidence is based on parse quality, quote quality, liquidity, and whether a structural rule applied",
            }
        )
        evidence_used = ["sports_structure", "kalshi_quote"]
        missing_evidence = ["external_sports_data"]
        sports_evidence = context.external_datasets.get("sports_evidence")
        if isinstance(sports_evidence, dict):
            adapter_missing = sports_evidence.get("missing_evidence")
            if isinstance(adapter_missing, list) and adapter_missing:
                missing_evidence = ["external_sports_data", *[str(item) for item in adapter_missing]]
            source_prob = sports_evidence.get("implied_probability") or sports_evidence.get("external_prob") or sports_evidence.get("probability")
            if source_prob is None and isinstance(sports_evidence.get("sports_odds"), dict):
                odds_payload = sports_evidence.get("sports_odds")
                source_prob = odds_payload.get("implied_probability") or odds_payload.get("external_prob")  # type: ignore[union-attr]
            source_confidence = sports_evidence.get("confidence")
            if source_confidence is None and isinstance(sports_evidence.get("sports_odds"), dict):
                odds_payload = sports_evidence.get("sports_odds")
                source_confidence = odds_payload.get("match_confidence")  # type: ignore[union-attr]
            if isinstance(source_prob, int | float) and market.p_market is not None:
                confidence_value = float(source_confidence) if isinstance(source_confidence, int | float) else 0.25
                adjustment = float(np.clip((float(source_prob) - market.p_market) * 0.20, -0.03, 0.03))
                debug.update(
                    {
                        "evidence_quality": round(min(1.0, max(0.0, confidence_value)), 4),
                        "adjustment_reason": "external_sports_probability_compare",
                        "missing_data_reason": "",
                        "confidence_rationale": "confidence supplied by sports evidence adapter and capped pending calibration",
                        "sports_adapter_status": str(sports_evidence.get("source_status") or "unknown"),
                        "external_prob": round(float(source_prob), 6),
                        "provider_match_confidence": round(confidence_value, 4),
                        "provider_freshness": str(sports_evidence.get("provider_freshness") or ""),
                    }
                )
                return DomainSignal(
                    domain=self.domain,
                    model_name=self.name,
                    status="active",
                    adjustment=adjustment,
                    confidence=min(0.45, max(0.05, confidence_value)),
                    evidence_used=["sports_evidence", "kalshi_quote"],
                    missing_evidence=[],
                    explanation="Sports model used configured external sports evidence probability against the Kalshi market price.",
                    debug=debug,
                )

        if structure.parse_quality <= 0.0 or structure.market_form == "unknown_sports":
            return DomainSignal(
                domain=self.domain,
                model_name=self.name,
                status="insufficient_data",
                adjustment=0.0,
                confidence=0.0,
                evidence_used=evidence_used,
                missing_evidence=missing_evidence,
                explanation="Sports contract structure could not be parsed; no domain adjustment was applied.",
                debug=debug,
            )

        spread = self._quote_spread(market)
        quote_quality = self._quote_quality(market)
        debug["quote_quality"] = round(float(quote_quality), 4)
        debug["evidence_quality"] = round(float(structure.parse_quality * quote_quality), 4)
        if quote_quality <= 0.0:
            return DomainSignal(
                domain=self.domain,
                model_name=self.name,
                status="no_adjustment",
                adjustment=0.0,
                confidence=0.0,
                evidence_used=evidence_used,
                missing_evidence=missing_evidence,
                explanation="Sports structure parsed, but quote quality is too poor for a structural domain adjustment.",
                debug=debug,
            )

        adjustment, rule = self._structural_adjustment(market, structure, quote_quality)
        if adjustment == 0.0:
            return DomainSignal(
                domain=self.domain,
                model_name=self.name,
                status="no_adjustment",
                adjustment=0.0,
                confidence=max(0.05, min(0.20, structure.parse_quality * quote_quality * 0.20)),
                evidence_used=evidence_used,
                missing_evidence=missing_evidence,
                explanation=(
                    f"Sports structure parsed as {structure.market_form} with complexity "
                    f"{structure.complexity_score}; no conservative structural rule applied."
                ),
                debug=debug,
            )

        confidence = min(0.35, max(0.08, structure.parse_quality * quote_quality * 0.30))
        debug["rule"] = rule
        debug["adjustment_reason"] = rule
        debug["missing_data_reason"] = "external_sports_data_unavailable"
        return DomainSignal(
            domain=self.domain,
            model_name=self.name,
            status="active",
            adjustment=adjustment,
            confidence=confidence,
            evidence_used=evidence_used,
            missing_evidence=missing_evidence,
            explanation=f"SportsDomainModel v1 applied {rule}; no external team or player statistics were used.",
            debug=debug,
        )

    @classmethod
    def parse_market(cls, market: ActiveMarket) -> SportsMarketStructure:
        label = cls._label(market)
        tokens = set(re.findall(r"[A-Z0-9]+", label))
        sport = cls._infer_sport(tokens, label)
        market_form = cls._infer_market_form(tokens, label)
        thresholds = cls._extract_thresholds(label)
        participants = cls._extract_participants(market)
        side = cls._infer_side(tokens, label)
        legs_count = cls._legs_count(label)
        complexity_score = cls._complexity_score(label, legs_count, thresholds)
        parse_quality = cls._parse_quality(sport, market_form, participants, thresholds)
        return SportsMarketStructure(
            sport=sport,
            market_form=market_form,
            participants=participants,
            thresholds=thresholds,
            side=side,
            complexity_score=complexity_score,
            legs_count=legs_count,
            parse_quality=parse_quality,
        )

    @staticmethod
    def _label(market: ActiveMarket) -> str:
        tags = " ".join(market.tags or ())
        return (
            f"{market.market_id} {market.title} {market.subtitle or ''} "
            f"{market.category or ''} {tags}"
        ).upper()

    @classmethod
    def _infer_sport(cls, tokens: set[str], label: str) -> str:
        compact = re.sub(r"[^A-Z0-9]+", "", label)
        ticker_map = {
            "KXNBA": "basketball",
            "KXNFL": "football",
            "KXMLB": "baseball",
            "KXNHL": "hockey",
        }
        for prefix, sport in ticker_map.items():
            if prefix in compact:
                return sport
        for sport, keywords in cls.SPORT_KEYWORDS.items():
            if keywords & tokens:
                return sport
        if {"SPORT", "SPORTS", "PARLAY", "TEAM", "PLAYER", "GAME", "MATCH"} & tokens:
            return "generic_sports"
        return "generic_sports"

    @classmethod
    def _infer_market_form(cls, tokens: set[str], label: str) -> str:
        if "CROSSCATEGORY" in label and re.search(r"\b(AND|,|YES|NO)\b.*\b(WIN|OVER|UNDER|SCORE|BEAT|\d+\+)\b", label):
            return "cross_category_parlay"
        if ({"PARLAY", "MULTIGAME"} & tokens) or re.search(r"\b(AND|,)\b.*\b(WIN|OVER|UNDER|SCORE|BEAT|\d+\+)\b", label):
            return "multi_leg_parlay"
        if (
            {"PLAYER"} & tokens
            or re.search(r":\s*\d+(?:\.\d+)?\+", label)
            or ({"POINT", "POINTS", "REBOUND", "REBOUNDS", "ASSIST", "ASSISTS", "HIT", "HITS"} & tokens and "TEAM" not in tokens)
        ):
            return "player_prop"
        if {"SPREAD", "COVER", "COVERS"} & tokens or re.search(r"\bWINS?\s+BY\s+(OVER\s+)?\d", label):
            return "spread"
        if {"OVER", "UNDER", "TOTAL"} & tokens:
            return "over_under"
        if {"TOURNAMENT", "CHAMPIONSHIP", "CHAMPION", "TITLE", "MASTERS"} & tokens:
            return "tournament/outright"
        if {"WIN", "WINS", "BEAT", "DEFEAT", "CHAMPION"} & tokens:
            return "single_game_result"
        if {"SPORT", "SPORTS", "GAME", "MATCH", "TEAM", "PLAYER"} & tokens:
            return "unknown_sports"
        return "unknown_sports"

    @staticmethod
    def _extract_thresholds(label: str) -> list[str]:
        patterns = [
            r"\b(?:OVER|UNDER|ABOVE|BELOW|AT LEAST|MORE THAN|FEWER THAN)\s+\d+(?:\.\d+)?\+?",
            r"\b\d+(?:\.\d+)?\+",
            r"\bBY\s+(?:OVER\s+)?\d+(?:\.\d+)?",
        ]
        thresholds: list[str] = []
        for pattern in patterns:
            for match in re.findall(pattern, label):
                value = re.sub(r"\s+", " ", match.strip())
                if value not in thresholds:
                    thresholds.append(value)
        return thresholds

    @classmethod
    def _extract_participants(cls, market: ActiveMarket) -> list[str]:
        text = f"{market.title} {market.subtitle or ''}"
        candidates = re.findall(r"\b[A-Z][A-Za-z.'-]*(?:\s+[A-Z][A-Za-z.'-]*){0,3}\b", text)
        participants: list[str] = []
        for candidate in candidates:
            tokens = [token.upper().strip(".") for token in re.findall(r"[A-Za-z0-9]+", candidate)]
            while tokens and tokens[0] in cls.STOP_PARTICIPANT_TOKENS:
                tokens.pop(0)
            if not tokens or all(token in cls.STOP_PARTICIPANT_TOKENS for token in tokens):
                continue
            candidate_parts = candidate.split()
            cleaned = " ".join(candidate_parts[-len(tokens):])
            if cleaned and cleaned not in participants:
                participants.append(cleaned)
        return participants[:8]

    @staticmethod
    def _infer_side(tokens: set[str], label: str) -> str | None:
        if "YES" in tokens:
            return "yes"
        if "NO" in tokens:
            return "no"
        if re.search(r"\bWILL\b", label):
            return "yes"
        return None

    @staticmethod
    def _legs_count(label: str) -> int:
        separators = len(re.findall(r"\bAND\b|,|;", label))
        parlay_hint = 1 if "PARLAY" in label or "MULTIGAME" in label else 0
        return max(1, separators + 1 + parlay_hint)

    @staticmethod
    def _complexity_score(label: str, legs_count: int, thresholds: list[str]) -> int:
        condition_count = len(re.findall(r"\b(AND|OR|IF|EITHER|BOTH|ALL|PARLAY|MULTIGAME|OVER|UNDER|BY)\b", label))
        return min(10, max(1, legs_count + condition_count + len(thresholds)))

    @staticmethod
    def _parse_quality(sport: str, market_form: str, participants: list[str], thresholds: list[str]) -> float:
        score = 0.20
        if sport != "generic_sports":
            score += 0.20
        if market_form != "unknown_sports":
            score += 0.30
        if participants:
            score += 0.15
        if thresholds:
            score += 0.15
        return min(score, 1.0)

    @staticmethod
    def _quote_spread(market: ActiveMarket) -> float | None:
        if market.yes_bid is None or market.yes_ask is None:
            return None
        return max(float(market.yes_ask) - float(market.yes_bid), 0.0)

    @classmethod
    def _quote_quality(cls, market: ActiveMarket) -> float:
        spread = cls._quote_spread(market)
        if not market.has_rankable_quote or spread is None or spread >= cls.WIDE_SPREAD:
            return 0.0
        spread_quality = max(0.0, 1.0 - spread / cls.WIDE_SPREAD)
        volume = float(market.volume or 0.0)
        volume_quality = 0.35 if volume < cls.LOW_VOLUME else min(1.0, 0.50 + volume / 2000.0)
        return min(spread_quality, volume_quality)

    @classmethod
    def _structural_adjustment(
        cls,
        market: ActiveMarket,
        structure: SportsMarketStructure,
        quote_quality: float,
    ) -> tuple[float, str]:
        p_market = market.p_market
        if p_market is None or structure.complexity_score < 5 or structure.legs_count < 2:
            return 0.0, "no_rule"
        liquidity_scale = max(0.25, min(1.0, quote_quality))
        complexity_scale = min(1.0, (structure.complexity_score - 4) / 6.0)
        if p_market > 0.75:
            raw = -(0.006 + 0.012 * ((p_market - 0.75) / 0.24) + 0.007 * complexity_scale)
            adjustment = max(-cls.MAX_ABS_ADJUSTMENT, raw * liquidity_scale)
            return round(float(adjustment), 6), "complex_high_probability_parlay_mean_reversion"
        if p_market < 0.03 and quote_quality >= 0.50:
            raw = 0.004 + 0.006 * complexity_scale
            adjustment = min(cls.MAX_ABS_ADJUSTMENT, raw * liquidity_scale)
            return round(float(adjustment), 6), "complex_low_probability_parlay_tail_floor"
        return 0.0, "no_rule"


class ContractTemplateDomainModel(BaseDomainModel):
    missing_source = "external_domain_data"
    domain_label = "domain"
    subtype_rules: dict[str, set[str]] = {}

    @classmethod
    def parse_market(cls, market: ActiveMarket) -> dict[str, float | int | str | list[str] | None]:
        label = cls._label(market)
        tokens = cls._tokens(label)
        parsed_type = f"generic_{cls.domain_label.lower().replace(' ', '_')}"
        for candidate, keywords in cls.subtype_rules.items():
            if keywords & tokens:
                parsed_type = candidate
                break
        entities = cls._extract_entities(market)
        thresholds = cls._thresholds(label)
        return {
            "parsed_market_type": parsed_type,
            "entities": entities,
            "thresholds": thresholds,
            "direction": cls._direction(label),
        }

    @staticmethod
    def _extract_entities(market: ActiveMarket) -> list[str]:
        text = f"{market.title} {market.subtitle or ''}"
        candidates = re.findall(r"\b[A-Z][A-Za-z0-9&.'-]*(?:\s+[A-Z][A-Za-z0-9&.'-]*){0,3}\b", text)
        stop = {"Will", "The", "A", "An", "Yes", "No", "Over", "Under", "Above", "Below"}
        entities: list[str] = []
        for candidate in candidates:
            cleaned = " ".join(part for part in candidate.split() if part not in stop)
            if cleaned and cleaned not in entities:
                entities.append(cleaned)
        return entities[:8]

    def evaluate(self, market: ActiveMarket, context: DomainModelContext) -> DomainSignal:
        parsed = self.parse_market(market)
        quality = 0.20 + (0.10 if parsed["entities"] else 0.0) + (0.10 if parsed["thresholds"] else 0.0)
        if not market.title or market.p_market is None:
            return DomainSignal(
                domain=self.domain,
                model_name=self.name,
                status="insufficient_data",
                adjustment=0.0,
                confidence=0.0,
                evidence_used=[],
                missing_evidence=[self.missing_source],
                explanation=f"{self.domain_label} template lacks enough contract data; no domain adjustment was applied.",
                debug=self._debug_base(
                    str(parsed["parsed_market_type"]),
                    0.0,
                    "no_adjustment",
                    f"{self.missing_source}_unavailable",
                    "confidence is zero because the contract or quote is incomplete",
                    parsed,
                ),
            )
        source_key = self.missing_source
        external_source = context.external_datasets.get(source_key)
        if isinstance(external_source, dict):
            source_prob = external_source.get("probability")
            if isinstance(source_prob, int | float) and market.p_market is not None:
                adjustment = float(np.clip((float(source_prob) - market.p_market) * 0.20, -0.03, 0.03))
                return DomainSignal(
                    domain=self.domain,
                    model_name=self.name,
                    status="active",
                    adjustment=adjustment,
                    confidence=0.30,
                    evidence_used=[source_key],
                    missing_evidence=[],
                    explanation=f"{self.domain_label} model used configured external probability evidence for the parsed contract type.",
                    debug=self._debug_base(
                        str(parsed["parsed_market_type"]),
                        0.65,
                        "external_probability_compare",
                        "",
                        "confidence capped pending calibration",
                        {
                            **parsed,
                            "external_prob": round(float(source_prob), 6),
                            "provider_freshness": external_source.get("provider_freshness"),
                            "provider_status": external_source.get("source_status"),
                        },
                    ),
                )
            article_count = external_source.get("article_count")
            if isinstance(article_count, int | float):
                adapter_missing = external_source.get("missing_evidence")
                missing = [self.missing_source]
                if isinstance(adapter_missing, list) and adapter_missing:
                    missing = [str(item) for item in adapter_missing]
                return DomainSignal(
                    domain=self.domain,
                    model_name=self.name,
                    status="no_adjustment",
                    adjustment=0.0,
                    confidence=0.10 if article_count else 0.03,
                    evidence_used=[source_key, "kalshi_contract"],
                    missing_evidence=missing,
                    explanation=f"{self.domain_label} model used provider news/context evidence, but did not convert news volume into a strong probability.",
                    debug=self._debug_base(
                        str(parsed["parsed_market_type"]),
                        0.25 if article_count else 0.10,
                        "news_context_no_probability",
                        f"{self.missing_source}_probability_unavailable",
                        "news context is weak evidence and is not treated as an authoritative outcome source",
                        {
                            **parsed,
                            "article_count": int(article_count),
                            "source_count": external_source.get("source_count"),
                            "query_used": external_source.get("query_used"),
                            "provider_freshness": external_source.get("provider_freshness"),
                        },
                    ),
                )
        return DomainSignal(
            domain=self.domain,
            model_name=self.name,
            status="no_adjustment",
            adjustment=0.0,
            confidence=0.05 if quality > 0.0 else 0.0,
            evidence_used=["kalshi_contract"],
            missing_evidence=[self.missing_source],
            explanation=(
                f"{self.domain_label} template parsed only Kalshi contract and quote structure; "
                "no conservative domain adjustment rule is available."
            ),
            debug=self._debug_base(
                str(parsed["parsed_market_type"]),
                quality,
                "no_adjustment",
                f"{self.missing_source}_unavailable",
                "confidence is minimal because only contract structure was available",
                {**parsed, "template": "contract_structure_v0"},
            ),
        )


class PoliticsDomainModel(ContractTemplateDomainModel):
    domain = MarketDomain.POLITICS
    missing_source = "polling_data"
    domain_label = "Politics"
    subtype_rules = {
        "presidential": {"PRESIDENT", "PRESIDENTIAL", "ELECTORAL"},
        "senate": {"SENATE", "SENATOR"},
        "house": {"HOUSE", "CONGRESS", "CONGRESSIONAL"},
        "governor": {"GOVERNOR", "GUBERNATORIAL"},
        "mayor": {"MAYOR", "MAYORAL"},
        "primary": {"PRIMARY", "CAUCUS", "NOMINEE", "NOMINATION"},
        "approval": {"APPROVAL", "POLL"},
        "policy_vote": {"BALLOT", "REFERENDUM", "VOTE", "BILL"},
        "debate_event": {"DEBATE"},
    }


class EntertainmentCultureDomainModel(ContractTemplateDomainModel):
    domain = MarketDomain.CULTURE
    missing_source = "culture_news_data"
    domain_label = "Culture"
    subtype_rules = {
        "awards": {"OSCAR", "OSCARS", "GRAMMY", "GRAMMYS", "EMMY", "EMMYS", "AWARD", "AWARDS"},
        "music": {"MUSIC", "ALBUM", "SONG", "BILLBOARD", "ARTIST", "TOUR", "SPOTIFY", "STREAM", "STREAMS"},
        "film": {"FILM", "MOVIE", "BOX", "OFFICE", "BOXOFFICE"},
        "streaming": {"STREAMING", "STREAM", "STREAMS", "NETFLIX", "DISNEY", "HBO", "YOUTUBE"},
        "celebrity": {"CELEBRITY", "TAYLOR", "SWIFT", "TRAVIS", "KELCE"},
        "social_media": {"TIKTOK", "INSTAGRAM", "YOUTUBE", "TWITTER", "X", "REDDIT", "HASHTAG", "TREND", "TRENDING", "MENTIONS"},
    }

    def evaluate(self, market: ActiveMarket, context: DomainModelContext) -> DomainSignal:
        parsed = self.parse_market(market)
        contract = parse_entertainment_contract(market)
        parsed_payload = contract.model_dump()
        source_key = self.missing_source
        external_source = context.external_datasets.get(source_key)
        if isinstance(external_source, dict):
            provider_statuses = external_source.get("entertainment_provider_statuses") or external_source.get("provider_statuses") or {}
            direct_metric_value = external_source.get("direct_metric_value")
            direct_metric_name = external_source.get("direct_metric_name")
            direct_metric_provider = external_source.get("direct_metric_provider")
            if (
                contract.threshold_value is not None
                and contract.metric in {"views", "followers", "streams"}
                and direct_metric_name == contract.metric
                and isinstance(direct_metric_value, int | float)
                and market.p_market is not None
            ):
                observed = float(direct_metric_value)
                threshold = float(contract.threshold_value)
                distance = (observed - threshold) / max(threshold, 1.0)
                if contract.comparison in {"below"}:
                    distance *= -1
                adjustment = float(np.clip(distance * 0.02, -0.02, 0.02))
                return DomainSignal(
                    domain=self.domain,
                    model_name=self.name,
                    status="active",
                    adjustment=adjustment,
                    confidence=0.28,
                    evidence_used=[source_key, str(direct_metric_provider or "direct_metric_provider")],
                    missing_evidence=[],
                    explanation="Entertainment model compared a direct provider metric with the parsed contract threshold.",
                    debug=self._debug_base(
                        str(parsed["parsed_market_type"]),
                        0.70,
                        "direct_metric_threshold_compare",
                        "",
                        "confidence is capped because direct metrics are not a full probability forecast",
                        {
                            **parsed,
                            "parsed_entertainment_form": parsed_payload,
                            "entertainment_vertical": contract.vertical,
                            "entertainment_metric": contract.metric,
                            "entertainment_platform": contract.platform,
                            "entertainment_entity": contract.entity_name,
                            "entertainment_evidence_status": "direct_metric_available",
                            "entertainment_missing_reason": "",
                            "entertainment_adjustment_components": [f"{direct_metric_name}:{observed}", f"threshold:{threshold}"],
                            "entertainment_provider_statuses": provider_statuses,
                            "direct_metric_provider": direct_metric_provider,
                            "direct_metric_value": observed,
                        },
                    ),
                )
            contract_missing_reason = contract.missing_reason
            if contract.metric == "box_office":
                contract_missing_reason = "box_office_provider_missing"
            elif contract.metric == "award_win":
                contract_missing_reason = "awards_probability_provider_missing"
            elif contract.metric in {"chart_rank", "streams"}:
                contract_missing_reason = "chart_stream_provider_missing"
            elif contract.metric in {"mentions", "followers"}:
                contract_missing_reason = "context_only_without_calibrated_social_baseline"
            source_prob = external_source.get("probability")
            if isinstance(source_prob, int | float) and market.p_market is not None:
                adjustment = float(np.clip((float(source_prob) - market.p_market) * 0.20, -0.03, 0.03))
                return DomainSignal(
                    domain=self.domain,
                    model_name=self.name,
                    status="active",
                    adjustment=adjustment,
                    confidence=0.30,
                    evidence_used=[source_key],
                    missing_evidence=[],
                    explanation="Culture model used configured external probability evidence for the parsed entertainment contract.",
                    debug=self._debug_base(
                        str(parsed["parsed_market_type"]),
                        0.65,
                        "external_probability_compare",
                        "",
                        "confidence capped pending calibration",
                        {
                            **parsed,
                            "parsed_entertainment_form": parsed_payload,
                            "entertainment_vertical": contract.vertical,
                            "entertainment_metric": contract.metric,
                            "entertainment_platform": contract.platform,
                            "entertainment_entity": contract.entity_name,
                            "entertainment_evidence_status": "external_probability_available",
                            "entertainment_missing_reason": "",
                            "entertainment_adjustment_components": ["external_probability"],
                            "entertainment_provider_statuses": provider_statuses,
                            "external_prob": round(float(source_prob), 6),
                            "provider_freshness": external_source.get("provider_freshness"),
                            "provider_status": external_source.get("source_status"),
                        },
                    ),
                )
            catalog_count = external_source.get("catalog_match_count")
            social_mentions = external_source.get("social_mentions")
            attention_score = external_source.get("attention_score")
            article_count = external_source.get("article_count")
            if any(isinstance(value, int | float) for value in (catalog_count, social_mentions, attention_score, article_count)):
                missing_payload = external_source.get("missing_evidence")
                missing = [str(item) for item in missing_payload] if isinstance(missing_payload, list) else [source_key]
                quality = 0.10
                if isinstance(attention_score, int | float):
                    quality = min(0.35, 0.10 + float(attention_score) * 0.50)
                elif isinstance(catalog_count, int | float) or isinstance(social_mentions, int | float):
                    quality = 0.20
                evidence_used = [source_key, "kalshi_contract"]
                if isinstance(catalog_count, int | float) and catalog_count > 0:
                    evidence_used.append("entertainment_catalog")
                if isinstance(social_mentions, int | float) and social_mentions > 0:
                    evidence_used.append("social_trend_data")
                if isinstance(article_count, int | float) and article_count > 0:
                    evidence_used.append("news_context")
                return DomainSignal(
                    domain=self.domain,
                    model_name=self.name,
                    status="no_adjustment",
                    adjustment=0.0,
                    confidence=0.12 if quality > 0.10 else 0.05,
                    evidence_used=evidence_used,
                    missing_evidence=sorted(set([*missing, contract_missing_reason or source_key])),
                    explanation=(
                        "Culture model used entertainment open-data context, but did not convert catalog, news, or social volume "
                        "into a probability without a calibrated outcome-specific provider."
                    ),
                    debug=self._debug_base(
                        str(parsed["parsed_market_type"]),
                        quality,
                        "entertainment_context_no_probability",
                        "calibrated_entertainment_probability_unavailable",
                        "catalog/news/social context is treated as weak context, not an authoritative outcome probability",
                        {
                            **parsed,
                            "parsed_entertainment_form": parsed_payload,
                            "entertainment_vertical": contract.vertical,
                            "entertainment_metric": contract.metric,
                            "entertainment_platform": contract.platform,
                            "entertainment_entity": contract.entity_name,
                            "entertainment_evidence_status": "context_only",
                            "entertainment_missing_reason": contract_missing_reason,
                            "entertainment_adjustment_components": [],
                            "entertainment_provider_statuses": provider_statuses,
                            "catalog_match_count": catalog_count,
                            "social_mentions": social_mentions,
                            "attention_score": attention_score,
                            "article_count": article_count,
                            "query_used": external_source.get("query_used") or external_source.get("entertainment_query"),
                            "provider_status": external_source.get("source_status"),
                            "entertainment_status": external_source.get("entertainment_status"),
                            "news_status": external_source.get("news_status"),
                            "provider_freshness": external_source.get("provider_freshness"),
                        },
                    ),
                )
        return super().evaluate(market, context)


CultureDomainModel = EntertainmentCultureDomainModel


class WeatherDomainModel(ContractTemplateDomainModel):
    domain = MarketDomain.WEATHER
    missing_source = "weather_data"
    domain_label = "Weather"
    subtype_rules = {
        "temperature": {"TEMPERATURE", "TEMP", "HIGH", "LOW", "DEGREES"},
        "rain": {"RAIN", "RAINFALL", "PRECIPITATION"},
        "snow": {"SNOW", "SNOWFALL"},
        "hurricane": {"HURRICANE", "LANDFALL", "TROPICAL"},
        "storm": {"STORM", "TORNADO", "WIND"},
        "air_quality": {"AQI", "SMOKE", "AIR", "QUALITY"},
        "wildfire": {"WILDFIRE", "FIRE"},
        "climate": {"CLIMATE"},
    }


class FinancialDomainModel(ContractTemplateDomainModel):
    domain = MarketDomain.FINANCIAL
    missing_source = "financial_market_data"
    domain_label = "Financial"
    subtype_rules = {
        "index_close": {"SP", "SPY", "S&P", "NASDAQ", "QQQ", "DOW", "RUSSELL", "INDEX"},
        "stock_price": {"STOCK", "SHARES", "TESLA", "NVDA", "NVIDIA", "APPLE", "AAPL", "MICROSOFT", "MSFT"},
        "earnings": {"EARNINGS", "REVENUE", "EPS", "PROFIT"},
        "market_cap": {"MARKET", "CAP", "VALUATION"},
        "ipo": {"IPO", "PUBLIC"},
        "company_event": {"MERGER", "ACQUISITION", "CEO", "BANKRUPTCY"},
    }


class TechnologyScienceDomainModel(ContractTemplateDomainModel):
    domain = MarketDomain.TECHNOLOGY
    missing_source = "tech_news_data"
    domain_label = "Technology/Science"
    subtype_rules = {
        "ai": {"AI", "ARTIFICIAL", "INTELLIGENCE", "CHATGPT", "OPENAI", "LLM", "MODEL"},
        "space": {"SPACE", "SPACEX", "NASA", "ROCKET", "LAUNCH", "SATELLITE", "STARSHIP"},
        "medicine": {"MEDICINE", "MEDICAL", "DRUG", "FDA", "VACCINE", "PHARMA", "CLINICAL"},
        "biotech": {"BIOTECH", "GENE", "GENETIC", "CRISPR", "TRIAL"},
        "product_launch": {"PRODUCT", "LAUNCH", "IPHONE", "ANDROID", "APP", "STORE"},
        "rankings": {"RANK", "RANKING", "DOWNLOAD", "APPSTORE", "PLAYSTORE"},
        "scientific_milestone": {"SCIENCE", "SCIENTIFIC", "RESEARCH", "DISCOVERY", "MILESTONE"},
        "semiconductors": {"CHIP", "CHIPS", "SEMICONDUCTOR", "SEMICONDUCTORS", "GPU", "NVIDIA", "NVDA"},
        "cloud_compute": {"CLOUD", "COMPUTE", "DATACENTER", "DATA", "CENTER"},
        "robotics": {"ROBOT", "ROBOTICS", "DRONE", "AUTONOMOUS"},
        "cybersecurity": {"CYBER", "CYBERSECURITY", "HACK", "HACKED", "BREACH", "RANSOMWARE"},
    }

    @staticmethod
    def _missing_sources_for_type(parsed_market_type: str) -> list[str]:
        if parsed_market_type in {"medicine", "biotech", "scientific_milestone"}:
            return ["scientific_data", "tech_news_data"]
        if parsed_market_type in {"product_launch", "rankings"}:
            return ["product_data", "tech_news_data"]
        if parsed_market_type in {"semiconductors", "cloud_compute"}:
            return ["company_data", "tech_news_data"]
        return ["tech_news_data"]

    def evaluate(self, market: ActiveMarket, context: DomainModelContext) -> DomainSignal:
        parsed = self.parse_market(market)
        parsed_type = str(parsed["parsed_market_type"])
        missing_sources = self._missing_sources_for_type(parsed_type)
        tokens = self._tokens(self._label(market))
        if {"NVIDIA", "NVDA", "APPLE", "AAPL", "MICROSOFT", "MSFT", "TESLA"} & tokens and "company_data" not in missing_sources:
            missing_sources.append("company_data")
        if {"PRODUCT", "LAUNCH", "APP", "STORE", "APPSTORE"} & tokens and "product_data" not in missing_sources:
            missing_sources.append("product_data")
        quality = 0.20 + (0.10 if parsed["entities"] else 0.0) + (0.10 if parsed["thresholds"] else 0.0)
        return DomainSignal(
            domain=self.domain,
            model_name=self.name,
            status="no_adjustment",
            adjustment=0.0,
            confidence=0.05 if market.title and market.p_market is not None else 0.0,
            evidence_used=["kalshi_contract"] if market.title else [],
            missing_evidence=missing_sources,
            explanation=(
                "Technology/science template parsed only Kalshi contract structure; "
                "no domain adjustment is applied without independent technology, product, company, or scientific evidence."
            ),
            debug=self._debug_base(
                parsed_type,
                quality,
                "no_adjustment",
                ",".join(f"{source}_unavailable" for source in missing_sources),
                "confidence is minimal because no independent technology/science evidence was available",
                {**parsed, "template": "technology_science_shell_v0"},
            ),
        )


class LegalGeoDomainModel(ContractTemplateDomainModel):
    domain = MarketDomain.LEGAL_GEO
    missing_source = "legal_geo_news_data"
    domain_label = "Legal/Geo"
    subtype_rules = {
        "court_case": {"COURT", "SUPREME", "RULING", "LAWSUIT", "JUDGE"},
        "criminal_case": {"INDICTMENT", "CONVICTION", "TRIAL", "GUILTY"},
        "regulation": {"REGULATION", "REGULATORY", "AGENCY", "SEC", "FTC", "FDA", "BAN", "APPROVAL"},
        "legislation": {"BILL", "LAW", "CONGRESS", "SENATE", "HOUSE", "SIGNED"},
        "sanctions": {"SANCTION", "SANCTIONS"},
        "war_conflict": {"WAR", "CEASEFIRE", "INVASION", "MISSILE", "TREATY"},
        "geopolitical_event": {"NATO", "UN", "CHINA", "RUSSIA", "UKRAINE", "ISRAEL", "IRAN"},
    }


class UnknownDomainModel(BaseDomainModel):
    domain = MarketDomain.UNKNOWN

    def evaluate(self, market: ActiveMarket, context: DomainModelContext) -> DomainSignal:
        return DomainSignal(
            domain=self.domain,
            model_name=self.name,
            status="model_missing",
            adjustment=0.0,
            confidence=0.0,
            evidence_used=[],
            missing_evidence=["unknown_domain_model_missing"],
            explanation="Market could not be confidently classified; only snapshot and microstructure adjustments may apply.",
            debug=self._debug_base(
                "unknown",
                0.0,
                "no_adjustment",
                "unknown_domain_model_missing",
                "confidence is zero because the classifier did not identify a supported domain",
                {"title_tokens": sorted(self._tokens(self._label(market)))[:20]},
            ),
        )


class DomainModelRegistry:
    def __init__(self, models: list[DomainModel] | None = None) -> None:
        configured_models = models or [
            CryptoDomainModel(),
            MacroDomainModel(),
            CommodityDomainModel(),
            SportsDomainModel(),
            PoliticsDomainModel(),
            CultureDomainModel(),
            WeatherDomainModel(),
            FinancialDomainModel(),
            TechnologyScienceDomainModel(),
            LegalGeoDomainModel(),
            UnknownDomainModel(),
        ]
        self._unknown_model = UnknownDomainModel()
        self._models: dict[str, DomainModel] = {
            model.domain: model for model in configured_models
        }
        self._models.update(
            {
                "rates": self._models[MarketDomain.MACRO],
                "inflation": self._models[MarketDomain.MACRO],
                "macro/rates/inflation": self._models[MarketDomain.MACRO],
                "macro/rates/inflation/economics": self._models[MarketDomain.MACRO],
                "macro": self._models[MarketDomain.MACRO],
                "economics": self._models[MarketDomain.MACRO],
                "financial": self._models[MarketDomain.FINANCIAL],
                "stocks": self._models[MarketDomain.FINANCIAL],
                "tech": self._models[MarketDomain.TECHNOLOGY],
                "science": self._models[MarketDomain.TECHNOLOGY],
                "legal": self._models[MarketDomain.LEGAL_GEO],
                "geopolitics": self._models[MarketDomain.LEGAL_GEO],
                "general": self._unknown_model,
            }
        )

    def get(self, domain: str | None) -> DomainModel:
        return self._models.get(domain or MarketDomain.UNKNOWN, self._unknown_model)

    def evaluate(
        self,
        domain: str | None,
        market: ActiveMarket,
        context: DomainModelContext,
    ) -> DomainSignal:
        model = self.get(domain)
        try:
            if not model.supports(market):
                return self._unknown_model.evaluate(market, context)
            return model.evaluate(market, context)
        except Exception as exc:
            return DomainSignal(
                domain=domain or MarketDomain.UNKNOWN,
                model_name=getattr(model, "name", model.__class__.__name__),
                status="source_failed",
                adjustment=0.0,
                confidence=0.0,
                evidence_used=[],
                missing_evidence=[f"domain_model_error:{exc}"],
                explanation="Domain model failed during evaluation; no domain adjustment was applied.",
            )

    def active_model_names(self) -> list[str]:
        return sorted({model.__class__.__name__ for model in self._models.values()})


@dataclass(slots=True)
class InferenceOutput:
    market_id: str
    stable_id: str
    title: str
    market_type: str
    asset_class: str
    p_market: float | None
    p_model: float | None
    edge: EdgeEstimate | None
    signal: str
    tradeable: bool
    signal_adjustment: float | None
    domain: str
    visible_category: str | None
    internal_domain: str
    category_mapping_reason: str
    category_reclassified: bool
    evidence_sources_used: list[str]
    missing_evidence_sources: list[str]
    domain_model_name: str
    domain_signal_status: str
    domain_confidence: float
    domain_evidence_used: list[str]
    domain_missing_evidence: list[str]
    domain_explanation: str
    domain_debug: dict[str, float | int | str | list[str] | None] | None
    snapshot_signal_status: str
    prior_snapshot_count: int
    domain_signal_adjustment: float | None
    snapshot_signal_adjustment: float | None
    microstructure_signal_adjustment: float | None
    total_signal_adjustment: float | None
    signal_inputs: SignalInputs
    data_sources: DataSources
    status: str
    reason: str | None
    yes_bid: float | None
    yes_ask: float | None
    last_price: float | None
    volume: float | None
    confidence: float = 0.0
    position_size: float = 0.0


class LiveForecaster:
    GENERAL_DISLOCATION_K = 0.05
    GENERAL_STRONG_MOMENTUM_MULTIPLIER = 0.5
    GENERAL_WEAK_MOMENTUM_MULTIPLIER = 1.25
    GENERAL_SPIKE_SPEED_MULTIPLIER = 1.0
    UNCERTAINTY_FLOOR = 0.02
    MIN_EDGE_BUFFER = 0.02
    EDGE_THRESHOLD_CONFIG = {
        "crypto": {"buffer": 0.008, "uncertainty_weight": 0.25},
        "general": {"buffer": 0.010, "uncertainty_weight": 0.30},
        "macro/economics": {"buffer": 0.012, "uncertainty_weight": 0.35},
        "macro": {"buffer": 0.012, "uncertainty_weight": 0.35},
        "commodities": {"buffer": 0.012, "uncertainty_weight": 0.40},
        "sports": {"buffer": 0.010, "uncertainty_weight": 0.30},
        "politics/elections": {"buffer": 0.010, "uncertainty_weight": 0.30},
        "entertainment/culture": {"buffer": 0.010, "uncertainty_weight": 0.30},
        "weather/climate": {"buffer": 0.010, "uncertainty_weight": 0.30},
        "financial/markets": {"buffer": 0.010, "uncertainty_weight": 0.30},
        "technology/science": {"buffer": 0.010, "uncertainty_weight": 0.30},
        "legal/regulatory/geopolitical": {"buffer": 0.010, "uncertainty_weight": 0.30},
        "general/unknown": {"buffer": 0.010, "uncertainty_weight": 0.30},
    }
    HIGH_VOL_THRESHOLD = 0.10
    MAX_POSITION_SIZE = 1.0
    DOMAIN_MODEL_REGISTRY = DomainModelRegistry()

    @staticmethod
    def _market_label(market: ActiveMarket, include_category: bool = True) -> str:
        tags = " ".join(market.tags or ())
        subtitle = market.subtitle or ""
        category = market.category or "" if include_category else ""
        return (
            f"{market.market_id} {market.stable_id} {market.market_type} {market.title} "
            f"{subtitle} {category} {tags}"
        ).upper()

    @classmethod
    def _market_tokens(cls, market: ActiveMarket, include_category: bool = True) -> set[str]:
        return set(re.findall(r"[A-Z0-9]+", cls._market_label(market, include_category=include_category)))

    @classmethod
    def infer_market_type(cls, market: ActiveMarket) -> str:
        return cls.classify_market_domain(market)

    @classmethod
    def classify_market(cls, market: ActiveMarket) -> DomainClassification:
        visible_category = cls._normalize_visible_category(market.category)
        direct_map = {
            "ELECTIONS": MarketDomain.POLITICS,
            "POLITICS": MarketDomain.POLITICS,
            "SPORTS": MarketDomain.SPORTS,
            "CULTURE": MarketDomain.CULTURE,
            "CRYPTO": MarketDomain.CRYPTO,
            "COMMODITIES": MarketDomain.COMMODITIES,
            "CLIMATE": MarketDomain.WEATHER,
            "ECONOMICS": MarketDomain.MACRO,
            "FINANCIALS": MarketDomain.FINANCIAL,
            "TECH & SCIENCE": MarketDomain.TECHNOLOGY,
            "TECH AND SCIENCE": MarketDomain.TECHNOLOGY,
        }
        if visible_category in direct_map:
            return DomainClassification(
                visible_category=market.category,
                internal_domain=direct_map[visible_category],
                category_mapping_reason=f"visible_category:{market.category}",
                category_reclassified=False,
            )
        if visible_category == "COMPANIES":
            company_tokens = cls._market_tokens(market, include_category=False)
            if cls._has_culture_signal(company_tokens):
                return DomainClassification(
                    visible_category=market.category,
                    internal_domain=MarketDomain.CULTURE,
                    category_mapping_reason="companies_title_reclassified:entertainment/culture",
                    category_reclassified=True,
                )
            if cls._has_technology_signal(company_tokens) and not cls._has_financial_company_signal(company_tokens):
                return DomainClassification(
                    visible_category=market.category,
                    internal_domain=MarketDomain.TECHNOLOGY,
                    category_mapping_reason="companies_title_reclassified:technology/science",
                    category_reclassified=True,
                )
            reclassified = cls._classify_market_domain_by_keywords(market, include_category=False)
            if reclassified in {MarketDomain.TECHNOLOGY, MarketDomain.CULTURE}:
                return DomainClassification(
                    visible_category=market.category,
                    internal_domain=reclassified,
                    category_mapping_reason=f"companies_title_reclassified:{reclassified}",
                    category_reclassified=True,
                )
            return DomainClassification(
                visible_category=market.category,
                internal_domain=MarketDomain.FINANCIAL,
                category_mapping_reason="companies_default_financial",
                category_reclassified=False,
            )
        if visible_category in {"TRENDING", "MENTIONS"}:
            reclassified = cls._classify_market_domain_by_keywords(market, include_category=False)
            return DomainClassification(
                visible_category=market.category,
                internal_domain=reclassified,
                category_mapping_reason=f"{visible_category.lower()}_reclassified_from_market_metadata",
                category_reclassified=True,
            )
        domain = cls._classify_market_domain_by_keywords(market, include_category=True)
        return DomainClassification(
            visible_category=market.category,
            internal_domain=domain,
            category_mapping_reason="keyword_classifier",
            category_reclassified=False,
        )

    @classmethod
    def classify_market_domain(cls, market: ActiveMarket) -> str:
        return cls.classify_market(market).internal_domain

    @staticmethod
    def _normalize_visible_category(category: str | None) -> str | None:
        if category in (None, ""):
            return None
        return re.sub(r"\s+", " ", str(category).strip().upper()).replace("TECH AND SCIENCE", "TECH & SCIENCE")

    @staticmethod
    def _has_financial_company_signal(tokens: set[str]) -> bool:
        return bool({"EARNINGS", "REVENUE", "EPS", "PROFIT", "STOCK", "SHARES", "MARKETCAP", "IPO"} & tokens)

    @staticmethod
    def _has_culture_signal(tokens: set[str]) -> bool:
        return bool({
            "OSCARS", "OSCAR", "GRAMMY", "GRAMMYS", "EMMY", "EMMYS", "MOVIE", "FILM",
            "BOXOFFICE", "TV", "CELEBRITY", "MUSIC", "CULTURE", "ALBUM", "BILLBOARD",
            "ARTIST", "STREAMING", "STREAM", "STREAMS", "SPOTIFY", "TIKTOK", "INSTAGRAM", "YOUTUBE", "REDDIT", "HASHTAG",
        } & tokens)

    @staticmethod
    def _has_technology_signal(tokens: set[str]) -> bool:
        return bool({
            "AI", "ARTIFICIAL", "INTELLIGENCE", "CHATGPT", "OPENAI", "LLM", "SPACE", "SPACEX",
            "NASA", "ROCKET", "SATELLITE", "STARSHIP", "MEDICINE", "MEDICAL", "DRUG", "FDA",
            "VACCINE", "BIOTECH", "GENE", "CRISPR", "SCIENCE", "SCIENTIFIC", "RESEARCH",
            "DISCOVERY", "CHIP", "CHIPS", "SEMICONDUCTOR", "SEMICONDUCTORS", "GPU", "CLOUD",
            "COMPUTE", "ROBOT", "ROBOTICS", "CYBER", "CYBERSECURITY", "HACK", "BREACH",
            "APP", "STORE", "APPSTORE", "PRODUCT", "LAUNCH",
        } & tokens)

    @classmethod
    def _classify_market_domain_by_keywords(cls, market: ActiveMarket, include_category: bool) -> str:
        market_label = cls._market_label(market, include_category=include_category)
        tokens = cls._market_tokens(market, include_category=include_category)
        compact_label = re.sub(r"[^A-Z0-9]+", "", market_label)
        sports_substrings = ("KXMVESPORTS", "KXNBA", "KXNFL", "KXMLB", "KXNHL")
        if any(value in compact_label for value in sports_substrings):
            return MarketDomain.SPORTS
        if {
            "NBA", "NFL", "MLB", "NHL", "WNBA", "NCAAF", "NCAAB", "MLS", "UFC",
            "LAKERS", "CELTICS", "KNICKS", "WARRIORS", "DODGERS", "YANKEES",
            "CHIEFS", "EAGLES", "COWBOYS", "FINALS", "SUPER", "BOWL", "PLAYOFF",
            "PLAYER", "PROP", "TOUCHDOWN", "REBOUND", "ASSIST", "STRIKEOUT",
        } & tokens:
            return MarketDomain.SPORTS
        if (
            "KXMVECROSSCATEGORY" in compact_label
            and (
                re.search(r"\b\d+(?:\.\d+)?\+(?=\W|$)", market_label)
                or {"RUN", "RUNS", "GOAL", "GOALS", "POINT", "POINTS", "SCORED"} & tokens
                or len(re.findall(r"\b(YES|NO)\b", market_label)) >= 3
            )
        ):
            return MarketDomain.SPORTS
        if {"BTC", "ETH", "BITCOIN", "ETHEREUM", "CRYPTO", "SOL", "DOGE", "SOLANA", "BLOCKCHAIN", "TOKEN", "STABLECOIN"} & tokens:
            return MarketDomain.CRYPTO
        if {
            "WTI", "BRENT", "GOLD", "CRUDE", "SILVER", "COPPER", "OIL", "GAS", "NATGAS",
            "NATURAL", "GASOLINE", "WHEAT", "CORN", "SOY", "SOYBEANS", "ELECTRICITY",
            "ENERGY", "BARREL", "GALLON", "OPEC",
        } & tokens:
            return MarketDomain.COMMODITIES
        if " OIL " in f" {market_label} ":
            return MarketDomain.COMMODITIES
        if {
            "FED", "FEDERAL", "RESERVE", "CPI", "PCE", "NFP", "UNEMP", "UNEMPLOYMENT", "JOBS",
            "PAYROLLS", "RECESSION", "GDP", "INFLATION", "FEDFUNDS", "RATES", "RATE",
            "TREASURY", "YIELDS", "YIELD", "MORTGAGE", "RETAIL", "DEFICIT", "DEBT", "CEILING",
            "ECONOMY", "ECONOMIC", "ECONOMICS",
        } & tokens:
            return MarketDomain.MACRO
        if {
            "LAWSUIT", "COURT", "SUPREME", "RULING", "INDICTMENT", "CONVICTION", "TRIAL",
            "REGULATION", "REGULATORY", "BAN", "SANCTIONS", "SANCTION", "WAR", "CEASEFIRE",
            "TREATY", "AGENCY", "GOVERNMENT", "NATO", "UKRAINE", "RUSSIA", "ISRAEL", "IRAN",
        } & tokens:
            return MarketDomain.LEGAL_GEO
        if {
            "ELECTION", "ELECTIONS", "PRESIDENT", "PRESIDENTIAL", "SENATE", "HOUSE", "CONGRESS",
            "GOVERNOR", "MAYOR", "PARTY", "DEMOCRAT", "DEMOCRATIC", "REPUBLICAN", "GOP",
            "CANDIDATE", "NOMINEE", "PRIMARY", "CAUCUS", "APPROVAL", "POLL", "TRUMP", "BIDEN",
            "VOTE", "BALLOT", "DEBATE", "ELECTORAL", "POLITICS",
        } & tokens:
            return MarketDomain.POLITICS
        if {
            "LAWSUIT", "COURT", "SUPREME", "RULING", "INDICTMENT", "CONVICTION", "TRIAL",
            "REGULATION", "REGULATORY", "BAN", "SANCTIONS", "SANCTION", "WAR", "CEASEFIRE",
            "TREATY", "AGENCY", "GOVERNMENT", "NATO", "UKRAINE", "RUSSIA", "ISRAEL", "IRAN",
        } & tokens:
            return MarketDomain.LEGAL_GEO
        if {
            "SP", "SPY", "NASDAQ", "QQQ", "DOW", "RUSSELL", "STOCK", "SHARES", "EARNINGS",
            "TESLA", "NVDA", "NVIDIA", "APPLE", "AAPL", "MICROSOFT", "MSFT", "MARKETCAP",
            "IPO", "REVENUE", "EPS", "COMPANY", "S&P",
        } & tokens or "S&P" in market_label:
            return MarketDomain.FINANCIAL
        if {
            "OSCARS", "OSCAR", "GRAMMY", "GRAMMYS", "EMMY", "EMMYS", "MOVIE", "FILM",
            "BOXOFFICE", "BOX", "OFFICE", "TV", "CELEBRITY", "MUSIC", "CULTURE", "ALBUM",
            "BILLBOARD", "ARTIST", "STREAMING", "STREAM", "STREAMS", "SPOTIFY", "TAYLOR", "SWIFT", "TRAVIS", "KELCE",
            "TIKTOK", "INSTAGRAM", "YOUTUBE", "REDDIT", "HASHTAG",
        } & tokens:
            return MarketDomain.CULTURE
        if {
            "AI", "ARTIFICIAL", "INTELLIGENCE", "CHATGPT", "OPENAI", "LLM", "SPACE", "SPACEX",
            "NASA", "ROCKET", "SATELLITE", "STARSHIP", "MEDICINE", "MEDICAL", "DRUG", "FDA",
            "VACCINE", "BIOTECH", "GENE", "CRISPR", "SCIENCE", "SCIENTIFIC", "RESEARCH",
            "DISCOVERY", "CHIP", "CHIPS", "SEMICONDUCTOR", "SEMICONDUCTORS", "GPU", "CLOUD",
            "COMPUTE", "ROBOT", "ROBOTICS", "CYBER", "CYBERSECURITY", "HACK", "BREACH",
            "APP", "STORE", "APPSTORE", "PRODUCT", "LAUNCH",
        } & tokens:
            return MarketDomain.TECHNOLOGY
        if {
            "WEATHER", "RAIN", "RAINFALL", "SNOW", "HURRICANE", "TEMPERATURE", "TEMP", "CLIMATE",
            "TORNADO", "STORM", "WIND", "WILDFIRE", "AQI", "LANDFALL", "FORECAST", "NOAA",
            "DEGREES",
        } & tokens:
            return MarketDomain.WEATHER
        if {
            "NBA",
            "NFL",
            "MLB",
            "NHL",
            "UFC",
            "BOXING",
            "F1",
            "RACING",
            "MMA",
            "SOCCER",
            "TENNIS",
            "GOLF",
            "SPORT",
            "SPORTS",
            "TEAM",
            "PLAYER",
            "POINT",
            "POINTS",
            "GOAL",
            "GOALS",
            "RUN",
            "RUNS",
            "SCORED",
            "REBOUND",
            "REBOUNDS",
            "ASSIST",
            "ASSISTS",
            "HIT",
            "HITS",
            "YARD",
            "YARDS",
            "TOUCHDOWN",
            "TOUCHDOWNS",
            "HOMERUN",
            "STRIKEOUT",
            "STRIKEOUTS",
            "SAVE",
            "SAVES",
            "WIN",
            "WINS",
            "OVER",
            "UNDER",
            "GAME",
            "MATCH",
            "PARLAY",
            "MULTIGAME",
        } & tokens:
            return MarketDomain.SPORTS
        if {
            "WEATHER", "RAIN", "RAINFALL", "SNOW", "HURRICANE", "TEMPERATURE", "TEMP", "CLIMATE",
            "TORNADO", "STORM", "WIND", "WILDFIRE", "AQI", "LANDFALL", "FORECAST", "NOAA",
            "DEGREES",
        } & tokens:
            return MarketDomain.WEATHER
        return MarketDomain.UNKNOWN

    @classmethod
    def infer_asset_class(cls, market: ActiveMarket) -> str:
        return cls.infer_market_type(market)

    @staticmethod
    def _clip_probability(value: float) -> float:
        return float(np.clip(value, 0.01, 0.99))

    @staticmethod
    def _spread_cost(yes_bid: float | None, yes_ask: float | None) -> float:
        if yes_bid is None or yes_ask is None:
            return 0.0
        return max(float(yes_ask) - float(yes_bid), 0.0) / 2.0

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
        if rolling_std is not None and rolling_std > cls.HIGH_VOL_THRESHOLD:
            return "high_vol"
        if momentum is None or rolling_std is None or rolling_std <= 0.0:
            return "unknown"
        if rolling_std < cls.UNCERTAINTY_FLOOR:
            return "low_vol"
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

    @staticmethod
    def _general_history_ready(market: ActiveMarket) -> bool:
        return (
            market.prior_snapshot_count >= 1
            and market.previous_p_market is not None
            and market.rolling_mean_p_market is not None
        )

    @classmethod
    def _compute_snapshot_adjustment(
        cls,
        market: ActiveMarket,
        signal_inputs: SignalInputs,
        as_of: datetime | None,
    ) -> tuple[float, float, bool, str]:
        signal_inputs.prior_snapshot_count = market.prior_snapshot_count
        if not cls._general_history_ready(market):
            signal_inputs.volatility = abs(float(market.p_market or 0.0) - 0.5)
            signal_inputs.regime_classification = cls._classify_general_regime(
                momentum=None,
                rolling_std=signal_inputs.rolling_std,
            )
            return 0.0, 0.0, False, "insufficient_history"

        signal_inputs.previous_p_market = market.previous_p_market
        snapshot_momentum = float(market.p_market or 0.0) - float(market.previous_p_market or 0.0)
        if signal_inputs.momentum in (None, 0.0):
            signal_inputs.momentum = snapshot_momentum
        signal_inputs.volatility = abs(float(market.p_market or 0.0) - 0.5)
        signal_inputs.rolling_mean = market.rolling_mean_p_market
        signal_inputs.deviation = float(market.p_market or 0.0) - float(market.rolling_mean_p_market or 0.0)
        signal_inputs.rolling_std = market.rolling_std_p_market
        signal_inputs.deviation_speed = cls._compute_deviation_speed(
            market,
            signal_inputs.deviation,
            as_of=as_of,
        )
        signal_inputs.regime_classification = cls._classify_general_regime(
            momentum=snapshot_momentum,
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
        snapshot_inputs = SignalInputs(
            momentum=snapshot_momentum,
            deviation=signal_inputs.deviation,
            dislocation_signal=signal_inputs.dislocation_signal,
            rolling_std=signal_inputs.rolling_std,
        )
        raw_adjustment = cls.compute_signal_adjustment("general", snapshot_inputs)
        if abs(snapshot_momentum) == 0.0 and abs(float(signal_inputs.deviation or 0.0)) == 0.0:
            return 0.0, 0.0, True, "flat_history"

        spread_cost = cls._spread_cost(market.yes_bid, market.yes_ask)
        liquidity_multiplier = max(0.0, 1.0 - (spread_cost * 5.0))
        adjusted = raw_adjustment * liquidity_multiplier
        microstructure_adjustment = adjusted - raw_adjustment
        if raw_adjustment != 0.0 and adjusted == 0.0:
            return raw_adjustment, microstructure_adjustment, True, "spread_too_wide"
        return raw_adjustment, microstructure_adjustment, True, "active" if adjusted != 0.0 else "no_snapshot_edge"

    @classmethod
    def predict(
        cls,
        market: ActiveMarket,
        macro_signals: MacroSignals | None,
        crypto_signals: CryptoSignals | None,
        macro_status: str,
        crypto_status: str,
        external_datasets: dict[str, object] | None = None,
        as_of: datetime | None = None,
    ) -> InferenceOutput:
        classification = cls.classify_market(market)
        domain = classification.internal_domain
        market_type = domain
        asset_class = domain
        data_sources = DataSources(kalshi="live", macro="not_required", crypto="not_required")
        evidence_sources_used = ["kalshi"]
        missing_evidence_sources: list[str] = []
        unevaluated_domain_model = cls.DOMAIN_MODEL_REGISTRY.get(domain).__class__.__name__
        signal_inputs = SignalInputs(
            inflation_trend=None,
            rate_trend=None,
            momentum=None,
            deviation=None,
        )

        if not market.is_active:
            return InferenceOutput(
                market_id=market.market_id,
                stable_id=market.stable_id or market.market_id,
                title=market.title,
                market_type=market_type,
                asset_class=asset_class,
                p_market=market.p_market,
                p_model=None,
                edge=None,
                signal="insufficient_data",
                tradeable=False,
                signal_adjustment=None,
                domain=domain,
                visible_category=classification.visible_category,
                internal_domain=classification.internal_domain,
                category_mapping_reason=classification.category_mapping_reason,
                category_reclassified=classification.category_reclassified,
                evidence_sources_used=evidence_sources_used,
                missing_evidence_sources=missing_evidence_sources,
                domain_model_name=unevaluated_domain_model,
                domain_signal_status="not_evaluated",
                domain_confidence=0.0,
                domain_evidence_used=[],
                domain_missing_evidence=[],
                domain_explanation="Market is inactive; domain model was not evaluated.",
                domain_debug=None,
                snapshot_signal_status="not_evaluated",
                prior_snapshot_count=market.prior_snapshot_count,
                domain_signal_adjustment=None,
                snapshot_signal_adjustment=None,
                microstructure_signal_adjustment=None,
                total_signal_adjustment=None,
                signal_inputs=signal_inputs,
                data_sources=data_sources,
                status="insufficient_data",
                reason=market.quote_reason or f"market_{market.lifecycle_status}",
                yes_bid=market.yes_bid,
                yes_ask=market.yes_ask,
                last_price=market.last_price,
                volume=market.volume,
            )

        if market.p_market is None:
            return InferenceOutput(
                market_id=market.market_id,
                stable_id=market.stable_id or market.market_id,
                title=market.title,
                market_type=market_type,
                asset_class=asset_class,
                p_market=None,
                p_model=None,
                edge=None,
                signal="insufficient_data",
                tradeable=False,
                signal_adjustment=None,
                domain=domain,
                visible_category=classification.visible_category,
                internal_domain=classification.internal_domain,
                category_mapping_reason=classification.category_mapping_reason,
                category_reclassified=classification.category_reclassified,
                evidence_sources_used=evidence_sources_used,
                missing_evidence_sources=missing_evidence_sources,
                domain_model_name=unevaluated_domain_model,
                domain_signal_status="not_evaluated",
                domain_confidence=0.0,
                domain_evidence_used=[],
                domain_missing_evidence=[],
                domain_explanation="Market quote is unusable; domain model was not evaluated.",
                domain_debug=None,
                snapshot_signal_status="not_evaluated",
                prior_snapshot_count=market.prior_snapshot_count,
                domain_signal_adjustment=None,
                snapshot_signal_adjustment=None,
                microstructure_signal_adjustment=None,
                total_signal_adjustment=None,
                signal_inputs=signal_inputs,
                data_sources=data_sources,
                status="insufficient_data",
                reason=market.quote_reason or "unusable_quote",
                yes_bid=market.yes_bid,
                yes_ask=market.yes_ask,
                last_price=market.last_price,
                volume=market.volume,
            )

        if asset_class in {MarketDomain.MACRO, MarketDomain.COMMODITIES}:
            data_sources.macro = macro_status
        if asset_class == MarketDomain.CRYPTO:
            data_sources.crypto = crypto_status

        domain_context = DomainModelContext(
            macro_signals=macro_signals,
            crypto_signals=crypto_signals,
            snapshot_features={
                "previous_p_market": market.previous_p_market,
                "rolling_mean_p_market": market.rolling_mean_p_market,
                "rolling_std_p_market": market.rolling_std_p_market,
                "prior_snapshot_count": market.prior_snapshot_count,
            },
            current_time=as_of or datetime.now(timezone.utc),
            source_statuses={
                "macro": macro_status,
                "crypto": crypto_status,
                "snapshots": data_sources.snapshots,
            },
            external_datasets=external_datasets or {},
            config={"edge_thresholds": cls.EDGE_THRESHOLD_CONFIG},
            signal_inputs=signal_inputs,
            compute_adjustment=cls.compute_signal_adjustment,
            crypto_momentum_resolver=cls._resolve_crypto_momentum,
        )
        domain_signal = cls.DOMAIN_MODEL_REGISTRY.evaluate(domain, market, domain_context)
        domain_signal_adjustment = domain_signal.adjustment
        domain_signal_status = domain_signal.status
        evidence_sources_used.extend(
            source for source in domain_signal.evidence_used if source not in evidence_sources_used
        )
        missing_evidence_sources.extend(domain_signal.missing_evidence)

        snapshot_signal_adjustment, microstructure_signal_adjustment, snapshot_ready, snapshot_signal_status = cls._compute_snapshot_adjustment(
            market,
            signal_inputs,
            as_of=as_of,
        )
        if snapshot_ready:
            data_sources.snapshots = "live"
            evidence_sources_used.append("snapshots")
        else:
            data_sources.snapshots = "seeded"
            missing_evidence_sources.append("snapshot_history")

        signal_inputs.uncertainty = max(float(signal_inputs.rolling_std or 0.0), cls.UNCERTAINTY_FLOOR)
        signal_inputs.spread_cost = cls._spread_cost(market.yes_bid, market.yes_ask)
        signal_inputs.required_edge = cls.compute_required_edge(
            signal_inputs,
            market_type=market_type,
        )
        signal_adjustment = domain_signal_adjustment + snapshot_signal_adjustment + microstructure_signal_adjustment
        signal_inputs.signal_strength = signal_adjustment * 2.0
        p_model = cls._clip_probability(market.p_market + signal_adjustment)
        edge = cls._estimate_cost_adjusted_edge(
            p_model=p_model,
            p_market=market.p_market,
            required_edge=signal_inputs.required_edge,
        )
        confidence = min(abs(edge.edge) / 0.1, 1.0)
        position_size = cls.MAX_POSITION_SIZE * confidence if edge.tradeable else 0.0
        return InferenceOutput(
            market_id=market.market_id,
            stable_id=market.stable_id or market.market_id,
            title=market.title,
            market_type=market_type,
            asset_class=asset_class,
            p_market=market.p_market,
            p_model=p_model,
            edge=edge,
            signal=edge.signal,
            tradeable=edge.tradeable,
            signal_adjustment=signal_adjustment,
            domain=domain,
            visible_category=classification.visible_category,
            internal_domain=classification.internal_domain,
            category_mapping_reason=classification.category_mapping_reason,
            category_reclassified=classification.category_reclassified,
            evidence_sources_used=evidence_sources_used,
            missing_evidence_sources=missing_evidence_sources,
            domain_model_name=domain_signal.model_name,
            domain_signal_status=domain_signal_status,
            domain_confidence=domain_signal.confidence,
            domain_evidence_used=domain_signal.evidence_used,
            domain_missing_evidence=domain_signal.missing_evidence,
            domain_explanation=domain_signal.explanation,
            domain_debug=domain_signal.debug,
            snapshot_signal_status=snapshot_signal_status,
            prior_snapshot_count=market.prior_snapshot_count,
            domain_signal_adjustment=domain_signal_adjustment,
            snapshot_signal_adjustment=snapshot_signal_adjustment,
            microstructure_signal_adjustment=microstructure_signal_adjustment,
            total_signal_adjustment=signal_adjustment,
            signal_inputs=signal_inputs,
            data_sources=data_sources,
            status="ok",
            reason=cls._build_reason(
                edge_signal=edge.signal,
                missing_evidence_sources=missing_evidence_sources,
                domain_adjustment=domain_signal_adjustment,
                snapshot_adjustment=snapshot_signal_adjustment,
                microstructure_adjustment=microstructure_signal_adjustment,
                required_edge=signal_inputs.required_edge,
                edge=edge.edge,
                domain_signal_status=domain_signal_status,
                snapshot_signal_status=snapshot_signal_status,
            ),
            yes_bid=market.yes_bid,
            yes_ask=market.yes_ask,
            last_price=market.last_price,
            volume=market.volume,
            confidence=confidence,
            position_size=position_size,
        )

    @staticmethod
    def _build_reason(
        edge_signal: str,
        missing_evidence_sources: list[str],
        domain_adjustment: float,
        snapshot_adjustment: float,
        microstructure_adjustment: float,
        required_edge: float | None,
        edge: float,
        domain_signal_status: str,
        snapshot_signal_status: str,
    ) -> str | None:
        if edge_signal != "HOLD":
            return None
        if abs(domain_adjustment) == 0.0 and abs(snapshot_adjustment + microstructure_adjustment) == 0.0:
            if snapshot_signal_status == "insufficient_history":
                return f"HOLD: no snapshot edge; snapshot history insufficient; missing {','.join(missing_evidence_sources)}"
            if snapshot_signal_status == "flat_history":
                return "HOLD: snapshot history exists but market price is flat"
            if snapshot_signal_status == "spread_too_wide":
                return "HOLD: snapshot movement exists but spread/liquidity penalty removed the edge"
            if domain_signal_status == "model_missing":
                return "HOLD: no domain model exists; missing " + ",".join(missing_evidence_sources)
            if missing_evidence_sources:
                return "HOLD: no independent evidence adjustment; missing " + ",".join(missing_evidence_sources)
            return "HOLD: no signal adjustment"
        if snapshot_signal_status == "spread_too_wide":
            return "HOLD: spread too wide after microstructure penalty"
        return f"HOLD: edge {abs(edge):.4f} below required {float(required_edge or 0.0):.4f}"

    @staticmethod
    def compute_signal_adjustment(asset_class: str, signal_inputs: SignalInputs) -> float:
        return 0.5 * LiveForecaster.compute_signal_strength(asset_class=asset_class, signal_inputs=signal_inputs)

    @staticmethod
    def compute_required_edge(signal_inputs: SignalInputs, market_type: str = "general") -> float:
        threshold_config = LiveForecaster.EDGE_THRESHOLD_CONFIG.get(
            market_type,
            LiveForecaster.EDGE_THRESHOLD_CONFIG["general"],
        )
        required_edge = (
            float(signal_inputs.spread_cost or 0.0)
            + float(threshold_config["buffer"])
            + float(threshold_config["uncertainty_weight"])
            * max(float(signal_inputs.rolling_std or 0.0), LiveForecaster.UNCERTAINTY_FLOOR)
        )
        if signal_inputs.regime_classification == "high_vol":
            required_edge *= 1.5
        elif signal_inputs.regime_classification == "low_vol":
            required_edge *= 0.75
        return float(required_edge)

    @staticmethod
    def compute_signal_strength(asset_class: str, signal_inputs: SignalInputs) -> float:
        components = LiveForecaster._raw_signal_components(asset_class=asset_class, signal_inputs=signal_inputs)
        total_weight = sum(abs(weighted["weight"]) for weighted in components.values())
        if total_weight <= 0.0:
            return 0.0
        strength = sum(weighted["value"] * weighted["weight"] for weighted in components.values()) / total_weight
        rolling_std = signal_inputs.rolling_std
        if rolling_std is not None and rolling_std > LiveForecaster.HIGH_VOL_THRESHOLD:
            strength *= LiveForecaster.HIGH_VOL_THRESHOLD / rolling_std
        return float(strength)

    @staticmethod
    def _estimate_cost_adjusted_edge(p_model: float, p_market: float, required_edge: float) -> EdgeEstimate:
        edge = estimate_edge(p_model=p_model, p_market=p_market)
        edge.tradeable = bool(abs(edge.edge) > required_edge)
        if not edge.tradeable:
            edge.signal = "HOLD"
        elif edge.edge > 0.0:
            edge.signal = "BUY_YES"
        else:
            edge.signal = "BUY_NO"
        return edge

    @staticmethod
    def _raw_signal_components(asset_class: str, signal_inputs: SignalInputs) -> dict[str, dict[str, float]]:
        components: dict[str, dict[str, float]] = {}
        if asset_class in {"crypto", "general"} and signal_inputs.momentum is not None:
            components["momentum_component"] = {"value": float(signal_inputs.momentum), "weight": 0.30}
        if asset_class == "general" and signal_inputs.deviation is not None:
            components["deviation_component"] = {"value": -float(signal_inputs.deviation), "weight": 0.45}
        if asset_class == "general" and signal_inputs.dislocation_signal is not None:
            components["dislocation_component"] = {"value": float(signal_inputs.dislocation_signal), "weight": 0.20}
        if asset_class in {"macro", MarketDomain.MACRO, "macro/rates/inflation", "macro/rates/inflation/economics", "commodities"} and (
            signal_inputs.inflation_trend is not None or signal_inputs.rate_trend is not None
        ):
            macro_value = float(signal_inputs.inflation_trend or 0.0) - float(signal_inputs.rate_trend or 0.0)
            components["macro_component"] = {"value": macro_value, "weight": 0.05}
        return components

    @staticmethod
    def compute_signal_components(asset_class: str, signal_inputs: SignalInputs) -> dict[str, float]:
        components = LiveForecaster._raw_signal_components(asset_class=asset_class, signal_inputs=signal_inputs)
        total_weight = sum(abs(weighted["weight"]) for weighted in components.values())
        if total_weight <= 0.0:
            return {
                "macro_component": 0.0,
                "momentum_component": 0.0,
                "deviation_component": 0.0,
                "dislocation_component": 0.0,
                "volatility_component": 0.0,
            }
        weighted_components = {
            name: weighted["value"] * weighted["weight"] / total_weight
            for name, weighted in components.items()
        }
        return {
            "macro_component": weighted_components.get("macro_component", 0.0),
            "momentum_component": weighted_components.get("momentum_component", 0.0),
            "deviation_component": weighted_components.get("deviation_component", 0.0),
            "dislocation_component": weighted_components.get("dislocation_component", 0.0),
            "volatility_component": 0.0,
        }
