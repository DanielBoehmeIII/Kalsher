from __future__ import annotations

import math
import os
import re
from typing import Any

from pydantic import BaseModel, Field

from data.kalshi_client import ActiveMarket
from data.providers.base import BaseProviderClient, ProviderResult, ProviderStatus, utc_now_iso


class EntertainmentContract(BaseModel):
    query: str | None = None
    vertical: str = "unknown"
    metric: str = "unknown"
    entity_name: str | None = None
    platform: str = "unknown"
    entities: list[str] = Field(default_factory=list)
    threshold: float | None = None
    threshold_value: float | None = None
    threshold_unit: str | None = None
    direction: str | None = None
    comparison: str = "unknown"
    platform_hint: str | None = None
    deadline: str | None = None
    parse_confidence: float = 0.0
    confidence: float = 0.0
    missing_reason: str | None = None


class EntertainmentOpenDataClient(BaseProviderClient):
    """Open provider bundle for entertainment/culture markets.

    This intentionally avoids claiming exact outcome probabilities from weak public signals.
    It collects catalog/release/news-social context that the culture model can surface as
    evidence while leaving probability adjustments disabled unless a future calibrated
    provider supplies an explicit probability.
    """

    ITUNES_URL = "https://itunes.apple.com/search"
    MUSICBRAINZ_URL = "https://musicbrainz.org/ws/2/release/"
    REDDIT_SEARCH_URL = "https://www.reddit.com/search.json"
    TMDB_SEARCH_URL = "https://api.themoviedb.org/3/search/multi"
    TMDB_TRENDING_URL = "https://api.themoviedb.org/3/trending/all/week"
    YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
    YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
    WIKIMEDIA_PAGEVIEWS_URL = "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia.org/all-access/user/{title}/daily/{start}/{end}"

    def __init__(self) -> None:
        super().__init__(
            provider="entertainment_open_data",
            source_key="entertainment_culture_data",
            api_key_env=None,
            cache_ttl=900,
            timeout=float(os.getenv("ENTERTAINMENT_PROVIDER_TIMEOUT", "8.0")),
        )

    def fetch_context(self, contract: EntertainmentContract) -> ProviderResult:
        if not contract.query:
            return self.insufficient("missing_entertainment_query", contract.model_dump(), ["entertainment_query"])

        data: dict[str, Any] = {
            "available": False,
            "entertainment_query": contract.query,
            "entertainment_vertical": contract.vertical,
            "entertainment_entities": contract.entities,
            "entertainment_threshold": contract.threshold,
            "entertainment_direction": contract.direction,
            "platform_hint": contract.platform_hint,
            "parse_confidence": contract.parse_confidence,
        }
        missing: set[str] = set()
        provider_statuses: dict[str, str] = {}
        provider_errors: dict[str, str] = {}
        degraded = False

        tmdb = self._fetch_tmdb(contract)
        provider_statuses["tmdb"] = tmdb.status
        if tmdb.error:
            provider_errors["tmdb"] = tmdb.error
        if tmdb.status in {ProviderStatus.ACTIVE.value, ProviderStatus.DEGRADED_CACHE.value, ProviderStatus.NO_MATCH.value, ProviderStatus.UNSUPPORTED_CONTRACT.value, ProviderStatus.MISSING_KEY.value}:
            data.update(tmdb.data)
            degraded = degraded or tmdb.status == ProviderStatus.DEGRADED_CACHE.value
            missing.update(tmdb.missing_evidence)
        else:
            missing.update(tmdb.missing_evidence)

        youtube = self._fetch_youtube(contract)
        provider_statuses["youtube"] = youtube.status
        if youtube.error:
            provider_errors["youtube"] = youtube.error
        if youtube.status in {ProviderStatus.ACTIVE.value, ProviderStatus.DEGRADED_CACHE.value, ProviderStatus.NO_MATCH.value, ProviderStatus.UNSUPPORTED_CONTRACT.value, ProviderStatus.MISSING_KEY.value}:
            data.update(youtube.data)
            degraded = degraded or youtube.status == ProviderStatus.DEGRADED_CACHE.value
            missing.update(youtube.missing_evidence)
        else:
            missing.update(youtube.missing_evidence)

        wikimedia = self._fetch_wikimedia_pageviews(contract)
        provider_statuses["wikimedia_pageviews"] = wikimedia.status
        if wikimedia.error:
            provider_errors["wikimedia_pageviews"] = wikimedia.error
        if wikimedia.status in {ProviderStatus.ACTIVE.value, ProviderStatus.DEGRADED_CACHE.value, ProviderStatus.NO_MATCH.value, ProviderStatus.UNSUPPORTED_CONTRACT.value}:
            data.update(wikimedia.data)
            degraded = degraded or wikimedia.status == ProviderStatus.DEGRADED_CACHE.value
            missing.update(wikimedia.missing_evidence)
        else:
            missing.update(wikimedia.missing_evidence)

        if contract.vertical in {"music", "awards", "celebrity", "unknown", "social", "creator"}:
            itunes = self._fetch_itunes(contract)
            provider_statuses["itunes"] = itunes.status
            if itunes.error:
                provider_errors["itunes"] = itunes.error
            if itunes.status in {ProviderStatus.ACTIVE.value, ProviderStatus.DEGRADED_CACHE.value}:
                data.update(itunes.data)
                degraded = degraded or itunes.status == ProviderStatus.DEGRADED_CACHE.value
            else:
                missing.update(itunes.missing_evidence)

        if contract.vertical == "music" or contract.platform in {"spotify", "apple_music", "billboard"}:
            musicbrainz = self._fetch_musicbrainz(contract)
            provider_statuses["musicbrainz"] = musicbrainz.status
            if musicbrainz.error:
                provider_errors["musicbrainz"] = musicbrainz.error
            if musicbrainz.status in {ProviderStatus.ACTIVE.value, ProviderStatus.DEGRADED_CACHE.value}:
                data.update(musicbrainz.data)
                degraded = degraded or musicbrainz.status == ProviderStatus.DEGRADED_CACHE.value
            else:
                missing.update(musicbrainz.missing_evidence)

        if contract.vertical in {"social", "creator", "celebrity", "music", "awards", "unknown"}:
            reddit = self._fetch_reddit(contract)
            provider_statuses["reddit"] = reddit.status
            if reddit.error:
                provider_errors["reddit"] = reddit.error
            if reddit.status in {ProviderStatus.ACTIVE.value, ProviderStatus.DEGRADED_CACHE.value, ProviderStatus.NO_ADJUSTMENT.value}:
                data.update(reddit.data)
                degraded = degraded or reddit.status == ProviderStatus.DEGRADED_CACHE.value
            else:
                missing.update(reddit.missing_evidence)

        catalog_count = int(data.get("itunes_result_count") or 0) + int(data.get("musicbrainz_release_count") or 0)
        social_mentions = int(data.get("reddit_post_count") or 0)
        data["catalog_match_count"] = catalog_count
        data["social_mentions"] = social_mentions
        data["provider_statuses"] = provider_statuses
        data["entertainment_provider_statuses"] = provider_statuses
        if provider_errors:
            data["provider_errors"] = provider_errors
        data["attention_score"] = _attention_score(catalog_count=catalog_count, social_mentions=social_mentions, reddit_score=float(data.get("reddit_total_score") or 0.0))
        data["available"] = catalog_count > 0 or social_mentions > 0

        if data["available"]:
            return ProviderResult(
                source_key=self.source_key,
                status=ProviderStatus.DEGRADED_CACHE.value if degraded else ProviderStatus.ACTIVE.value,
                provider=self.provider,
                data=data,
                missing_evidence=sorted(missing),
                freshness=utc_now_iso(),
            )
        return ProviderResult(
            source_key=self.source_key,
            status=ProviderStatus.NO_ADJUSTMENT.value,
            provider=self.provider,
            data=data,
            missing_evidence=sorted(missing or {"entertainment_open_data"}),
            freshness=utc_now_iso(),
        )

    def _fetch_tmdb(self, contract: EntertainmentContract) -> ProviderResult:
        if contract.vertical not in {"film_tv", "awards", "celebrity"} and contract.platform != "tmdb":
            return ProviderResult(
                source_key=self.source_key,
                status=ProviderStatus.UNSUPPORTED_CONTRACT.value,
                provider="tmdb",
                data={"tmdb_supported": False},
                missing_evidence=[],
            )
        if not os.getenv("TMDB_API_KEY"):
            return ProviderResult(
                source_key=self.source_key,
                status=ProviderStatus.MISSING_KEY.value,
                provider="tmdb",
                data={"configured_env_key": "TMDB_API_KEY"},
                missing_evidence=["tmdb_data"],
            )
        if not contract.query:
            return ProviderResult(source_key=self.source_key, status=ProviderStatus.NO_MATCH.value, provider="tmdb", missing_evidence=["tmdb_data"])
        try:
            payload, degraded = self.cached_json(
                f"tmdb:search:{contract.query.lower()}",
                self.TMDB_SEARCH_URL,
                params={"api_key": os.getenv("TMDB_API_KEY"), "query": contract.query, "include_adult": "false", "language": "en-US", "page": 1},
                allow_degraded=True,
            )
            results = payload.get("results") if isinstance(payload, dict) else []
            items = [item for item in results if isinstance(item, dict)] if isinstance(results, list) else []
            if not items:
                return ProviderResult(source_key=self.source_key, status=ProviderStatus.NO_MATCH.value, provider="tmdb", data={"tmdb_match_count": 0}, missing_evidence=["tmdb_data"], freshness=utc_now_iso())
            top = items[0]
            return ProviderResult(
                source_key=self.source_key,
                status=ProviderStatus.DEGRADED_CACHE.value if degraded else ProviderStatus.ACTIVE.value,
                provider="tmdb",
                data={
                    "tmdb_match_count": len(items),
                    "tmdb_top_result": {
                        "id": top.get("id"),
                        "media_type": top.get("media_type"),
                        "title": top.get("title") or top.get("name"),
                        "release_date": top.get("release_date") or top.get("first_air_date"),
                        "popularity": top.get("popularity"),
                    },
                    "tmdb_popularity": top.get("popularity"),
                },
                freshness=utc_now_iso(),
            )
        except Exception as exc:
            return self.failed(exc, ["tmdb_data"])

    def _fetch_youtube(self, contract: EntertainmentContract) -> ProviderResult:
        if contract.platform != "youtube" and contract.metric != "views":
            return ProviderResult(source_key=self.source_key, status=ProviderStatus.UNSUPPORTED_CONTRACT.value, provider="youtube_data_api", data={"youtube_supported": False})
        if not os.getenv("YOUTUBE_API_KEY"):
            return ProviderResult(
                source_key=self.source_key,
                status=ProviderStatus.MISSING_KEY.value,
                provider="youtube_data_api",
                data={"configured_env_key": "YOUTUBE_API_KEY"},
                missing_evidence=["youtube_view_data"],
            )
        if not contract.query:
            return ProviderResult(source_key=self.source_key, status=ProviderStatus.NO_MATCH.value, provider="youtube_data_api", missing_evidence=["youtube_view_data"])
        try:
            video_id = _youtube_video_id(contract.query)
            if video_id is None:
                search_payload, _ = self.cached_json(
                    f"youtube:search:{contract.query.lower()}",
                    self.YOUTUBE_SEARCH_URL,
                    params={"key": os.getenv("YOUTUBE_API_KEY"), "part": "snippet", "type": "video", "q": contract.query, "maxResults": 1},
                    allow_degraded=True,
                )
                items = search_payload.get("items") if isinstance(search_payload, dict) else []
                if isinstance(items, list) and items:
                    item_id = items[0].get("id") if isinstance(items[0], dict) else None
                    if isinstance(item_id, dict):
                        video_id = item_id.get("videoId")
            if not video_id:
                return ProviderResult(source_key=self.source_key, status=ProviderStatus.NO_MATCH.value, provider="youtube_data_api", data={"youtube_match_count": 0}, missing_evidence=["youtube_view_data"], freshness=utc_now_iso())
            payload, degraded = self.cached_json(
                f"youtube:videos:{video_id}",
                self.YOUTUBE_VIDEOS_URL,
                params={"key": os.getenv("YOUTUBE_API_KEY"), "part": "statistics,snippet", "id": video_id},
                allow_degraded=True,
            )
            items = payload.get("items") if isinstance(payload, dict) else []
            item = items[0] if isinstance(items, list) and items and isinstance(items[0], dict) else {}
            stats = item.get("statistics") if isinstance(item, dict) else {}
            snippet = item.get("snippet") if isinstance(item, dict) else {}
            view_count = _as_float(stats.get("viewCount")) if isinstance(stats, dict) else None
            if view_count is None:
                return ProviderResult(source_key=self.source_key, status=ProviderStatus.NO_MATCH.value, provider="youtube_data_api", missing_evidence=["youtube_view_data"], freshness=utc_now_iso())
            return ProviderResult(
                source_key=self.source_key,
                status=ProviderStatus.DEGRADED_CACHE.value if degraded else ProviderStatus.ACTIVE.value,
                provider="youtube_data_api",
                data={
                    "youtube_video_id": video_id,
                    "youtube_view_count": int(view_count),
                    "youtube_like_count": None if not isinstance(stats, dict) else _as_float(stats.get("likeCount")),
                    "youtube_title": None if not isinstance(snippet, dict) else snippet.get("title"),
                    "direct_metric_provider": "youtube",
                    "direct_metric_name": "views",
                    "direct_metric_value": int(view_count),
                },
                freshness=utc_now_iso(),
            )
        except Exception as exc:
            text = str(exc).lower()
            if "429" in text or "quota" in text or "rate" in text:
                return ProviderResult(source_key=self.source_key, status=ProviderStatus.RATE_LIMITED.value, provider="youtube_data_api", missing_evidence=["youtube_view_data"], error=str(exc)[:300])
            return self.failed(exc, ["youtube_view_data"])

    def _fetch_wikimedia_pageviews(self, contract: EntertainmentContract) -> ProviderResult:
        if not contract.query:
            return ProviderResult(source_key=self.source_key, status=ProviderStatus.UNSUPPORTED_CONTRACT.value, provider="wikimedia_pageviews")
        try:
            from datetime import datetime, timedelta, timezone
            from urllib.parse import quote

            end = datetime.now(timezone.utc).date() - timedelta(days=1)
            start = end - timedelta(days=14)
            title = quote(contract.query.replace(" ", "_"), safe="")
            payload, degraded = self.cached_json(
                f"wikimedia:pageviews:{contract.query.lower()}",
                self.WIKIMEDIA_PAGEVIEWS_URL.format(title=title, start=start.strftime("%Y%m%d"), end=end.strftime("%Y%m%d")),
                headers={"User-Agent": os.getenv("WIKIMEDIA_USER_AGENT", "Kalsher/0.1 entertainment-context")},
                allow_degraded=True,
            )
            items = payload.get("items") if isinstance(payload, dict) else []
            views = [int(item.get("views") or 0) for item in items if isinstance(item, dict)]
            if not views:
                return ProviderResult(source_key=self.source_key, status=ProviderStatus.NO_MATCH.value, provider="wikimedia_pageviews", data={"wikimedia_pageviews_days": 0}, missing_evidence=["wikimedia_pageviews"], freshness=utc_now_iso())
            return ProviderResult(
                source_key=self.source_key,
                status=ProviderStatus.DEGRADED_CACHE.value if degraded else ProviderStatus.ACTIVE.value,
                provider="wikimedia_pageviews",
                data={
                    "wikimedia_pageviews_total": sum(views),
                    "wikimedia_pageviews_days": len(views),
                    "wikimedia_pageviews_latest": views[-1],
                    "wikimedia_context_only": True,
                },
                freshness=utc_now_iso(),
            )
        except Exception as exc:
            return self.failed(exc, ["wikimedia_pageviews"])

    def _fetch_itunes(self, contract: EntertainmentContract) -> ProviderResult:
        media, entity = _itunes_media_and_entity(contract)
        try:
            payload, degraded = self.cached_json(
                f"itunes:{media}:{entity}:{contract.query.lower()}",
                self.ITUNES_URL,
                params={"term": contract.query, "media": media, "entity": entity, "limit": 10, "country": os.getenv("ITUNES_COUNTRY", "US")},
                allow_degraded=True,
            )
            if not isinstance(payload, dict):
                return self.insufficient("itunes_non_dict_payload", {}, ["itunes_catalog_data"])
            results = payload.get("results")
            items = [item for item in results if isinstance(item, dict)] if isinstance(results, list) else []
            top = [
                {
                    "track_name": item.get("trackName"),
                    "artist_name": item.get("artistName"),
                    "collection_name": item.get("collectionName"),
                    "release_date": item.get("releaseDate"),
                    "kind": item.get("kind"),
                    "primary_genre": item.get("primaryGenreName"),
                }
                for item in items[:5]
            ]
            return ProviderResult(
                source_key=self.source_key,
                status=ProviderStatus.DEGRADED_CACHE.value if degraded else ProviderStatus.ACTIVE.value,
                provider="itunes_search_api",
                data={
                    "itunes_media": media,
                    "itunes_entity": entity,
                    "itunes_result_count": len(items),
                    "itunes_top_results": top,
                    "music_catalog_available": len(items) > 0 and media == "music",
                    "film_catalog_available": len(items) > 0 and media in {"movie", "tvShow"},
                },
                missing_evidence=[] if items else ["itunes_catalog_data"],
                freshness=utc_now_iso(),
            )
        except Exception as exc:
            return self.failed(exc, ["itunes_catalog_data"])

    def _fetch_musicbrainz(self, contract: EntertainmentContract) -> ProviderResult:
        try:
            payload, degraded = self.cached_json(
                f"musicbrainz:release:{contract.query.lower()}",
                self.MUSICBRAINZ_URL,
                params={"query": contract.query, "fmt": "json", "limit": 10},
                headers={"User-Agent": os.getenv("MUSICBRAINZ_USER_AGENT", "Kalsher/0.1 (research; contact@example.invalid)")},
                allow_degraded=True,
            )
            if not isinstance(payload, dict):
                return self.insufficient("musicbrainz_non_dict_payload", {}, ["musicbrainz_release_data"])
            releases = payload.get("releases")
            items = [item for item in releases if isinstance(item, dict)] if isinstance(releases, list) else []
            top = [
                {
                    "title": item.get("title"),
                    "date": item.get("date"),
                    "status": item.get("status"),
                    "score": item.get("score"),
                    "artist_credit": _artist_credit(item),
                }
                for item in items[:5]
            ]
            return ProviderResult(
                source_key=self.source_key,
                status=ProviderStatus.DEGRADED_CACHE.value if degraded else ProviderStatus.ACTIVE.value,
                provider="musicbrainz",
                data={"musicbrainz_release_count": len(items), "musicbrainz_top_releases": top},
                missing_evidence=[] if items else ["musicbrainz_release_data"],
                freshness=utc_now_iso(),
            )
        except Exception as exc:
            return self.failed(exc, ["musicbrainz_release_data"])

    def _fetch_reddit(self, contract: EntertainmentContract) -> ProviderResult:
        if os.getenv("SOCIAL_TREND_REDDIT_ENABLED", "1").lower() in {"0", "false", "no"}:
            return ProviderResult(
                source_key=self.source_key,
                status=ProviderStatus.DISABLED.value,
                provider="reddit_public_search",
                missing_evidence=["reddit_social_trend_data"],
            )
        try:
            payload, degraded = self.cached_json(
                f"reddit:search:{contract.query.lower()}",
                self.REDDIT_SEARCH_URL,
                params={"q": contract.query, "sort": "new", "t": os.getenv("SOCIAL_TREND_REDDIT_WINDOW", "week"), "limit": 25, "restrict_sr": "false"},
                headers={"User-Agent": os.getenv("REDDIT_USER_AGENT", "Kalsher/0.1 culture-trend-research")},
                allow_degraded=True,
            )
            posts = _reddit_posts(payload)
            total_score = sum(_as_float(post.get("score")) or 0.0 for post in posts)
            total_comments = sum(_as_float(post.get("num_comments")) or 0.0 for post in posts)
            top = [
                {
                    "title": post.get("title"),
                    "subreddit": post.get("subreddit"),
                    "score": post.get("score"),
                    "num_comments": post.get("num_comments"),
                    "created_utc": post.get("created_utc"),
                }
                for post in posts[:5]
            ]
            status = ProviderStatus.DEGRADED_CACHE.value if degraded else (ProviderStatus.ACTIVE.value if posts else ProviderStatus.NO_ADJUSTMENT.value)
            return ProviderResult(
                source_key=self.source_key,
                status=status,
                provider="reddit_public_search",
                data={
                    "reddit_post_count": len(posts),
                    "reddit_total_score": round(total_score, 4),
                    "reddit_total_comments": round(total_comments, 4),
                    "reddit_top_posts": top,
                },
                missing_evidence=[] if posts else ["reddit_social_trend_data"],
                freshness=utc_now_iso(),
            )
        except Exception as exc:
            return self.failed(exc, ["reddit_social_trend_data"])


