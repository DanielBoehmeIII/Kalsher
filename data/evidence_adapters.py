from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
import re
import time
from typing import Any, Callable, Protocol

from cachetools import TTLCache as CachetoolsTTLCache
from pydantic import BaseModel, Field
from tenacity import retry, stop_after_attempt, wait_exponential

from data.kalshi_client import ActiveMarket
from data.providers.alpha_vantage import AlphaVantageFinancialClient, parse_price_contract
from data.providers.gdelt import GdeltNewsClient, parse_news_query
from data.providers.entertainment import EntertainmentOpenDataClient, parse_entertainment_contract
from data.providers.open_meteo import OpenMeteoWeatherClient, parse_weather_contract


class SourceStatus(BaseModel):
    source_key: str
    status: str
    provider: str
    error: str | None = None
    missing_evidence: list[str] = Field(default_factory=list)
    configured_env_key: str | None = None


class ProviderResult(BaseModel):
    source_key: str
    status: str
    provider: str
    data: dict[str, object] = Field(default_factory=dict)
    missing_evidence: list[str] = Field(default_factory=list)
    error: str | None = None
    freshness: str | None = None


class SportsContract(BaseModel):
    sport: str = "generic_sports"
    league: str | None = None
    market_form: str = "unknown_sports"
    teams: list[str] = Field(default_factory=list)
    players: list[str] = Field(default_factory=list)
    stat_targets: list[str] = Field(default_factory=list)
    thresholds: list[float] = Field(default_factory=list)
    leg_count: int = 1
    complexity_score: int = 1
    event_date: str | None = None
    side: str | None = None
    parse_confidence: float = 0.0
    is_parlay: bool = False


class TTLCache:
    def __init__(self, ttl_seconds: int = 300) -> None:
        self.ttl_seconds = ttl_seconds
        self._items: dict[str, tuple[float, Any]] = {}

    def get_or_set(self, key: str, loader: Callable[[], Any]) -> Any:
        now = time.monotonic()
        expires_at, value = self._items.get(key, (0.0, None))
        if expires_at > now:
            return value
        value = loader()
        self._items[key] = (now + self.ttl_seconds, value)
        return value


def missing_key_result(source_key: str, provider: str, missing_sources: tuple[str, ...]) -> EvidenceAdapterOutput:
    return EvidenceAdapterOutput(
        source_key=source_key,
        status="missing_key",
        evidence={
            "available": False,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "provider": provider,
            "configured_env_key": None,
            "missing_source_reason": f"no API key configured for {provider}",
        },
        missing_evidence=list(missing_sources),
    )


def not_implemented_result(
    source_key: str,
    provider: str,
    missing_sources: tuple[str, ...],
    configured_env_key: str | None,
) -> EvidenceAdapterOutput:
    return EvidenceAdapterOutput(
        source_key=source_key,
        status="not_implemented",
        evidence={
            "available": False,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "provider": provider,
            "configured_env_key": configured_env_key,
            "missing_source_reason": f"{provider} adapter is configured but no provider client is implemented",
        },
        missing_evidence=list(missing_sources),
    )


def source_failed_result(source_key: str, provider: str, error: Exception | str) -> EvidenceAdapterOutput:
    return EvidenceAdapterOutput(
        source_key=source_key,
        status="source_failed",
        evidence={
            "available": False,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "provider": provider,
            "missing_source_reason": f"{provider} request failed",
        },
        missing_evidence=[source_key],
        error=str(error),
    )


def _redact_error(error: Exception | str) -> str:
    text = str(error)
    for key, value in os.environ.items():
        if key.endswith("API_KEY") and value:
            text = text.replace(value, "***")
    return text[:300]


@retry(wait=wait_exponential(multiplier=0.25, min=0.25, max=2.0), stop=stop_after_attempt(2), reraise=True)
def safe_get_json(
    url: str,
    *,
    params: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 8.0,
) -> object:
    import httpx

    with httpx.Client(timeout=timeout) as client:
        response = client.get(url, params=params, headers=headers)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict | list):
        raise ValueError("provider returned non-JSON object/list")
    return payload


class BaseProviderClient:
    def __init__(
        self,
        *,
        provider: str,
        api_key_env: str,
        timeout: float = 8.0,
        cache_ttl: int = 300,
        enabled: bool = True,
    ) -> None:
        self.provider = provider
        self.api_key_env = api_key_env
        self.timeout = timeout
        self.enabled = enabled
        self.cache = CachetoolsTTLCache(maxsize=512, ttl=cache_ttl)

    @property
    def api_key_present(self) -> bool:
        return bool(os.getenv(self.api_key_env))

    @property
    def api_key(self) -> str | None:
        return os.getenv(self.api_key_env)

    def cached_json(
        self,
        cache_key: str,
        url: str,
        *,
        params: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
    ) -> object:
        if cache_key not in self.cache:
            self.cache[cache_key] = safe_get_json(url, params=params, headers=headers, timeout=self.timeout)
        return self.cache[cache_key]


