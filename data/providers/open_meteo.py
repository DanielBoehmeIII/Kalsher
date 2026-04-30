from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
import re
from typing import Any

from pydantic import BaseModel, Field

from data.kalshi_client import ActiveMarket
from data.providers.base import BaseProviderClient, ProviderResult, ProviderStatus, utc_now_iso


class WeatherContract(BaseModel):
    location: str | None = None
    variable: str | None = None
    threshold: float | None = None
    direction: str | None = None
    target_date: str | None = None
    parse_confidence: float = 0.0


class OpenMeteoWeatherClient(BaseProviderClient):
    GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
    FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

    def __init__(self) -> None:
        super().__init__(provider="open_meteo", source_key="weather_forecast", api_key_env=None, cache_ttl=900)

    def fetch_probability(self, contract: WeatherContract) -> ProviderResult:
        if not contract.location:
            return self.insufficient("missing_location", contract.model_dump(), ["weather_location"])
        if not contract.variable:
            return self.insufficient("missing_weather_variable", contract.model_dump(), ["weather_variable"])
        if contract.threshold is None or contract.direction is None:
            return self.insufficient("missing_threshold_or_direction", contract.model_dump(), ["weather_threshold"])
        if not contract.target_date:
            return self.insufficient("missing_target_date", contract.model_dump(), ["weather_date"])
        try:
            geo_payload, geo_degraded = self.cached_json(
                f"geocode:{contract.location.lower()}",
                self.GEOCODE_URL,
                params={"name": contract.location, "count": 1, "language": "en", "format": "json"},
                allow_degraded=True,
            )
            location = _first_geocode_result(geo_payload)
            if location is None:
                return self.insufficient("location_not_found", contract.model_dump(), ["weather_location"])
            lat = location["latitude"]
            lon = location["longitude"]
            variable = _open_meteo_variable(contract.variable)
            payload, forecast_degraded = self.cached_json(
                f"forecast:{lat}:{lon}:{contract.target_date}:{variable}",
                self.FORECAST_URL,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "daily": variable,
                    "temperature_unit": "fahrenheit",
                    "wind_speed_unit": "mph",
                    "precipitation_unit": "inch",
                    "timezone": "auto",
                    "start_date": contract.target_date,
                    "end_date": contract.target_date,
                },
                allow_degraded=True,
            )
            value = _extract_daily_value(payload, variable)
            if value is None:
                return self.insufficient("forecast_value_unavailable", contract.model_dump(), ["weather_forecast"])
            probability = _threshold_probability(value, contract.threshold, contract.direction, contract.variable)
            status = ProviderStatus.DEGRADED_CACHE.value if geo_degraded or forecast_degraded else ProviderStatus.ACTIVE.value
            return ProviderResult(
                source_key=self.source_key,
                status=status,
                provider=self.provider,
                data={
                    "available": True,
                    "weather_provider_status": status,
                    "weather_location": location["name"],
                    "weather_latitude": lat,
                    "weather_longitude": lon,
                    "weather_variable": contract.variable,
                    "weather_threshold": contract.threshold,
                    "weather_direction": contract.direction,
                    "weather_target_date": contract.target_date,
                    "weather_forecast_value": value,
                    "weather_probability": probability,
                    "probability": probability,
                    "parse_confidence": contract.parse_confidence,
                },
                freshness=utc_now_iso(),
            )
        except Exception as exc:
            return self.failed(exc, ["weather_forecast"])


