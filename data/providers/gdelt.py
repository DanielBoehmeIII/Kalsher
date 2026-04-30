from __future__ import annotations

import re

from pydantic import BaseModel, Field

from data.kalshi_client import ActiveMarket
from data.providers.base import BaseProviderClient, ProviderResult, ProviderStatus, redact_error, utc_now_iso


class NewsQuery(BaseModel):
    query: str | None = None
    entities: list[str] = Field(default_factory=list)
    parse_confidence: float = 0.0


class GdeltNewsClient(BaseProviderClient):
    DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"

    def __init__(self) -> None:
        super().__init__(provider="gdelt", source_key="news_data", api_key_env=None, cache_ttl=600)

    def fetch_news(self, query: NewsQuery, *, source_key: str = "news_data") -> ProviderResult:
        if not query.query:
            return ProviderResult(source_key=source_key, status="insufficient_data", provider=self.provider, missing_evidence=[source_key], data={"reason": "missing_query"})
        try:
            payload, degraded = self.cached_json(
                f"gdelt:{source_key}:{query.query.lower()}",
                self.DOC_URL,
                params={
                    "query": query.query,
                    "mode": "artlist",
                    "format": "json",
                    "maxrecords": 25,
                    "sort": "datedesc",
                    "timespan": "7d",
                },
                allow_degraded=True,
            )
            articles = _articles(payload)
            if not articles:
                return ProviderResult(
                    source_key=source_key,
                    status=ProviderStatus.NO_ADJUSTMENT.value,
                    provider=self.provider,
                    data={"article_count": 0, "recent_mentions": 0, "source_count": 0, "query_used": query.query},
                    missing_evidence=[source_key],
                    freshness=utc_now_iso(),
                )
            sources = {str(item.get("sourceDomain") or item.get("domain") or "") for item in articles if isinstance(item, dict)}
            top = [
                {
                    "title": item.get("title"),
                    "url": item.get("url"),
                    "source": item.get("sourceDomain") or item.get("domain"),
                    "seendate": item.get("seendate"),
                }
                for item in articles[:5]
                if isinstance(item, dict)
            ]
            tones = [float(item["tone"]) for item in articles if isinstance(item, dict) and _is_number(item.get("tone"))]
            return ProviderResult(
                source_key=source_key,
                status=ProviderStatus.DEGRADED_CACHE.value if degraded else ProviderStatus.ACTIVE.value,
                provider=self.provider,
                data={
                    "available": True,
                    "article_count": len(articles),
                    "recent_mentions": len(articles),
                    "source_count": len([source for source in sources if source]),
                    "tone": round(sum(tones) / len(tones), 4) if tones else None,
                    "recency": _recency(articles),
                    "query_used": query.query,
                    "top_articles": top,
                    "parse_confidence": query.parse_confidence,
                },
                freshness=utc_now_iso(),
            )
        except Exception as exc:
            return ProviderResult(source_key=source_key, status="source_failed", provider=self.provider, missing_evidence=[source_key], error=redact_error(exc))


def parse_news_query(market: ActiveMarket) -> NewsQuery:
    text = f"{market.title} {market.subtitle or ''}"
    entities = _extract_entities(text)
    query = " ".join(f'"{entity}"' for entity in entities[:3]) if entities else None
    if query is None:
        cleaned = re.sub(r"\b(Will|the|a|an|by|before|after|above|below|over|under|yes|no)\b", " ", text, flags=re.IGNORECASE)
        tokens = [token for token in re.findall(r"[A-Za-z0-9]{4,}", cleaned) if token.lower() not in _STOP]
        query = " ".join(tokens[:5]) if tokens else None
    return NewsQuery(query=query, entities=entities, parse_confidence=min(1.0, 0.20 + 0.12 * len(entities)))


def _extract_entities(text: str) -> list[str]:
    stop = {"Will", "The", "A", "An", "Yes", "No", "Over", "Under", "Above", "Below", "This", "Today"}
    out: list[str] = []
    for candidate in re.findall(r"\b[A-Z][A-Za-z0-9&.'-]*(?:\s+[A-Z][A-Za-z0-9&.'-]*){0,3}\b", text):
        cleaned = " ".join(part for part in candidate.split() if part not in stop)
        if cleaned and cleaned not in out:
            out.append(cleaned)
    return out[:8]


_STOP = {"will", "market", "kalshi", "contract", "than", "with", "from", "have", "into"}


def _articles(payload: object) -> list[dict[str, object]]:
    if not isinstance(payload, dict):
        return []
    articles = payload.get("articles")
    return [item for item in articles if isinstance(item, dict)] if isinstance(articles, list) else []


def _is_number(value: object) -> bool:
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def _recency(articles: list[dict[str, object]]) -> str | None:
    dates = [str(item.get("seendate") or "") for item in articles]
    return min(dates) if dates else None