class SportsOddsProviderClient(BaseProviderClient):
    SPORT_KEYS = {
        "basketball": "basketball_nba",
        "football": "americanfootball_nfl",
        "baseball": "baseball_mlb",
        "hockey": "icehockey_nhl",
        "soccer": "soccer_usa_mls",
    }

    def __init__(self, *, api_key_env: str = "SPORTS_ODDS_API_KEY") -> None:
        super().__init__(provider=os.getenv("SPORTS_ODDS_PROVIDER", "the_odds_api"), api_key_env=api_key_env)

    def fetch_probability(self, contract: SportsContract) -> ProviderResult:
        if not self.enabled or not self.api_key_present:
            return ProviderResult(
                source_key="sports_odds",
                status="missing_key",
                provider=self.provider,
                missing_evidence=["sports_odds"],
            )
        sport_key = self.SPORT_KEYS.get(contract.sport)
        if sport_key is None:
            return ProviderResult(
                source_key="sports_odds",
                status="insufficient_data",
                provider=self.provider,
                missing_evidence=["sports_odds"],
                data={"reason": "unsupported_sport", "sport": contract.sport},
            )
        try:
            payload = self.cached_json(
                f"odds:{sport_key}",
                f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds/",
                params={
                    "apiKey": self.api_key,
                    "regions": os.getenv("SPORTS_ODDS_REGIONS", "us"),
                    "markets": os.getenv("SPORTS_ODDS_MARKETS", "h2h,spreads,totals"),
                    "oddsFormat": os.getenv("SPORTS_ODDS_FORMAT", "american"),
                },
            )
            return self._extract_probability(payload, contract)
        except Exception as exc:
            return ProviderResult(
                source_key="sports_odds",
                status="source_failed",
                provider=self.provider,
                missing_evidence=["sports_odds"],
                error=_redact_error(exc),
            )

    def _extract_probability(self, payload: object, contract: SportsContract) -> ProviderResult:
        events = payload if isinstance(payload, list) else []
        best_event: dict[str, object] | None = None
        best_confidence = 0.0
        for event in events:
            if not isinstance(event, dict):
                continue
            confidence = _event_match_confidence(event, contract)
            if confidence > best_confidence:
                best_event = event
                best_confidence = confidence
        if best_event is None or best_confidence < 0.55:
            return ProviderResult(
                source_key="sports_odds",
                status="insufficient_data",
                provider=self.provider,
                missing_evidence=["sports_odds"],
                data={"match_confidence": round(best_confidence, 4), "reason": "ambiguous_or_unmatched_event"},
            )
        implied_probabilities = _event_implied_probabilities(best_event)
        if not implied_probabilities:
            return ProviderResult(
                source_key="sports_odds",
                status="insufficient_data",
                provider=self.provider,
                missing_evidence=["sports_odds"],
                data={"match_confidence": round(best_confidence, 4), "reason": "no_supported_bookmaker_prices"},
            )
        external_prob = _select_team_probability(implied_probabilities, contract)
        if external_prob is None:
            external_prob = sum(implied_probabilities.values()) / len(implied_probabilities)
        freshness = datetime.now(timezone.utc).isoformat()
        return ProviderResult(
            source_key="sports_odds",
            status="active",
            provider=self.provider,
            data={
                "implied_probability": round(float(external_prob), 6),
                "external_prob": round(float(external_prob), 6),
                "book_count": len(implied_probabilities),
                "match_confidence": round(best_confidence, 4),
                "matched_event": {
                    "home_team": best_event.get("home_team"),
                    "away_team": best_event.get("away_team"),
                    "commence_time": best_event.get("commence_time"),
                },
            },
            freshness=freshness,
        )