def parse_entertainment_contract(market: ActiveMarket) -> EntertainmentContract:
    text = f"{market.title} {market.subtitle or ''}"
    upper = f"{market.market_id} {text} {market.category or ''} {' '.join(market.tags or ())}".upper()
    tokens = set(re.findall(r"[A-Z0-9]+", upper))
    vertical = "unknown"
    metric = "unknown"
    if {"MUSIC", "SONG", "ALBUM", "ARTIST", "BILLBOARD", "SPOTIFY", "STREAM", "STREAMS", "GRAMMY", "GRAMMYS"} & tokens:
        vertical = "music"
    if {"MOVIE", "FILM", "BOX", "OFFICE", "OSCAR", "OSCARS", "NETFLIX", "HBO", "DISNEY", "SHOW", "RENEWED", "TV"} & tokens:
        vertical = "film_tv"
    if {"TIKTOK", "INSTAGRAM", "YOUTUBE", "TWITTER", "X", "REDDIT", "HASHTAG", "TREND", "TRENDING", "MENTIONS", "FOLLOWERS", "VIEWS"} & tokens:
        vertical = "creator" if "YOUTUBE" in tokens else "social"
    if {"CELEBRITY", "TAYLOR", "SWIFT", "TRAVIS", "KELCE"} & tokens:
        vertical = "celebrity"
    if {"OSCAR", "OSCARS", "GRAMMY", "GRAMMYS", "EMMY", "EMMYS", "AWARD", "AWARDS"} & tokens:
        vertical = "awards"

    platform = "unknown"
    platform_map = {"APPLE": "apple_music", "BILLBOARD": "billboard", "YOUTUBE": "youtube", "TIKTOK": "tiktok", "INSTAGRAM": "instagram", "REDDIT": "reddit", "SPOTIFY": "spotify"}
    for platform_token in ("SPOTIFY", "APPLE", "BILLBOARD", "YOUTUBE", "TIKTOK", "INSTAGRAM", "NETFLIX", "HBO", "DISNEY", "REDDIT"):
        if platform_token in tokens:
            platform = platform_map.get(platform_token, platform_token.lower())
            break
    if vertical == "film_tv" and platform == "unknown":
        platform = "tmdb"
    if {"VIEW", "VIEWS"} & tokens:
        metric = "views"
    elif {"FOLLOWER", "FOLLOWERS"} & tokens:
        metric = "followers"
    elif {"MENTION", "MENTIONS", "TREND", "TRENDING", "HASHTAG"} & tokens:
        metric = "mentions"
    elif {"BOX", "OFFICE", "GROSS"} & tokens:
        metric = "box_office"
    elif {"WIN", "AWARD", "AWARDS", "OSCAR", "OSCARS", "GRAMMY", "GRAMMYS"} & tokens:
        metric = "award_win"
    elif {"CHART", "RANK", "BILLBOARD"} & tokens or "#1" in text:
        metric = "chart_rank"
    elif {"STREAM", "STREAMS"} & tokens:
        metric = "streams"
    elif {"RELEASE", "RENEWED", "RENEW"} & tokens:
        metric = "release"

    platform_hint = None if platform == "unknown" else platform

    entities = _extract_entities(text)
    query = _best_query(text, entities)
    threshold, threshold_unit = _parse_threshold_with_unit(upper)
    direction = "above" if re.search(r"\b(ABOVE|OVER|AT LEAST|MORE THAN|HIGHER|TOP)\b", upper) else None
    if direction is None and re.search(r"\b(BELOW|UNDER|LESS THAN|LOWER|FEWER)\b", upper):
        direction = "below"
    comparison = direction or "unknown"
    if metric == "award_win":
        comparison = "win"
    elif metric in {"views", "followers", "streams"} and direction == "above":
        comparison = "reach"
    elif metric == "release":
        comparison = "release_by"
    confidence = 0.15 + (0.25 if query else 0.0) + (0.20 if entities else 0.0) + (0.15 if vertical != "unknown" else 0.0) + (0.10 if threshold is not None else 0.0)
    missing_reason = None if query and vertical != "unknown" and metric != "unknown" else "unsupported_or_ambiguous_entertainment_contract"
    return EntertainmentContract(
        query=query,
        vertical=vertical,
        metric=metric,
        entity_name=query,
        platform=platform,
        entities=entities,
        threshold=threshold,
        threshold_value=threshold,
        threshold_unit=threshold_unit,
        direction=direction,
        comparison=comparison,
        platform_hint=platform_hint,
        parse_confidence=min(1.0, confidence),
        confidence=min(1.0, confidence),
        missing_reason=missing_reason,
    )


