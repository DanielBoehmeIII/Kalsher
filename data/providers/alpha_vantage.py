from __future__ import annotations

import math
import re

from pydantic import BaseModel

from data.kalshi_client import ActiveMarket
from data.providers.base import BaseProviderClient, ProviderResult, ProviderStatus, redact_error, utc_now_iso


SYMBOLS = {
    "AAPL": "AAPL", "APPLE": "AAPL",
    "MSFT": "MSFT", "MICROSOFT": "MSFT",
    "NVDA": "NVDA", "NVIDIA": "NVDA",
    "TSLA": "TSLA", "TESLA": "TSLA",
    "AMZN": "AMZN", "AMAZON": "AMZN",
    "GOOGL": "GOOGL", "GOOGLE": "GOOGL", "ALPHABET": "GOOGL",
    "META": "META", "SPY": "SPY", "QQQ": "QQQ", "DIA": "DIA", "IWM": "IWM",
}

COMMODITY_FUNCTIONS = {
    "oil": "WTI",
    "wti": "WTI",
    "brent": "BRENT",
    "natural_gas": "NATURAL_GAS",
    "gold": "GLOBAL_QUOTE",
    "silver": "GLOBAL_QUOTE",
    "copper": "COPPER",
    "wheat": "WHEAT",
    "corn": "CORN",
}

COMMODITY_SYMBOLS = {"gold": "GLD", "silver": "SLV"}


class PriceContract(BaseModel):
    symbol: str | None = None
    label: str | None = None
    threshold: float | None = None
    direction: str | None = None
    parse_confidence: float = 0.0


class AlphaVantageFinancialClient(BaseProviderClient):
    URL = "https://www.alphavantage.co/query"

    def __init__(self, *, api_key_env: str = "ALPHA_VANTAGE_API_KEY") -> None:
        super().__init__(provider="alpha_vantage", source_key="financial_market_data", api_key_env=api_key_env, cache_ttl=300)

    def fetch_quote(self, contract: PriceContract, *, source_key: str = "financial_market_data") -> ProviderResult:
        if not self.api_key_present:
            return ProviderResult(source_key=source_key, status="missing_key", provider=self.provider, missing_evidence=["stock_index_quotes"])
        if not contract.symbol:
            return ProviderResult(source_key=source_key, status="insufficient_data", provider=self.provider, data={"reason": "symbol_unavailable"}, missing_evidence=["stock_index_quotes"])
        try:
            payload, degraded = self.cached_json(
                f"av:quote:{contract.symbol}",
                self.URL,
                params={"function": "GLOBAL_QUOTE", "symbol": contract.symbol, "apikey": self.api_key},
                allow_degraded=True,
            )
            quote = payload.get("Global Quote") if isinstance(payload, dict) else None
            if not isinstance(quote, dict):
                return ProviderResult(source_key=source_key, status="insufficient_data", provider=self.provider, data={"reason": "quote_unavailable", "symbol": contract.symbol}, missing_evidence=["stock_index_quotes"])
            price = _float(quote.get("05. price"))
            if price is None:
                return ProviderResult(source_key=source_key, status="insufficient_data", provider=self.provider, data={"reason": "price_unavailable", "symbol": contract.symbol}, missing_evidence=["stock_index_quotes"])
            data = _price_data(contract, price)
            return ProviderResult(
                source_key=source_key,
                status=ProviderStatus.DEGRADED_CACHE.value if degraded else ProviderStatus.ACTIVE.value,
                provider=self.provider,
                data=data,
                freshness=utc_now_iso(),
            )
        except Exception as exc:
            return ProviderResult(source_key=source_key, status="source_failed", provider=self.provider, missing_evidence=["stock_index_quotes"], error=redact_error(exc))

    def fetch_commodity(self, commodity: str | None, threshold: float | None, direction: str | None) -> ProviderResult:
        if not self.api_key_present:
            return ProviderResult(source_key="commodity_price_data", status="missing_key", provider=self.provider, missing_evidence=["commodity_price_data"])
        if not commodity:
            return ProviderResult(source_key="commodity_price_data", status="insufficient_data", provider=self.provider, data={"reason": "commodity_unavailable"}, missing_evidence=["commodity_price_data"])
        try:
            key = commodity.lower()
            if key in COMMODITY_SYMBOLS:
                contract = PriceContract(symbol=COMMODITY_SYMBOLS[key], label=commodity, threshold=threshold, direction=direction, parse_confidence=0.65)
                result = self.fetch_quote(contract, source_key="commodity_price_data")
                if result.data:
                    result.data["commodity"] = commodity
                return result
            function = COMMODITY_FUNCTIONS.get(key)
            if not function or function == "GLOBAL_QUOTE":
                return ProviderResult(source_key="commodity_price_data", status="insufficient_data", provider=self.provider, data={"reason": "unsupported_commodity", "commodity": commodity}, missing_evidence=["commodity_price_data"])
            payload, degraded = self.cached_json(
                f"av:commodity:{function}",
                self.URL,
                params={"function": function, "interval": "daily", "apikey": self.api_key},
                allow_degraded=True,
            )
            data_rows = payload.get("data") if isinstance(payload, dict) else None
            row = data_rows[0] if isinstance(data_rows, list) and data_rows else None
            price = _float(row.get("value")) if isinstance(row, dict) else None
            if price is None:
                return ProviderResult(source_key="commodity_price_data", status="insufficient_data", provider=self.provider, data={"reason": "commodity_price_unavailable", "commodity": commodity}, missing_evidence=["commodity_price_data"])
            data = _price_data(PriceContract(symbol=function, label=commodity, threshold=threshold, direction=direction, parse_confidence=0.65), price)
            data["commodity"] = commodity
            return ProviderResult(source_key="commodity_price_data", status=ProviderStatus.DEGRADED_CACHE.value if degraded else ProviderStatus.ACTIVE.value, provider=self.provider, data=data, freshness=utc_now_iso())
        except Exception as exc:
            return ProviderResult(source_key="commodity_price_data", status="source_failed", provider=self.provider, missing_evidence=["commodity_price_data"], error=redact_error(exc))