def parse_weather_contract(market: ActiveMarket, now: datetime | None = None) -> WeatherContract:
    text = f"{market.title} {market.subtitle or ''}"
    upper = text.upper()
    variable = None
    if re.search(r"\b(TEMP|TEMPERATURE|DEGREE|HIGH|LOW)\b", upper):
        variable = "temperature"
    elif re.search(r"\b(RAIN|RAINFALL|PRECIP|PRECIPITATION)\b", upper):
        variable = "precipitation"
    elif "SNOW" in upper:
        variable = "snow"
    elif "WIND" in upper:
        variable = "wind"
    direction = "above" if re.search(r"\b(ABOVE|OVER|MORE THAN|AT LEAST|EXCEED|HIGHER)\b", upper) else None
    if direction is None and re.search(r"\b(BELOW|UNDER|LESS THAN|LOWER|FEWER)\b", upper):
        direction = "below"
    threshold = _parse_numeric_threshold(text)
    target_date = _parse_date(text, now=now)
    location = _parse_location(text)
    confidence = 0.15 + (0.25 if location else 0.0) + (0.20 if variable else 0.0) + (0.20 if threshold is not None else 0.0) + (0.20 if target_date else 0.0)
    return WeatherContract(location=location, variable=variable, threshold=threshold, direction=direction, target_date=target_date, parse_confidence=min(1.0, confidence))


def _parse_numeric_threshold(text: str) -> float | None:
    for pattern in (r"(?:ABOVE|OVER|UNDER|BELOW|AT LEAST|MORE THAN|LESS THAN)\s+(-?\d+(?:\.\d+)?)", r"(-?\d+(?:\.\d+)?)\s*(?:°|DEGREES|INCH|INCHES|MPH)"):
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            return float(match.group(1))
    return None


def _parse_date(text: str, now: datetime | None = None) -> str | None:
    base = now or datetime.now(timezone.utc)
    iso = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", text)
    if iso:
        return iso.group(0)
    slash = re.search(r"\b(1[0-2]|0?[1-9])/(3[01]|[12]\d|0?[1-9])(?:/(20\d{2}))?\b", text)
    if slash:
        year = int(slash.group(3) or base.year)
        return date(year, int(slash.group(1)), int(slash.group(2))).isoformat()
    if re.search(r"\bTODAY\b", text, flags=re.IGNORECASE):
        return base.date().isoformat()
    if re.search(r"\bTOMORROW\b", text, flags=re.IGNORECASE):
        return (base.date() + timedelta(days=1)).isoformat()
    return None


def _parse_location(text: str) -> str | None:
    patterns = [
        r"\bin\s+([A-Z][A-Za-z .'-]+?)(?:\s+on|\s+by|\s+today|\s+tomorrow|\?|$)",
        r"\bat\s+([A-Z][A-Za-z .'-]+?)(?:\s+on|\s+by|\s+today|\s+tomorrow|\?|$)",
    ]
    stop = {"the", "least", "most", "or", "above", "below", "over", "under"}
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            value = match.group(1).strip(" ,.")
            if value and value.lower() not in stop:
                return value
    return None


def _open_meteo_variable(variable: str) -> str:
    return {
        "temperature": "temperature_2m_max",
        "precipitation": "precipitation_sum",
        "snow": "snowfall_sum",
        "wind": "wind_speed_10m_max",
    }.get(variable, "temperature_2m_max")


def _first_geocode_result(payload: object) -> dict[str, Any] | None:
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list) or not payload["results"]:
        return None
    first = payload["results"][0]
    if not isinstance(first, dict):
        return None
    if first.get("latitude") is None or first.get("longitude") is None:
        return None
    return {"name": first.get("name") or "unknown", "latitude": first["latitude"], "longitude": first["longitude"]}


def _extract_daily_value(payload: object, variable: str) -> float | None:
    if not isinstance(payload, dict) or not isinstance(payload.get("daily"), dict):
        return None
    values = payload["daily"].get(variable)
    if not isinstance(values, list) or not values:
        return None
    try:
        return float(values[0])
    except (TypeError, ValueError):
        return None


def _threshold_probability(value: float, threshold: float, direction: str, variable: str | None) -> float:
    scale = {"temperature": 8.0, "precipitation": 0.35, "snow": 1.5, "wind": 8.0}.get(variable or "", 5.0)
    z = (value - threshold) / max(scale, 0.01)
    if direction == "below":
        z = -z
    return round(float(1.0 / (1.0 + math.exp(-z))), 6)