def _best_query(text: str, entities: list[str]) -> str | None:
    quoted = re.findall(r"[\"“”']([^\"“”']{2,80})[\"“”']", text)
    if quoted:
        return quoted[0].strip()
    if entities:
        return " ".join(entities[:2])
    cleaned = re.sub(r"\b(Will|the|a|an|by|before|after|above|below|over|under|yes|no|win|reach|hit|have|get|be)\b", " ", text, flags=re.IGNORECASE)
    tokens = [token for token in re.findall(r"[A-Za-z0-9]{3,}", cleaned) if token.lower() not in _STOP]
    return " ".join(tokens[:5]) if tokens else None


def _extract_entities(text: str) -> list[str]:
    stop = {"Will", "The", "A", "An", "Yes", "No", "Over", "Under", "Above", "Below", "Top", "Best"}
    entities: list[str] = []
    for candidate in re.findall(r"\b[A-Z][A-Za-z0-9&.'-]*(?:\s+[A-Z][A-Za-z0-9&.'-]*){0,3}\b", text):
        cleaned = " ".join(part for part in candidate.split() if part not in stop).strip()
        if cleaned and cleaned not in entities:
            entities.append(cleaned)
    return entities[:8]


def _parse_threshold(text: str) -> float | None:
    return _parse_threshold_with_unit(text)[0]


