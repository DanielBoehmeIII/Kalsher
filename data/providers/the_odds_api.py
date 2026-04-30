from __future__ import annotations

import os
import re

from data.evidence_adapters import SportsContract
from data.providers.base import BaseProviderClient, ProviderResult, ProviderStatus, utc_now_iso


class TheOddsApiSportsClient(BaseProviderClient):
    SPORT_KEYS = {
        "basketball": "basketball_nba",
        "football": "americanfootball_nfl",
        "baseball": "baseball_mlb",
        "hockey": "icehockey_nhl",
        "soccer": "soccer_usa_mls",
    }

    def __init__(self, *, api_key_env: str = "SPORTS_ODDS_API_KEY") -> None:
        super().__init__(provider=os.getenv("SPORTS_ODDS_PROVIDER", "the_odds_api"), source_key="sports_odds", api_key_env=api_key_env, cache_ttl=120)

    def fetch_probability(self, contract: SportsContract) -> ProviderResult:
        if not self.api_key_present:
            return self.missing_key(["sports_odds"])
        if contract.is_parlay and contract.leg_count > max(len(contract.teams), 1):
            return self.insufficient("unmatched_parlay_legs", contract.model_dump(), ["sports_odds"])
        sport_key = self.SPORT_KEYS.get(contract.sport)
        if sport_key is None:
            return self.insufficient("unsupported_sport", {"sport": contract.sport}, ["sports_odds"])
        try:
            payload, degraded = self.cached_json(
                f"odds:{sport_key}",
                f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds/",
                params={
                    "apiKey": self.api_key,
                    "regions": os.getenv("SPORTS_ODDS_REGIONS", "us"),
                    "markets": os.getenv("SPORTS_ODDS_MARKETS", "h2h"),
                    "oddsFormat": os.getenv("SPORTS_ODDS_FORMAT", "american"),
                },
                allow_degraded=True,
            )
            result = self._extract_probability(payload, contract)
            if degraded and result.status == "active":
                result.status = ProviderStatus.DEGRADED_CACHE.value
            return result
        except Exception as exc:
            return self.failed(exc, ["sports_odds"])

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
            return self.insufficient("ambiguous_or_unmatched_event", {"match_confidence": round(best_confidence, 4)}, ["sports_odds"])
        by_team, book_count = _event_implied_probabilities(best_event)
        if not by_team:
            return self.insufficient("no_supported_bookmaker_prices", {"match_confidence": round(best_confidence, 4)}, ["sports_odds"])
        external_prob = _select_team_probability(by_team, contract) or (sum(by_team.values()) / len(by_team))
        return ProviderResult(
            source_key=self.source_key,
            status="active",
            provider=self.provider,
            data={
                "implied_probability": round(float(external_prob), 6),
                "external_prob": round(float(external_prob), 6),
                "bookmaker_count": book_count,
                "book_count": book_count,
                "match_confidence": round(best_confidence, 4),
                "matched_event": {
                    "home_team": best_event.get("home_team"),
                    "away_team": best_event.get("away_team"),
                    "commence_time": best_event.get("commence_time"),
                },
            },
            freshness=utc_now_iso(),
        )


def _fuzzy_score(left: str, right: str) -> float:
    try:
        from rapidfuzz import fuzz

        return float(fuzz.token_set_ratio(left, right)) / 100.0
    except Exception:
        left_tokens = set(re.findall(r"[a-z0-9]+", left.lower()))
        right_tokens = set(re.findall(r"[a-z0-9]+", right.lower()))
        return len(left_tokens & right_tokens) / len(left_tokens | right_tokens) if left_tokens and right_tokens else 0.0


def _event_match_confidence(event: dict[str, object], contract: SportsContract) -> float:
    event_teams = [str(event.get("home_team") or ""), str(event.get("away_team") or "")]
    if not contract.teams:
        return min(0.60, contract.parse_confidence)
    scores = [max(_fuzzy_score(team, event_team) for event_team in event_teams) for team in contract.teams]
    entity_score = sum(scores) / len(scores)
    date_score = 0.15 if contract.event_date and str(event.get("commence_time") or "").startswith(contract.event_date) else 0.0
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


def _event_implied_probabilities(event: dict[str, object]) -> tuple[dict[str, float], int]:
    by_team: dict[str, list[float]] = {}
    bookmakers = event.get("bookmakers")
    if not isinstance(bookmakers, list):
        return {}, 0
    book_count = 0
    for bookmaker in bookmakers:
        if not isinstance(bookmaker, dict):
            continue
        markets = bookmaker.get("markets")
        if not isinstance(markets, list):
            continue
        for market in markets:
            if not isinstance(market, dict) or market.get("key") != "h2h":
                continue
            raw = {}
            outcomes = market.get("outcomes")
            if not isinstance(outcomes, list):
                continue
            for outcome in outcomes:
                if isinstance(outcome, dict):
                    prob = _american_to_probability(outcome.get("price"))
                    name = str(outcome.get("name") or "")
                    if prob is not None and name:
                        raw[name] = prob
            total = sum(raw.values())
            if total <= 0:
                continue
            book_count += 1
            for name, prob in raw.items():
                by_team.setdefault(name, []).append(prob / total)
    return {team: sum(values) / len(values) for team, values in by_team.items() if values}, book_count


def _select_team_probability(probabilities: dict[str, float], contract: SportsContract) -> float | None:
    best_name: str | None = None
    best_score = 0.0
    for contract_team in contract.teams:
        for provider_team in probabilities:
            score = _fuzzy_score(contract_team, provider_team)
            if score > best_score:
                best_name = provider_team
                best_score = score
    return probabilities[best_name] if best_name is not None and best_score >= 0.55 else None
