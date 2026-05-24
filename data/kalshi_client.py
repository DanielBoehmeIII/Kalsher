from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from data.exceptions import DataUnavailableError


KALSHI_PUBLIC_MARKETS_URL = "https://api.elections.kalshi.com/trade-api/v2/markets"
MIN_RANKED_VOLUME = 1.0
ENTERTAINMENT_DISCOVERY_KEYWORDS = (
    "music", "album", "song", "artist", "Billboard", "Spotify", "Apple Music", "streaming", "streams",
    "movie", "box office", "film", "Oscar", "Oscars", "Academy Awards", "Grammy", "Grammys",
    "TV", "Netflix", "Disney", "HBO", "Max", "Hulu", "Prime Video",
    "YouTube", "TikTok", "Instagram", "Reddit", "social media", "followers", "views", "hashtag",
    "celebrity", "actor", "actress", "director", "trailer", "release",
)


@dataclass(slots=True)
class ActiveMarket:
    market_id: str
    title: str
    market_type: str
    status: str
    yes_bid: float | None
    yes_ask: float | None
    p_market: float | None
    volume: float | None
    stable_id: str = ""
    last_price: float | None = None
    quote_status: str = "usable"
    quote_reason: str | None = None
    quote_source: str | None = None
    quote_confidence: str = "normal"
    lifecycle_status: str = "open"
    is_active: bool = True
    previous_p_market: float | None = None
    rolling_mean_p_market: float | None = None
    rolling_std_p_market: float | None = None
    previous_deviation: float | None = None
    last_snapshot_ts: datetime | None = None
    prior_snapshot_count: int = 0
    subtitle: str | None = None
    category: str | None = None
    tags: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    @property
    def has_usable_quote(self) -> bool:
        return self.quote_status == "usable" and self.p_market is not None

    @property
    def has_rankable_quote(self) -> bool:
        return (
            self.is_active
            and self.has_usable_quote
            and self.quote_source != "single_sided"
            and not KalshiClient._is_junk_wide_quote(self.yes_bid, self.yes_ask)
        )