def parse_price_contract(market: ActiveMarket) -> PriceContract:
    label = f"{market.market_id} {market.title} {market.subtitle or ''}".upper()
    symbol = None
    for token in re.findall(r"[A-Z]{2,5}", label):
        if token in SYMBOLS:
            symbol = SYMBOLS[token]
            break
    threshold = _parse_money(label)
    direction = "above" if re.search(r"\b(ABOVE|OVER|AT LEAST|MORE THAN|HIGHER)\b", label) else None
    if direction is None and re.search(r"\b(BELOW|UNDER|LESS THAN|LOWER)\b", label):
        direction = "below"
    confidence = 0.15 + (0.45 if symbol else 0.0) + (0.20 if threshold is not None else 0.0) + (0.10 if direction else 0.0)
    return PriceContract(symbol=symbol, label=symbol, threshold=threshold, direction=direction, parse_confidence=min(1.0, confidence))


def _parse_money(text: str) -> float | None:
    match = re.search(r"\$?(\d+(?:,\d{3})*(?:\.\d+)?)([KMBT])?\b", text)
    if not match:
        return None
    value = float(match.group(1).replace(",", ""))
    suffix = match.group(2)
    if suffix == "K":
        value *= 1_000
    elif suffix == "M":
        value *= 1_000_000
    elif suffix == "B":
        value *= 1_000_000_000
    elif suffix == "T":
        value *= 1_000_000_000_000
    return value


def _float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _price_data(contract: PriceContract, price: float) -> dict[str, object]:
    data: dict[str, object] = {
        "available": True,
        "financial_symbol": contract.symbol,
        "financial_price": price,
        "threshold": contract.threshold,
        "direction": contract.direction,
        "parse_confidence": contract.parse_confidence,
    }
    if contract.threshold is not None:
        distance = price - contract.threshold
        if contract.direction == "below":
            distance = -distance
        probability = 1.0 / (1.0 + math.exp(-(distance / max(abs(contract.threshold) * 0.03, 1.0))))
        data.update(
            {
                "distance_to_threshold": round(distance, 6),
                "financial_probability_estimate": round(probability, 6),
                "probability": round(probability, 6),
            }
        )
    return data