def _parse_threshold_with_unit(text: str) -> tuple[float | None, str | None]:
    match = re.search(r"(?:#\s*|NUMBER\s+)?(\d+)(?:\s*(?:ST|ND|RD|TH))?\b", text) if re.search(r"\b(#\s*1|NUMBER\s+1|RANK)\b", text) else None
    if match and re.search(r"\b(CHART|RANK|BILLBOARD|SPOTIFY|ALBUM|SONG)\b", text):
        return float(match.group(1)), "rank"
    match = re.search(r"\b(?:TOP|ABOVE|OVER|AT LEAST|MORE THAN|UNDER|BELOW|LESS THAN|REACH|HIT|GROSS)\s+\$?(\d+(?:,\d{3})*(?:\.\d+)?)([KMB])?\b", text)
    if not match:
        return None, None
    value = float(match.group(1).replace(",", ""))
    suffix = match.group(2)
    if suffix == "K":
        value *= 1_000
    elif suffix == "M":
        value *= 1_000_000
    elif suffix == "B":
        value *= 1_000_000_000
    unit = {"K": "count", "M": "count", "B": "count"}.get(suffix, "count")
    if "$" in text[max(0, match.start() - 8):match.start() + 8] or "GROSS" in text or "BOX" in text:
        unit = "usd"
    return value, unit


