from __future__ import annotations

from data_models.schemas import MarketCategory


def classify_market(title: str, event_category: str) -> MarketCategory:
    text = f"{title} {event_category}".lower()
    if any(k in text for k in ["temp", "rain", "snow", "weather", "noaa"]):
        return MarketCategory.WEATHER
    if any(k in text for k in ["cpi", "fed", "unemployment", "gdp", "macro"]):
        return MarketCategory.MACRO
    if any(k in text for k in ["breaking", "headline", "election", "poll", "news"]):
        return MarketCategory.NEWS
    return MarketCategory.GENERIC