class KalshiClient:
    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 10.0,
        snapshots_path: str = "data/snapshots.parquet",
    ) -> None:
        configured_base_url = base_url or os.getenv("KALSHI_MARKETS_URL") or os.getenv("KALSHI_BASE_URL")
        if configured_base_url and not configured_base_url.rstrip("/").endswith("/markets"):
            configured_base_url = f"{configured_base_url.rstrip('/')}/trade-api/v2/markets"
        self.base_url = configured_base_url or KALSHI_PUBLIC_MARKETS_URL
        self.timeout = timeout
        self.snapshots_path = Path(snapshots_path)
        self.last_snapshot_status = "not_written"
        self.last_snapshot_error: str | None = None
        self.last_diagnostics: dict[str, object] = {
            "pages_fetched": 0,
            "markets_fetched": 0,
            "active_markets": 0,
            "usable_quotes": 0,
            "rankable_quotes": 0,
            "entertainment_discovery_enabled": False,
            "entertainment_discovered_count": 0,
            "entertainment_discovery_query_count": 0,
            "entertainment_discovery_error_count": 0,
            "entertainment_discovery_examples": [],
            "entertainment_discovery_missing_reason": "not_run",
        }

    def get_active_markets(self, limit: int = 50, max_pages: int = 5) -> list[ActiveMarket]:
        raw_markets, pages_fetched = self._fetch_market_pages(limit=limit, max_pages=max_pages)
        discovery_markets, discovery_diagnostics = self._fetch_entertainment_discovery()
        raw_markets = self._dedupe_raw_markets([*raw_markets, *discovery_markets])
        market_history = self._load_market_history()
        markets: list[ActiveMarket] = []
        for item in raw_markets:
            history = self._history_for_item(item, market_history)
            parsed = self._parse_market(
                item,
                previous_p_market=history.get("previous_p_market"),
                rolling_mean_p_market=history.get("rolling_mean_p_market"),
                rolling_std_p_market=history.get("rolling_std_p_market"),
                previous_deviation=history.get("previous_deviation"),
                last_snapshot_ts=history.get("last_snapshot_ts"),
                prior_snapshot_count=int(history.get("prior_snapshot_count") or 0),
            )
            if parsed is not None:
                markets.append(parsed)
        if not markets:
            raise DataUnavailableError("kalshi_no_usable_markets")
        self.last_diagnostics = {
            **self._build_diagnostics(markets, pages_fetched, len(raw_markets)),
            **discovery_diagnostics,
        }
        markets.sort(
            key=lambda market: (
                market.is_active,
                market.has_usable_quote,
                market.has_rankable_quote,
                (market.volume or 0.0) >= MIN_RANKED_VOLUME,
                market.volume or 0.0,
                abs((market.p_market or 0.5) - 0.5),
            ),
            reverse=True,
        )
        selected_markets = markets[:limit]
        self._append_snapshots(selected_markets)
        return selected_markets

    def _fetch_entertainment_discovery(self) -> tuple[list[dict[str, Any]], dict[str, object]]:
        enabled = os.getenv("KALSHI_ENTERTAINMENT_DISCOVERY_ENABLED", "1").lower() not in {"0", "false", "no"}
        diagnostics: dict[str, object] = {
            "entertainment_discovery_enabled": enabled,
            "entertainment_discovered_count": 0,
            "entertainment_discovery_query_count": 0,
            "entertainment_discovery_error_count": 0,
            "entertainment_discovery_examples": [],
            "entertainment_discovery_missing_reason": None if enabled else "disabled",
        }
        if not enabled:
            return [], diagnostics
        keywords = [
            value.strip()
            for value in os.getenv("KALSHI_ENTERTAINMENT_DISCOVERY_KEYWORDS", ",".join(ENTERTAINMENT_DISCOVERY_KEYWORDS)).split(",")
            if value.strip()
        ]
        max_queries = int(os.getenv("KALSHI_ENTERTAINMENT_DISCOVERY_MAX_QUERIES", "24"))
        keywords = keywords[:max_queries]
        markets: list[dict[str, Any]] = []
        errors = 0
        page_limit = int(os.getenv("KALSHI_ENTERTAINMENT_DISCOVERY_LIMIT", "100"))
        for keyword in keywords:
            diagnostics["entertainment_discovery_query_count"] = int(diagnostics["entertainment_discovery_query_count"]) + 1
            try:
                response = requests.get(
                    self.base_url,
                    params={"limit": min(max(page_limit, 1), 1000), "search": keyword},
                    timeout=self.timeout,
                )
                response.raise_for_status()
                payload = response.json()
            except Exception:
                errors += 1
                continue
            page_markets = payload.get("markets") if isinstance(payload, dict) else []
            if isinstance(page_markets, list):
                markets.extend(item for item in page_markets if isinstance(item, dict))
        markets = self._dedupe_raw_markets(markets)
        diagnostics["entertainment_discovered_count"] = len(markets)
        diagnostics["entertainment_discovery_error_count"] = errors
        diagnostics["entertainment_discovery_examples"] = [
            {
                "ticker": self._stable_market_id(item),
                "title": item.get("title") or item.get("subtitle"),
            }
            for item in markets[:5]
        ]
        if not markets:
            if errors and errors == len(keywords):
                diagnostics["entertainment_discovery_missing_reason"] = "all_discovery_queries_failed"
            elif errors:
                diagnostics["entertainment_discovery_missing_reason"] = "no_markets_discovered_some_queries_failed"
            else:
                diagnostics["entertainment_discovery_missing_reason"] = "no_markets_discovered"
        return markets, diagnostics

    @classmethod
    def _dedupe_raw_markets(cls, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for item in items:
            keys = [
                cls._stable_market_id(item),
                str(item.get("event_ticker") or "").strip(),
                str(item.get("series_ticker") or "").strip(),
            ]
            key = next((value for value in keys if value), "")
            if not key:
                key = str(item.get("title") or item.get("subtitle") or id(item))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

    def _fetch_market_pages(self, limit: int, max_pages: int) -> tuple[list[dict[str, Any]], int]:
        markets: list[dict[str, Any]] = []
        cursor: str | None = None
        pages_fetched = 0
        page_limit = min(max(limit, 100), 1000)
        for _ in range(max_pages):
            params: dict[str, Any] = {"limit": page_limit}
            if cursor:
                params["cursor"] = cursor
            try:
                response = requests.get(self.base_url, params=params, timeout=self.timeout)
                response.raise_for_status()
            except requests.RequestException as exc:
                raise DataUnavailableError(f"kalshi_request_failed: {exc}") from exc
            payload = response.json()
            page_markets = payload.get("markets") or []
            if not isinstance(page_markets, list):
                page_markets = []
            pages_fetched += 1
            markets.extend(item for item in page_markets if isinstance(item, dict))
            cursor_value = payload.get("cursor") or payload.get("next_cursor")
            cursor = str(cursor_value).strip() if cursor_value not in (None, "") else None
            if not cursor or len(markets) >= limit * 4:
                break
        return markets, pages_fetched

    @staticmethod
    def _build_diagnostics(markets: list[ActiveMarket], pages_fetched: int, markets_fetched: int) -> dict[str, object]:
        return {
            "pages_fetched": pages_fetched,
            "markets_fetched": markets_fetched,
            "active_markets": sum(1 for market in markets if market.is_active),
            "usable_quotes": sum(1 for market in markets if market.has_usable_quote),
            "rankable_quotes": sum(1 for market in markets if market.has_rankable_quote),
        }

    def get_market(self, market_id: str) -> ActiveMarket:
        try:
            response = requests.get(
                f"{self.base_url}/{market_id}",
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise DataUnavailableError(f"kalshi_market_request_failed: {exc}") from exc

        payload = response.json()
        item = payload.get("market") or payload
        market_history = self._load_market_history()
        history = self._history_for_item(item, market_history)
        parsed = self._parse_market(
            item,
            previous_p_market=history.get("previous_p_market"),
            rolling_mean_p_market=history.get("rolling_mean_p_market"),
            rolling_std_p_market=history.get("rolling_std_p_market"),
            previous_deviation=history.get("previous_deviation"),
            last_snapshot_ts=history.get("last_snapshot_ts"),
            prior_snapshot_count=int(history.get("prior_snapshot_count") or 0),
        )
        if parsed is None:
            raise DataUnavailableError("kalshi_market_missing_orderbook")
        return parsed

    def _append_snapshots(self, markets: list[ActiveMarket]) -> None:
        self.last_snapshot_status = "not_written"
        self.last_snapshot_error = None
        rows = []
        ts = datetime.now(timezone.utc)
        for market in markets:
            if not market.has_usable_quote:
                continue
            rows.append(
                {
                    "market_id": market.market_id,
                    "stable_id": market.stable_id,
                    "ts": ts,
                    "yes_bid": market.yes_bid,
                    "yes_ask": market.yes_ask,
                    "last_price": market.last_price,
                    "no_bid": None if market.yes_ask is None else max(0.0, 1.0 - market.yes_ask),
                    "no_ask": None if market.yes_bid is None else min(1.0, 1.0 - market.yes_bid),
                    "volume": market.volume,
                    "p_market": market.p_market,
                    "status": market.status,
                    "title": market.title,
                }
            )
        if not rows:
            self.last_snapshot_status = "skipped:no_bid_ask_markets"
            return

        try:
            self.snapshots_path.parent.mkdir(parents=True, exist_ok=True)
            snapshot_frame = pd.DataFrame(rows)
            if self.snapshots_path.exists():
                existing_frame = pd.read_parquet(self.snapshots_path)
                if "ts" in existing_frame.columns:
                    existing_frame["ts"] = pd.to_datetime(existing_frame["ts"], utc=True, errors="coerce")
                snapshot_frame = pd.concat([existing_frame, snapshot_frame], ignore_index=True)
            snapshot_frame["ts"] = pd.to_datetime(snapshot_frame["ts"], utc=True, errors="coerce")
            snapshot_frame.to_parquet(self.snapshots_path, index=False)
        except Exception as exc:
            error_str = str(exc)
            if any(kw in error_str.lower() for kw in ["pyarrow", "fastparquet", "engine for filetype", "missing optional dependency"]):
                self.last_snapshot_status = "disabled:parquet_unavailable"
            else:
                self.last_snapshot_status = "fail"
            self.last_snapshot_error = error_str
            return

        self.last_snapshot_status = "live"

    def _parse_market(
        self,
        item: dict[str, Any],
        previous_p_market: float | None = None,
        rolling_mean_p_market: float | None = None,
        rolling_std_p_market: float | None = None,
        previous_deviation: float | None = None,
        last_snapshot_ts: datetime | None = None,
        prior_snapshot_count: int = 0,
    ) -> ActiveMarket | None:
        market_id = self._stable_market_id(item)
        if not market_id:
            return None

        yes_bid = self._parse_field_price(item, "yes_bid")
        yes_ask = self._parse_field_price(item, "yes_ask")
        last_price = self._parse_field_price(item, "last_price", "last_trade_price", "close_price")
        p_market, quote_status, quote_reason, quote_source, quote_confidence = self._compute_p_market(
            yes_bid=yes_bid,
            yes_ask=yes_ask,
            last_price=last_price,
        )
        status = str(item.get("status") or item.get("market_status") or "unknown")
        lifecycle_status = self._normalize_lifecycle_status(status)
        is_active = lifecycle_status in {"open", "active"}
        if not is_active:
            quote_status = "inactive"
            quote_reason = f"market_{lifecycle_status}"

        return ActiveMarket(
            market_id=market_id,
            stable_id=market_id,
            title=str(item.get("title") or item.get("subtitle") or market_id),
            market_type=str(item.get("market_type") or "binary"),
            status=status,
            yes_bid=yes_bid,
            yes_ask=yes_ask,
            last_price=last_price,
            p_market=p_market,
            quote_status=quote_status,
            quote_reason=quote_reason,
            quote_source=quote_source,
            quote_confidence=quote_confidence,
            lifecycle_status=lifecycle_status,
            is_active=is_active,
            previous_p_market=previous_p_market,
            volume=self._parse_quantity(item.get("volume"), item.get("volume_fp"), item.get("volume_24h_fp")),
            rolling_mean_p_market=rolling_mean_p_market,
            rolling_std_p_market=rolling_std_p_market,
            previous_deviation=previous_deviation,
            last_snapshot_ts=last_snapshot_ts,
            prior_snapshot_count=prior_snapshot_count,
            subtitle=None if item.get("subtitle") in (None, "") else str(item.get("subtitle")),
            category=self._parse_category(item),
            tags=self._parse_tags(item),
        )

    @staticmethod
    def _stable_market_id(item: dict[str, Any]) -> str:
        return str(
            item.get("ticker")
            or item.get("market_ticker")
            or item.get("market_id")
            or item.get("id")
            or ""
        ).strip()

    @staticmethod
    def _parse_category(item: dict[str, Any]) -> str | None:
        for key in ("category", "category_name", "event_category", "series_category"):
            value = item.get(key)
            if value not in (None, ""):
                return str(value)
        event = item.get("event")
        if isinstance(event, dict):
            for key in ("category", "category_name"):
                value = event.get(key)
                if value not in (None, ""):
                    return str(value)
        return None

    @staticmethod
    def _parse_tags(item: dict[str, Any]) -> tuple[str, ...]:
        values: list[str] = []
        for key in (
            "tags",
            "tag",
            "series_ticker",
            "event_ticker",
            "event_title",
            "subtitle",
            "market_ticker",
            "ticker",
            "category",
        ):
            value = item.get(key)
            if value in (None, ""):
                continue
            if isinstance(value, list):
                values.extend(str(part) for part in value if part not in (None, ""))
            else:
                values.append(str(value))
        event = item.get("event")
        if isinstance(event, dict):
            for key in ("ticker", "title", "category"):
                value = event.get(key)
                if value not in (None, ""):
                    values.append(str(value))
        return tuple(values)

    @classmethod
    def _history_for_item(
        cls,
        item: dict[str, Any],
        market_history: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        for key in (
            item.get("ticker"),
            item.get("market_ticker"),
            item.get("market_id"),
            item.get("id"),
        ):
            stable_key = str(key or "").strip()
            if stable_key and stable_key in market_history:
                return market_history[stable_key]
        stable_id = cls._stable_market_id(item)
        return market_history.get(stable_id, {})

    def _load_market_history(self) -> dict[str, dict[str, Any]]:
        if not self.snapshots_path.exists():
            return {}
        try:
            snapshots = pd.read_parquet(self.snapshots_path)
        except (ImportError, ModuleNotFoundError, FileNotFoundError, ValueError, OSError):
            return {}
        if snapshots.empty:
            return {}

        if "stable_id" in snapshots.columns:
            snapshots["market_id"] = snapshots["stable_id"]
        required_columns = {"market_id", "ts"}
        if not required_columns.issubset(set(snapshots.columns)):
            return {}
        snapshots = snapshots.dropna(subset=["market_id"])
        if snapshots.empty:
            return {}
        snapshots["market_id"] = snapshots["market_id"].astype(str).str.strip()
        snapshots = snapshots[snapshots["market_id"] != ""]
        if snapshots.empty:
            return {}

        snapshots["ts"] = pd.to_datetime(snapshots["ts"], utc=True, errors="coerce")
        snapshots = snapshots.dropna(subset=["ts"])
        if snapshots.empty:
            return {}

        if "p_market" in snapshots.columns:
            snapshots["p_market"] = pd.to_numeric(snapshots["p_market"], errors="coerce")
        elif {"yes_bid", "yes_ask"}.issubset(set(snapshots.columns)):
            snapshots["yes_bid"] = pd.to_numeric(snapshots["yes_bid"], errors="coerce")
            snapshots["yes_ask"] = pd.to_numeric(snapshots["yes_ask"], errors="coerce")
            usable_spread = snapshots.apply(
                lambda row: self._valid_bid_ask(row.get("yes_bid"), row.get("yes_ask")),
                axis=1,
            )
            snapshots["p_market"] = ((snapshots["yes_bid"] + snapshots["yes_ask"]) / 2.0).where(usable_spread)
        else:
            return {}
        snapshots = snapshots.dropna(subset=["p_market"])
        snapshots = snapshots[(snapshots["p_market"] > 0.0) & (snapshots["p_market"] < 1.0)]
        if snapshots.empty:
            return {}
        snapshots["p_market"] = snapshots["p_market"].clip(lower=0.01, upper=0.99)
        snapshots["timestamp"] = snapshots["ts"]
        snapshots = snapshots.sort_values(["market_id", "timestamp"]).reset_index(drop=True)
        grouped = snapshots.groupby("market_id", sort=False)
        snapshots["rolling_mean_history"] = grouped["p_market"].transform(
            lambda series: series.expanding(min_periods=1).mean()
        )
        snapshots["rolling_std_history"] = grouped["p_market"].transform(
            lambda series: series.expanding(min_periods=2).std(ddof=0)
        )
        snapshots["rolling_std_history"] = snapshots["rolling_std_history"].where(snapshots["rolling_std_history"] > 0.0)
        snapshots["deviation"] = snapshots["p_market"] - snapshots["rolling_mean_history"]
        history: dict[str, dict[str, float]] = {}
        for market_id, frame in snapshots.groupby("market_id", sort=False):
            if frame.empty:
                continue
            latest = frame.iloc[-1]
            market_history: dict[str, Any] = {
                "previous_p_market": float(latest["p_market"]),
                "rolling_mean_p_market": float(latest["rolling_mean_history"]),
                "previous_deviation": float(latest["deviation"]),
                "last_snapshot_ts": latest["timestamp"].to_pydatetime(),
                "prior_snapshot_count": int(len(frame)),
            }
            if pd.notna(latest["rolling_std_history"]):
                std = float(latest["rolling_std_history"])
                if std > 0.0:
                    market_history["rolling_std_p_market"] = std
            history[str(market_id)] = market_history
        return history

    @staticmethod
    def _parse_price(*values: Any) -> float | None:
        for value in values:
            parsed = KalshiClient._normalize_price(value)
            if parsed is not None:
                return parsed
        return None

    @staticmethod
    def _normalize_price(value: Any, *, dollars: bool = False) -> float | None:
        if value in (None, ""):
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        if dollars:
            if 0.0 <= parsed <= 1.0:
                return float(parsed)
            return None
        if 0.0 <= parsed <= 1.0 and not float(parsed).is_integer():
            return float(parsed)
        if 0.0 <= parsed <= 100.0:
            return float(parsed) / 100.0
        return None

    @classmethod
    def _parse_field_price(cls, item: dict[str, Any], *base_names: str) -> float | None:
        for base_name in base_names:
            dollars_value = item.get(f"{base_name}_dollars")
            parsed = cls._normalize_price(dollars_value, dollars=True)
            if parsed is not None:
                return parsed
        for base_name in base_names:
            parsed = cls._normalize_price(item.get(base_name), dollars=False)
            if parsed is not None:
                return parsed
        return None

    @staticmethod
    def _parse_quantity(*values: Any) -> float | None:
        for value in values:
            if value in (None, ""):
                continue
            try:
                return float(value)
            except (TypeError, ValueError):
                continue
        return None

    @staticmethod
    def _compute_p_market(
        yes_bid: float | None,
        yes_ask: float | None,
        last_price: float | None,
    ) -> tuple[float | None, str, str | None, str | None, str]:
        if last_price is not None and 0.0 < last_price < 1.0:
            return max(0.01, min(0.99, last_price)), "usable", None, "last_price", "normal"
        if KalshiClient._valid_bid_ask(yes_bid, yes_ask):
            return max(0.01, min(0.99, ((yes_bid or 0.0) + (yes_ask or 0.0)) / 2.0)), "usable", None, "midpoint", "normal"
        if yes_ask is not None and 0.0 < yes_ask < 1.0:
            return max(0.01, min(0.99, yes_ask)), "usable", "single_sided_yes_ask", "single_sided", "low"
        if yes_bid is not None and 0.0 < yes_bid < 1.0:
            return max(0.01, min(0.99, yes_bid)), "usable", "single_sided_yes_bid", "single_sided", "low"
        if KalshiClient._is_junk_wide_quote(yes_bid, yes_ask):
            return None, "insufficient_data", "junk_wide_quote", None, "none"
        return None, "insufficient_data", "unusable_quote", None, "none"

    @staticmethod
    def _normalize_lifecycle_status(status: str) -> str:
        normalized = status.strip().lower()
        if normalized in {"open", "active", "initialized"}:
            return "open" if normalized != "active" else "active"
        if normalized in {"closed", "settled", "finalized", "expired", "inactive"}:
            return normalized
        return normalized or "unknown"

    @staticmethod
    def _valid_bid_ask(yes_bid: Any, yes_ask: Any) -> bool:
        try:
            bid = float(yes_bid)
            ask = float(yes_ask)
        except (TypeError, ValueError):
            return False
        return 0.0 < bid <= ask < 1.0

    @staticmethod
    def _is_junk_wide_quote(yes_bid: Any, yes_ask: Any) -> bool:
        try:
            bid = float(yes_bid)
            ask = float(yes_ask)
        except (TypeError, ValueError):
            return False
        return bid <= 0.0 and ask >= 1.0