def _itunes_media_and_entity(contract: EntertainmentContract) -> tuple[str, str]:
    if contract.vertical == "film_tv":
        return "movie", "movie"
    if contract.vertical in {"social", "creator"}:
        return "all", "allTrack"
    if contract.vertical == "music":
        if contract.platform_hint in {"youtube", "tiktok"}:
            return "music", "musicVideo"
        return "music", "song"
    return "all", "allTrack"


def _youtube_video_id(query: str) -> str | None:
    match = re.search(r"(?:v=|youtu\.be/|youtube\.com/shorts/)([A-Za-z0-9_-]{6,})", query)
    return match.group(1) if match else None


def _artist_credit(item: dict[str, Any]) -> str | None:
    credits = item.get("artist-credit")
    if not isinstance(credits, list):
        return None
    names = [str(credit.get("name")) for credit in credits if isinstance(credit, dict) and credit.get("name")]
    return ", ".join(names) if names else None


def _reddit_posts(payload: object) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    children = data.get("children")
    if not isinstance(children, list):
        return []
    posts: list[dict[str, Any]] = []
    for child in children:
        if isinstance(child, dict) and isinstance(child.get("data"), dict):
            posts.append(child["data"])
    return posts


def _as_float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _attention_score(*, catalog_count: int, social_mentions: int, reddit_score: float) -> float:
    catalog_component = min(0.35, math.log1p(max(catalog_count, 0)) / 10.0)
    mention_component = min(0.40, math.log1p(max(social_mentions, 0)) / 8.0)
    score_component = min(0.25, math.log1p(max(reddit_score, 0.0)) / 18.0)
    return round(float(catalog_component + mention_component + score_component), 6)


_STOP = {
    "will", "market", "kalshi", "contract", "than", "with", "from", "have", "into", "best", "picture",
    "award", "awards", "song", "album", "artist", "movie", "film", "office", "box", "stream", "streams",
}