class RateLimitWindow:
    def __init__(self, min_interval_seconds: float = 0.25) -> None:
        self.min_interval_seconds = min_interval_seconds
        self._last_request_at = 0.0

    def wait(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.min_interval_seconds:
            time.sleep(self.min_interval_seconds - elapsed)
        self._last_request_at = time.monotonic()


class ProviderSlot(BaseModel):
    key: str
    label: str
    env_keys: tuple[str, ...]
    missing_sources: tuple[str, ...]


def parse_sports_contract(market: ActiveMarket) -> SportsContract:
    label = f"{market.market_id} {market.title} {market.subtitle or ''} {market.category or ''} {' '.join(market.tags or ())}"
    upper = label.upper()
    tokens = set(re.findall(r"[A-Z0-9]+", upper))
    sport = "generic_sports"
    league: str | None = None
    for candidate, keywords in {
        "basketball": {"NBA", "WNBA", "NCAAB", "BASKETBALL"},
        "football": {"NFL", "NCAAF", "FOOTBALL", "SUPERBOWL"},
        "baseball": {"MLB", "BASEBALL"},
        "hockey": {"NHL", "HOCKEY"},
        "soccer": {"SOCCER", "MLS", "EPL", "FIFA", "UEFA"},
        "tennis": {"TENNIS", "ATP", "WTA"},
    }.items():
        if keywords & tokens:
            sport = candidate
            league = sorted(keywords & tokens)[0]
            break
    market_form = "unknown_sports"
    if {"PARLAY", "MULTIGAME"} & tokens or re.search(r"\bAND\b|,", upper):
        market_form = "multi_leg_parlay"
    elif {"POINT", "POINTS", "REBOUND", "REBOUNDS", "ASSIST", "ASSISTS", "HIT", "HITS"} & tokens:
        market_form = "player_prop"
    elif {"SPREAD", "COVER", "COVERS"} & tokens:
        market_form = "spread"
    elif {"OVER", "UNDER", "TOTAL"} & tokens:
        market_form = "over_under"
    elif {"WIN", "WINS", "BEAT", "DEFEAT"} & tokens:
        market_form = "single_game_result"
    thresholds = [
        float(match)
        for match in re.findall(r"\b(\d+(?:\.\d+)?)\+?\b", upper)
        if float(match) < 1000
    ][:6]
    entities = _extract_named_entities(f"{market.title} {market.subtitle or ''}")
    teams = [entity for entity in entities if len(entity.split()) <= 4][:6]
    players = teams if market_form == "player_prop" else []
    leg_count = max(1, len(re.findall(r"\bAND\b|,|;", upper)) + (1 if "PARLAY" in tokens else 0) + 1)
    complexity_score = min(10, leg_count + len(thresholds) + len({"OVER", "UNDER", "BY", "AND", "OR"} & tokens))
    parse_confidence = min(
        1.0,
        0.15
        + (0.25 if sport != "generic_sports" else 0.0)
        + (0.25 if market_form != "unknown_sports" else 0.0)
        + (0.20 if teams else 0.0)
        + (0.15 if thresholds else 0.0),
    )
    date_match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", label)
    return SportsContract(
        sport=sport,
        league=league,
        market_form=market_form,
        teams=teams,
        players=players,
        stat_targets=[token.lower() for token in sorted(tokens & {"POINTS", "REBOUNDS", "ASSISTS", "HITS", "GOALS"})],
        thresholds=thresholds,
        leg_count=leg_count,
        complexity_score=complexity_score,
        event_date=date_match.group(1) if date_match else None,
        side="yes" if "YES" in tokens or "WILL" in tokens else None,
        parse_confidence=parse_confidence,
        is_parlay=market_form == "multi_leg_parlay",
    )


def _extract_named_entities(text: str) -> list[str]:
    stop = {
        "Will", "The", "A", "An", "Yes", "No", "Over", "Under", "Above", "Below",
        "At", "Least", "More", "Than", "Fewer", "Win", "Wins", "Beat", "Have",
    }
    entities: list[str] = []
    for candidate in re.findall(r"\b[A-Z][A-Za-z.'-]*(?:\s+[A-Z][A-Za-z.'-]*){0,3}\b", text):
        cleaned = " ".join(part for part in candidate.split() if part not in stop)
        if cleaned and cleaned not in entities:
            entities.append(cleaned)
    return entities[:8]


def _fuzzy_score(left: str, right: str) -> float:
    try:
        from rapidfuzz import fuzz

        return float(fuzz.token_set_ratio(left, right)) / 100.0
    except Exception:
        left_clean = left.lower().strip()
        right_clean = right.lower().strip()
        if left_clean and (left_clean in right_clean or right_clean in left_clean):
            return 0.95
        left_tokens = set(re.findall(r"[a-z0-9]+", left.lower()))
        right_tokens = set(re.findall(r"[a-z0-9]+", right.lower()))
        if not left_tokens or not right_tokens:
            return 0.0
        return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def _event_match_confidence(event: dict[str, object], contract: SportsContract) -> float:
    event_teams = [str(event.get("home_team") or ""), str(event.get("away_team") or "")]
    contract_teams = contract.teams
    if not contract_teams:
        return min(0.60, contract.parse_confidence)
    scores = [max(_fuzzy_score(team, event_team) for event_team in event_teams) for team in contract_teams]
    entity_score = sum(scores) / len(scores)
    date_score = 0.0
    if contract.event_date and str(event.get("commence_time") or "").startswith(contract.event_date):
        date_score = 0.15
    return min(1.0, 0.25 + 0.55 * entity_score + 0.20 * contract.parse_confidence + date_score)


def _american_to_probability(price: object) -> float | None:
    try:
        odds = float(price)
    except (TypeError, ValueError):
        return None
    if odds < 0:
        return abs(odds) / (abs(odds) + 100.0)
    if odds > 0:
        return 100.0 / (odds + 100.0)
    return None


def _event_implied_probabilities(event: dict[str, object]) -> dict[str, float]:
    by_team: dict[str, list[float]] = {}
    bookmakers = event.get("bookmakers")
    if not isinstance(bookmakers, list):
        return {}
    for bookmaker in bookmakers:
        if not isinstance(bookmaker, dict):
            continue
        markets = bookmaker.get("markets")
        if not isinstance(markets, list):
            continue
        for market in markets:
            if not isinstance(market, dict) or market.get("key") != "h2h":
                continue
            outcomes = market.get("outcomes")
            if not isinstance(outcomes, list):
                continue
            raw: dict[str, float] = {}
            for outcome in outcomes:
                if not isinstance(outcome, dict):
                    continue
                prob = _american_to_probability(outcome.get("price"))
                name = str(outcome.get("name") or "")
                if prob is not None and name:
                    raw[name] = prob
            total = sum(raw.values())
            if total <= 0:
                continue
            for name, prob in raw.items():
                by_team.setdefault(name, []).append(prob / total)
    return {team: sum(values) / len(values) for team, values in by_team.items() if values}


def _select_team_probability(probabilities: dict[str, float], contract: SportsContract) -> float | None:
    if not contract.teams:
        return None
    best_name: str | None = None
    best_score = 0.0
    for contract_team in contract.teams:
        for provider_team in probabilities:
            score = _fuzzy_score(contract_team, provider_team)
            if score > best_score:
                best_name = provider_team
                best_score = score
    if best_name is None or best_score < 0.55:
        return None
    return probabilities[best_name]


@dataclass(frozen=True, slots=True)
class EvidenceAdapterOutput:
    source_key: str
    status: str
    evidence: dict[str, object]
    missing_evidence: list[str]
    error: str | None = None

    def to_context_payload(self) -> dict[str, object]:
        payload = dict(self.evidence)
        payload.update(
            {
                "source_key": self.source_key,
                "source_status": self.status,
                "missing_evidence": self.missing_evidence,
                "error": self.error,
            }
        )
        return payload


class EvidenceAdapter(Protocol):
    source_key: str
    env_keys: tuple[str, ...]

    def collect(self, market: ActiveMarket) -> EvidenceAdapterOutput:
        ...


class OptionalEvidenceAdapter:
    source_key = "external_evidence"
    env_keys: tuple[str, ...] = ()
    missing_sources: tuple[str, ...] = ()
    provider_label = "external evidence provider"
    slots: tuple[ProviderSlot, ...] = ()

    def _configured_key(self) -> str | None:
        for key in self.env_keys:
            value = os.getenv(key)
            if value:
                return key
        return None

    def collect(self, market: ActiveMarket) -> EvidenceAdapterOutput:
        configured_key = self._configured_key()
        now = datetime.now(timezone.utc).isoformat()
        base_evidence: dict[str, object] = {
            "available": False,
            "as_of": now,
            "provider": self.provider_label,
            "configured_env_key": configured_key,
            "market_id": market.market_id,
        }
        if configured_key is None:
            return missing_key_result(self.source_key, self.provider_label, self.missing_sources)
        output = not_implemented_result(self.source_key, self.provider_label, self.missing_sources, configured_key)
        output.evidence.update(base_evidence)
        return output

    def source_status(self) -> SourceStatus:
        configured_key = self._configured_key()
        status = "configured" if configured_key else "missing_key"
        return SourceStatus(
            source_key=self.source_key,
            status=status,
            provider=self.provider_label,
            configured_env_key=configured_key,
            missing_evidence=list(self.missing_sources) if not configured_key else [],
        )


class SportsEvidenceAdapter(OptionalEvidenceAdapter):
    source_key = "sports_evidence"
    env_keys = (
        "SPORTS_ODDS_API_KEY",
        "SPORTS_STATS_API_KEY",
        "SPORTS_PLAYER_STATS_API_KEY",
        "SPORTS_TEAM_STATS_API_KEY",
        "SPORTS_INJURY_API_KEY",
        "SPORTS_SCHEDULE_API_KEY",
    )
    missing_sources = (
        "sports_odds",
        "player_stats",
        "team_stats",
        "injury_reports",
        "schedule_metadata",
    )
    provider_label = "sports evidence"
    slots = (
        ProviderSlot(key="odds", label="odds provider", env_keys=("SPORTS_ODDS_API_KEY",), missing_sources=("sports_odds",)),
        ProviderSlot(key="player_team_stats", label="player/team stats provider", env_keys=("SPORTS_STATS_API_KEY", "SPORTS_PLAYER_STATS_API_KEY", "SPORTS_TEAM_STATS_API_KEY"), missing_sources=("player_stats", "team_stats")),
        ProviderSlot(key="injuries", label="injury provider", env_keys=("SPORTS_INJURY_API_KEY",), missing_sources=("injury_reports",)),
        ProviderSlot(key="schedule", label="schedule provider", env_keys=("SPORTS_SCHEDULE_API_KEY",), missing_sources=("schedule_metadata",)),
    )

    def __init__(self, odds_client: object | None = None) -> None:
        if odds_client is None:
            from data.providers.the_odds_api import TheOddsApiSportsClient

            odds_client = TheOddsApiSportsClient()
        self.odds_client = odds_client

    def collect(self, market: ActiveMarket) -> EvidenceAdapterOutput:
        if not _has_any_token(market, {"NBA", "NFL", "MLB", "NHL", "SPORT", "SPORTS", "TEAM", "PLAYER", "GAME", "MATCH", "PARLAY", "WIN", "WINS", "BEAT"}):
            return _not_applicable(self.source_key, self.provider_label, market)
        now = datetime.now(timezone.utc).isoformat()
        contract = parse_sports_contract(market)
        statuses = {
            "odds": "missing_key" if not os.getenv("SPORTS_ODDS_API_KEY") else "configured",
            "stats": "missing_key" if not (os.getenv("SPORTS_STATS_API_KEY") or os.getenv("SPORTS_PLAYER_STATS_API_KEY") or os.getenv("SPORTS_TEAM_STATS_API_KEY")) else "not_implemented",
            "injury": "missing_key" if not os.getenv("SPORTS_INJURY_API_KEY") else "not_implemented",
            "schedule": "missing_key" if not os.getenv("SPORTS_SCHEDULE_API_KEY") else "not_implemented",
        }
        missing = set(self.missing_sources)
        provider_errors: dict[str, str] = {}
        evidence: dict[str, object] = {
            "available": False,
            "as_of": now,
            "provider": self.provider_label,
            "configured_env_key": self._configured_key(),
            "market_id": market.market_id,
            "odds_status": statuses["odds"],
            "stats_status": statuses["stats"],
            "injury_status": statuses["injury"],
            "schedule_status": statuses["schedule"],
            "provider_errors": provider_errors,
            "freshness": {},
            "mapped_sport": contract.sport,
            "mapped_league": contract.league,
            "mapped_teams": contract.teams,
            "mapped_players": contract.players,
            "sports_contract": contract.model_dump(),
        }
        if statuses["odds"] != "missing_key":
            odds_result = self.odds_client.fetch_probability(contract)
            statuses["odds"] = odds_result.status
            evidence["odds_status"] = odds_result.status
            evidence["odds_provider"] = odds_result.provider
            evidence["sports_odds"] = odds_result.data
            if odds_result.freshness:
                freshness = evidence["freshness"]
                if isinstance(freshness, dict):
                    freshness["sports_odds"] = odds_result.freshness
                evidence["provider_freshness"] = odds_result.freshness
            if odds_result.error:
                provider_errors["sports_odds"] = odds_result.error
            if odds_result.status == "active":
                missing.discard("sports_odds")
                evidence.update(odds_result.data)
                evidence["available"] = True
            else:
                missing.update(odds_result.missing_evidence)
        if statuses["stats"] == "not_implemented":
            evidence["stats_provider"] = os.getenv("SPORTS_STATS_PROVIDER") or "configured_stats_provider"
        if statuses["odds"] == "missing_key" and statuses["stats"] == "missing_key" and statuses["injury"] == "missing_key" and statuses["schedule"] == "missing_key":
            status = "missing_key"
        elif evidence["available"]:
            status = "active"
        else:
            status = "insufficient_data"
        return EvidenceAdapterOutput(
            source_key=self.source_key,
            status=status,
            evidence=evidence,
            missing_evidence=sorted(missing),
            error="; ".join(provider_errors.values()) if provider_errors else None,
        )


class PoliticsEvidenceAdapter(OptionalEvidenceAdapter):
    source_key = "polling_data"
    env_keys = (
        "POLLING_API_KEY",
        "POLLING_AVERAGES_API_KEY",
        "ELECTION_FORECAST_API_KEY",
        "APPROVAL_RATINGS_API_KEY",
        "PREDICTION_MARKET_COMPARISON_API_KEY",
    )
    missing_sources = ("polling_data", "election_forecast_data")
    provider_label = "politics evidence"
    slots = (
        ProviderSlot(key="news", label="GDELT news context", env_keys=("NEWS_PROVIDER",), missing_sources=("politics_news_context",)),
        ProviderSlot(key="polling", label="polling provider", env_keys=("POLLING_API_KEY", "POLLING_AVERAGES_API_KEY", "APPROVAL_RATINGS_API_KEY"), missing_sources=("polling_data",)),
        ProviderSlot(key="forecast", label="forecast provider", env_keys=("ELECTION_FORECAST_API_KEY",), missing_sources=("election_forecast_data",)),
    )

    def __init__(self, news_client: GdeltNewsClient | None = None) -> None:
        self.news_client = news_client or GdeltNewsClient()

    def collect(self, market: ActiveMarket) -> EvidenceAdapterOutput:
        if not _has_any_token(market, {"ELECTION", "ELECTIONS", "PRESIDENT", "SENATE", "HOUSE", "CONGRESS", "GOVERNOR", "MAYOR", "PARTY", "DEMOCRAT", "REPUBLICAN", "CANDIDATE", "NOMINEE", "PRIMARY", "POLL", "DEBATE", "VOTE", "BALLOT"}):
            return _not_applicable(self.source_key, self.provider_label, market)
        missing = set(self.missing_sources)
        query = parse_news_query(market)
        result = self.news_client.fetch_news(query, source_key=self.source_key)
        evidence = {
            "available": result.status in {"active", "degraded_cache", "no_adjustment"},
            "as_of": datetime.now(timezone.utc).isoformat(),
            "provider": self.provider_label,
            "news_provider": result.provider,
            "news_status": result.status,
            "market_id": market.market_id,
            "polling_status": "missing_key" if not (os.getenv("POLLING_API_KEY") or os.getenv("POLLING_AVERAGES_API_KEY")) else "not_implemented",
            "forecast_status": "missing_key" if not os.getenv("ELECTION_FORECAST_API_KEY") else "not_implemented",
            **result.data,
        }
        if result.status in {"active", "degraded_cache", "no_adjustment"}:
            missing.discard("politics_news_context")
        if result.error:
            evidence["provider_errors"] = {"gdelt": result.error}
        status = "active" if evidence.get("article_count", 0) else "insufficient_data"
        if result.status == "source_failed":
            status = "source_failed"
        return EvidenceAdapterOutput(self.source_key, status, evidence, sorted(missing), result.error)

    def source_status(self) -> SourceStatus:
        return SourceStatus(source_key=self.source_key, status="configured", provider=self.provider_label, missing_evidence=list(self.missing_sources))


class WeatherEvidenceAdapter(OptionalEvidenceAdapter):
    source_key = "weather_data"
    env_keys = (
        "WEATHER_PROVIDER",
        "WEATHER_API_KEY",
        "NOAA_API_KEY",
        "HURRICANE_DATA_API_KEY",
        "CLIMATE_NORMALS_API_KEY",
    )
    missing_sources = ("weather_forecast", "climate_normals", "storm_data")
    provider_label = "weather evidence"
    slots = (
        ProviderSlot(key="forecast", label="Open-Meteo forecast provider", env_keys=("WEATHER_PROVIDER",), missing_sources=("weather_forecast",)),
        ProviderSlot(key="normals", label="historical normals provider", env_keys=("CLIMATE_NORMALS_API_KEY",), missing_sources=("climate_normals",)),
    )

    def __init__(self, weather_client: OpenMeteoWeatherClient | None = None) -> None:
        self.weather_client = weather_client or OpenMeteoWeatherClient()

    def collect(self, market: ActiveMarket) -> EvidenceAdapterOutput:
        if not _has_any_token(market, {"WEATHER", "RAIN", "RAINFALL", "PRECIPITATION", "SNOW", "TEMPERATURE", "TEMP", "DEGREES", "WIND", "STORM", "HURRICANE", "CLIMATE"}):
            return _not_applicable(self.source_key, self.provider_label, market)
        contract = parse_weather_contract(market)
        result = self.weather_client.fetch_probability(contract)
        missing = set(self.missing_sources)
        evidence = {
            "available": result.status in {"active", "degraded_cache"},
            "as_of": datetime.now(timezone.utc).isoformat(),
            "provider": self.provider_label,
            "forecast_provider": result.provider,
            "weather_provider_status": result.status,
            "market_id": market.market_id,
            "weather_contract": contract.model_dump(),
            **result.data,
        }
        if result.status in {"active", "degraded_cache"}:
            missing.discard("weather_forecast")
            if result.freshness:
                evidence["weather_freshness"] = result.freshness
                evidence["provider_freshness"] = result.freshness
        else:
            missing.update(result.missing_evidence)
        status = result.status
        return EvidenceAdapterOutput(self.source_key, status, evidence, sorted(missing), result.error)

    def source_status(self) -> SourceStatus:
        return SourceStatus(source_key=self.source_key, status="configured", provider=self.provider_label, missing_evidence=["climate_normals", "storm_data"])


class FinancialEvidenceAdapter(OptionalEvidenceAdapter):
    source_key = "financial_market_data"
    env_keys = (
        "ALPHA_VANTAGE_API_KEY",
        "FINANCIAL_API_KEY",
        "FINANCIAL_MARKET_DATA_API_KEY",
        "STOCK_QUOTE_API_KEY",
        "EARNINGS_CALENDAR_API_KEY",
        "OPTIONS_IV_API_KEY",
        "COMPANY_FUNDAMENTALS_API_KEY",
    )
    missing_sources = ("stock_index_quotes", "earnings_calendar", "options_implied_volatility", "company_fundamentals")
    provider_label = "financial evidence"
    slots = (
        ProviderSlot(key="quotes", label="Alpha Vantage stock/index quote provider", env_keys=("ALPHA_VANTAGE_API_KEY", "FINANCIAL_MARKET_DATA_API_KEY", "STOCK_QUOTE_API_KEY"), missing_sources=("stock_index_quotes",)),
        ProviderSlot(key="earnings", label="earnings calendar provider", env_keys=("EARNINGS_CALENDAR_API_KEY",), missing_sources=("earnings_calendar",)),
    )

    def __init__(self, financial_client: AlphaVantageFinancialClient | None = None) -> None:
        self.financial_client = financial_client or AlphaVantageFinancialClient()

    def collect(self, market: ActiveMarket) -> EvidenceAdapterOutput:
        if not _has_any_token(market, {"SPY", "QQQ", "DOW", "NASDAQ", "RUSSELL", "STOCK", "SHARES", "EARNINGS", "REVENUE", "EPS", "TESLA", "TSLA", "NVDA", "NVIDIA", "AAPL", "APPLE", "MSFT", "MICROSOFT", "MARKETCAP", "IPO"}):
            return _not_applicable(self.source_key, self.provider_label, market)
        contract = parse_price_contract(market)
        result = self.financial_client.fetch_quote(contract)
        missing = set(self.missing_sources)
        evidence = {
            "available": result.status in {"active", "degraded_cache"},
            "as_of": datetime.now(timezone.utc).isoformat(),
            "provider": self.provider_label,
            "quote_provider": result.provider,
            "financial_provider_status": result.status,
            "market_id": market.market_id,
            "financial_contract": contract.model_dump(),
            **result.data,
        }
        if result.status in {"active", "degraded_cache"}:
            missing.discard("stock_index_quotes")
            if result.freshness:
                evidence["financial_freshness"] = result.freshness
                evidence["provider_freshness"] = result.freshness
        else:
            missing.update(result.missing_evidence)
        return EvidenceAdapterOutput(self.source_key, result.status, evidence, sorted(missing), result.error)


class CultureEvidenceAdapter(OptionalEvidenceAdapter):
    source_key = "culture_news_data"
    env_keys = (
        "NEWS_PROVIDER",
        "NEWS_API_KEY",
        "CULTURE_NEWS_API_KEY",
        "BOX_OFFICE_API_KEY",
        "MUSIC_CHART_API_KEY",
        "SOCIAL_TREND_API_KEY",
        "SOCIAL_TREND_REDDIT_ENABLED",
        "REDDIT_USER_AGENT",
        "MUSICBRAINZ_USER_AGENT",
        "AWARDS_PREDICTION_API_KEY",
        "TMDB_API_KEY",
        "YOUTUBE_API_KEY",
        "WIKIMEDIA_USER_AGENT",
    )
    missing_sources = ("news_data", "box_office_data", "music_chart_data", "social_trend_data", "awards_prediction_data", "tmdb_data", "youtube_view_data")
    provider_label = "culture evidence"
    slots = (
        ProviderSlot(key="news", label="GDELT news provider", env_keys=("NEWS_PROVIDER", "CULTURE_NEWS_API_KEY"), missing_sources=("news_data",)),
        ProviderSlot(key="catalog", label="Apple iTunes + MusicBrainz catalog/release data", env_keys=("MUSICBRAINZ_USER_AGENT", "ITUNES_COUNTRY"), missing_sources=("music_chart_data",)),
        ProviderSlot(key="social", label="Reddit public search social trend data", env_keys=("REDDIT_USER_AGENT", "SOCIAL_TREND_REDDIT_ENABLED"), missing_sources=("social_trend_data",)),
        ProviderSlot(key="box_office", label="box office provider", env_keys=("BOX_OFFICE_API_KEY",), missing_sources=("box_office_data",)),
        ProviderSlot(key="awards", label="awards prediction provider", env_keys=("AWARDS_PREDICTION_API_KEY",), missing_sources=("awards_prediction_data",)),
        ProviderSlot(key="tmdb", label="TMDB film/TV context provider", env_keys=("TMDB_API_KEY",), missing_sources=("tmdb_data",)),
        ProviderSlot(key="youtube", label="YouTube direct view-count provider", env_keys=("YOUTUBE_API_KEY",), missing_sources=("youtube_view_data",)),
        ProviderSlot(key="wikimedia", label="Wikimedia pageviews context provider", env_keys=("WIKIMEDIA_USER_AGENT",), missing_sources=("wikimedia_pageviews",)),
    )

    def __init__(
        self,
        news_client: GdeltNewsClient | None = None,
        entertainment_client: EntertainmentOpenDataClient | None = None,
    ) -> None:
        self.news_client = news_client or GdeltNewsClient()
        self.entertainment_client = entertainment_client or EntertainmentOpenDataClient()

    def collect(self, market: ActiveMarket) -> EvidenceAdapterOutput:
        if not _has_any_token(
            market,
            {
                "OSCAR", "OSCARS", "GRAMMY", "GRAMMYS", "EMMY", "EMMYS", "MOVIE", "FILM", "BOX", "OFFICE",
                "CELEBRITY", "MUSIC", "ALBUM", "BILLBOARD", "ARTIST", "STREAMING", "STREAM", "STREAMS", "SPOTIFY",
                "APPLE", "YOUTUBE", "TIKTOK", "INSTAGRAM", "TWITTER", "REDDIT", "HASHTAG", "TREND", "TRENDING",
                "NETFLIX", "HBO", "DISNEY", "MAX", "HULU", "TAYLOR", "SWIFT", "TRAILER", "RELEASE", "RENEWED",
            },
        ):
            return _not_applicable(self.source_key, self.provider_label, market)

        news_result = self.news_client.fetch_news(parse_news_query(market), source_key=self.source_key)
        entertainment_contract = parse_entertainment_contract(market)
        entertainment_result = self.entertainment_client.fetch_context(entertainment_contract)
        missing = set(self.missing_sources)
        provider_errors: dict[str, str] = {}
        freshness: dict[str, str] = {}
        evidence = {
            "available": False,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "provider": self.provider_label,
            "news_provider": news_result.provider,
            "news_status": news_result.status,
            "entertainment_provider": entertainment_result.provider,
            "entertainment_status": entertainment_result.status,
            "market_id": market.market_id,
            "entertainment_contract": entertainment_contract.model_dump(),
            **news_result.data,
            **entertainment_result.data,
        }
        if news_result.status in {"active", "degraded_cache", "no_adjustment"}:
            missing.discard("news_data")
            if news_result.freshness:
                freshness["news_data"] = news_result.freshness
        else:
            missing.update(news_result.missing_evidence)
        if entertainment_result.status in {"active", "degraded_cache", "no_adjustment"}:
            if evidence.get("music_catalog_available"):
                missing.discard("music_chart_data")
            if evidence.get("tmdb_match_count"):
                missing.discard("tmdb_data")
            if evidence.get("youtube_view_count") is not None:
                missing.discard("youtube_view_data")
            if evidence.get("reddit_post_count") is not None:
                missing.discard("social_trend_data")
            if entertainment_result.freshness:
                freshness["entertainment_open_data"] = entertainment_result.freshness
        else:
            missing.update(entertainment_result.missing_evidence)
        if news_result.error:
            provider_errors["news"] = news_result.error
        if entertainment_result.error:
            provider_errors["entertainment"] = entertainment_result.error
        if provider_errors:
            existing = evidence.get("provider_errors")
            merged_errors = dict(existing) if isinstance(existing, dict) else {}
            merged_errors.update(provider_errors)
            evidence["provider_errors"] = merged_errors
        if freshness:
            evidence["freshness"] = freshness
            evidence["provider_freshness"] = max(freshness.values())
        evidence["available"] = bool(evidence.get("article_count") or evidence.get("catalog_match_count") or evidence.get("social_mentions"))
        if news_result.status == "source_failed" and entertainment_result.status == "source_failed":
            status = "source_failed"
        elif evidence["available"]:
            status = "active"
        elif news_result.status in {"active", "degraded_cache", "no_adjustment"} or entertainment_result.status in {"active", "degraded_cache", "no_adjustment"}:
            status = "no_adjustment"
        else:
            status = "insufficient_data"
        error = "; ".join(provider_errors.values()) if provider_errors else None
        return EvidenceAdapterOutput(self.source_key, status, evidence, sorted(missing), error)

    def source_status(self) -> SourceStatus:
        return SourceStatus(
            source_key=self.source_key,
            status="configured",
            provider=self.provider_label,
            missing_evidence=["box_office_data", "awards_prediction_data"],
        )


class LegalGeoEvidenceAdapter(OptionalEvidenceAdapter):
    source_key = "legal_geo_news_data"
    env_keys = (
        "NEWS_PROVIDER",
        "NEWS_API_KEY",
        "LEGAL_NEWS_API_KEY",
        "GOVERNMENT_FEEDS_API_KEY",
        "COURT_DOCKET_API_KEY",
        "GEOPOLITICAL_DATA_API_KEY",
        "REGULATORY_FEEDS_API_KEY",
    )
    missing_sources = ("legal_news", "government_feeds", "court_dockets", "geopolitical_data", "regulatory_feeds")
    provider_label = "legal/geopolitical evidence"
    slots = (
        ProviderSlot(key="news", label="GDELT legal/geopolitical news provider", env_keys=("NEWS_PROVIDER", "LEGAL_NEWS_API_KEY", "GEOPOLITICAL_DATA_API_KEY"), missing_sources=("legal_news", "geopolitical_data")),
        ProviderSlot(key="government_feeds", label="regulatory/government feed provider", env_keys=("GOVERNMENT_FEEDS_API_KEY", "REGULATORY_FEEDS_API_KEY"), missing_sources=("government_feeds", "regulatory_feeds")),
    )

    def __init__(self, news_client: GdeltNewsClient | None = None) -> None:
        self.news_client = news_client or GdeltNewsClient()

    def collect(self, market: ActiveMarket) -> EvidenceAdapterOutput:
        if not _has_any_token(market, {"LAWSUIT", "COURT", "SUPREME", "RULING", "INDICTMENT", "CONVICTION", "TRIAL", "REGULATION", "REGULATORY", "BAN", "SANCTIONS", "WAR", "CEASEFIRE", "TREATY", "NATO", "UKRAINE", "RUSSIA", "ISRAEL", "IRAN", "GOVERNMENT"}):
            return _not_applicable(self.source_key, self.provider_label, market)
        result = self.news_client.fetch_news(parse_news_query(market), source_key=self.source_key)
        missing = set(self.missing_sources)
        evidence = {
            "available": result.status in {"active", "degraded_cache", "no_adjustment"},
            "as_of": datetime.now(timezone.utc).isoformat(),
            "provider": self.provider_label,
            "news_provider": result.provider,
            "news_status": result.status,
            "market_id": market.market_id,
            **result.data,
        }
        if result.status in {"active", "degraded_cache", "no_adjustment"}:
            missing.discard("legal_news")
            missing.discard("geopolitical_data")
            if result.freshness:
                evidence["news_freshness"] = result.freshness
                evidence["provider_freshness"] = result.freshness
        else:
            missing.update(result.missing_evidence)
        return EvidenceAdapterOutput(self.source_key, result.status, evidence, sorted(missing), result.error)

    def source_status(self) -> SourceStatus:
        return SourceStatus(source_key=self.source_key, status="configured", provider=self.provider_label, missing_evidence=["government_feeds", "court_dockets", "regulatory_feeds"])


class CommodityEvidenceAdapter(OptionalEvidenceAdapter):
    source_key = "commodity_price_data"
    env_keys = (
        "ALPHA_VANTAGE_API_KEY",
        "COMMODITY_API_KEY",
        "COMMODITY_PRICE_API_KEY",
        "FUTURES_MARKET_DATA_API_KEY",
        "ENERGY_MARKET_DATA_API_KEY",
    )
    missing_sources = ("commodity_price_data", "commodity_futures_data")
    provider_label = "commodity evidence"
    slots = (
        ProviderSlot(key="prices", label="Alpha Vantage commodity price provider", env_keys=("ALPHA_VANTAGE_API_KEY", "COMMODITY_PRICE_API_KEY", "ENERGY_MARKET_DATA_API_KEY"), missing_sources=("commodity_price_data",)),
        ProviderSlot(key="futures", label="futures/spot provider", env_keys=("FUTURES_MARKET_DATA_API_KEY",), missing_sources=("commodity_futures_data",)),
    )

    def __init__(self, commodity_client: AlphaVantageFinancialClient | None = None) -> None:
        self.commodity_client = commodity_client or AlphaVantageFinancialClient()

    def collect(self, market: ActiveMarket) -> EvidenceAdapterOutput:
        if not _has_any_token(market, {"WTI", "BRENT", "OIL", "CRUDE", "NATURAL", "NATGAS", "GAS", "GOLD", "SILVER", "COPPER", "WHEAT", "CORN", "SOY", "SOYBEANS", "ENERGY"}):
            return _not_applicable(self.source_key, self.provider_label, market)
        commodity, threshold, direction = _parse_commodity_contract(market)
        result = self.commodity_client.fetch_commodity(commodity, threshold, direction)
        missing = set(self.missing_sources)
        evidence = {
            "available": result.status in {"active", "degraded_cache"},
            "as_of": datetime.now(timezone.utc).isoformat(),
            "provider": self.provider_label,
            "commodity_provider": result.provider,
            "commodity_provider_status": result.status,
            "market_id": market.market_id,
            "commodity": commodity,
            "threshold": threshold,
            "direction": direction,
            **result.data,
        }
        if result.status in {"active", "degraded_cache"}:
            missing.discard("commodity_price_data")
            if result.freshness:
                evidence["commodity_freshness"] = result.freshness
                evidence["provider_freshness"] = result.freshness
        else:
            missing.update(result.missing_evidence)
        return EvidenceAdapterOutput(self.source_key, result.status, evidence, sorted(missing), result.error)


def _parse_commodity_contract(market: ActiveMarket) -> tuple[str | None, float | None, str | None]:
    label = f"{market.market_id} {market.title} {market.subtitle or ''}".upper()
    commodity = None
    for candidate, keywords in {
        "wti": {"WTI"},
        "brent": {"BRENT"},
        "oil": {"OIL", "CRUDE"},
        "natural_gas": {"NATURAL", "NATGAS"},
        "gold": {"GOLD"},
        "silver": {"SILVER"},
        "copper": {"COPPER"},
        "wheat": {"WHEAT"},
        "corn": {"CORN"},
        "soybeans": {"SOY", "SOYBEANS"},
    }.items():
        if keywords & set(re.findall(r"[A-Z0-9]+", label)):
            commodity = candidate
            break
    value_match = re.search(r"\$?(\d+(?:,\d{3})*(?:\.\d+)?)\b", label)
    threshold = float(value_match.group(1).replace(",", "")) if value_match else None
    direction = "above" if re.search(r"\b(ABOVE|OVER|AT LEAST|MORE THAN|HIGHER)\b", label) else None
    if direction is None and re.search(r"\b(BELOW|UNDER|LESS THAN|LOWER)\b", label):
        direction = "below"
    return commodity, threshold, direction


def _market_tokens(market: ActiveMarket) -> set[str]:
    text = f"{market.market_id} {market.title} {market.subtitle or ''} {market.category or ''} {' '.join(market.tags or ())}".upper()
    return set(re.findall(r"[A-Z0-9]+", text))


def _has_any_token(market: ActiveMarket, tokens: set[str]) -> bool:
    return bool(_market_tokens(market) & tokens)


def _not_applicable(source_key: str, provider: str, market: ActiveMarket) -> EvidenceAdapterOutput:
    return EvidenceAdapterOutput(
        source_key=source_key,
        status="not_applicable",
        evidence={
            "available": False,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "provider": provider,
            "market_id": market.market_id,
            "missing_source_reason": "adapter not applicable to classified market text",
        },
        missing_evidence=[],
    )


class DomainEvidenceAdapters:
    def __init__(self, adapters: list[EvidenceAdapter] | None = None) -> None:
        self.adapters = adapters or [
            SportsEvidenceAdapter(),
            PoliticsEvidenceAdapter(),
            WeatherEvidenceAdapter(),
            FinancialEvidenceAdapter(),
            CultureEvidenceAdapter(),
            LegalGeoEvidenceAdapter(),
            CommodityEvidenceAdapter(),
        ]
        self.last_statuses: dict[str, str] = {}
        self.last_errors: dict[str, str | None] = {}
        self.last_missing_evidence: dict[str, list[str]] = {}

    def collect(self, market: ActiveMarket) -> dict[str, object]:
        external_datasets: dict[str, object] = {}
        statuses: dict[str, str] = {}
        errors: dict[str, str | None] = {}
        missing: dict[str, list[str]] = {}
        for adapter in self.adapters:
            try:
                output = adapter.collect(market)
            except Exception as exc:
                output = EvidenceAdapterOutput(
                    source_key=adapter.source_key,
                    status="error",
                    evidence={
                        "available": False,
                        "missing_source_reason": f"{adapter.source_key} adapter failed",
                    },
                    missing_evidence=[adapter.source_key],
                    error=str(exc),
                )
            external_datasets[output.source_key] = output.to_context_payload()
            statuses[output.source_key] = output.status
            errors[output.source_key] = output.error
            missing[output.source_key] = output.missing_evidence
        self.last_statuses = statuses
        self.last_errors = errors
        self.last_missing_evidence = missing
        return external_datasets

    def status_snapshot(self) -> dict[str, object]:
        if not self.last_statuses:
            source_statuses = [
                getattr(adapter, "source_status")().model_dump()
                for adapter in self.adapters
                if hasattr(adapter, "source_status")
            ]
            statuses = {item["source_key"]: item["status"] for item in source_statuses}
            for adapter in self.adapters:
                statuses.setdefault(adapter.source_key, "configured" if getattr(adapter, "_configured_key")() else "missing_key")
            missing = {
                adapter.source_key: list(getattr(adapter, "missing_sources", ()))
                for adapter in self.adapters
                if statuses[adapter.source_key] == "missing_key"
            }
            return {
                "statuses": statuses,
                "errors": {adapter.source_key: None for adapter in self.adapters},
                "missing_evidence": missing,
                "adapters": [adapter.source_key for adapter in self.adapters],
                "source_statuses": source_statuses,
                "provider_slots": self.provider_slots(),
            }
        return {
            "statuses": dict(self.last_statuses),
            "errors": dict(self.last_errors),
            "missing_evidence": {key: list(value) for key, value in self.last_missing_evidence.items()},
            "adapters": [adapter.source_key for adapter in self.adapters],
            "source_statuses": [
                getattr(adapter, "source_status")().model_dump()
                for adapter in self.adapters
                if hasattr(adapter, "source_status")
            ],
            "provider_slots": self.provider_slots(),
        }

    def env_key_presence(self) -> dict[str, bool]:
        keys = sorted({key for adapter in self.adapters for key in adapter.env_keys})
        return {key: bool(os.getenv(key)) for key in keys}

    def provider_slots(self) -> dict[str, list[dict[str, object]]]:
        slots: dict[str, list[dict[str, object]]] = {}
        for adapter in self.adapters:
            adapter_slots = getattr(adapter, "slots", ())
            slots[adapter.source_key] = [
                {
                    "key": slot.key,
                    "label": slot.label,
                    "env_key_present": any(bool(os.getenv(key)) for key in slot.env_keys),
                    "missing_sources": list(slot.missing_sources),
                }
                for slot in adapter_slots
            ]
        return slots
