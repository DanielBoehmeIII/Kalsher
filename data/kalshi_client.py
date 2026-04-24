from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from data.exceptions import DataUnavailableError


KALSHI_PUBLIC_MARKETS_URL = "https://api.elections.kalshi.com/trade-api/v2/markets"


@dataclass(slots=True)
class ActiveMarket:
    market_id: str
    title: str
    market_type: str
    status: str
    yes_bid: float | None
    yes_ask: float | None
    p_market: float
    volume: float | None
    previous_p_market: float | None = None
    rolling_mean_p_market: float | None = None
    rolling_std_p_market: float | None = None
    previous_deviation: float | None = None
    last_snapshot_ts: datetime | None = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class KalshiClient:
    def __init__(
        self,
        base_url: str = KALSHI_PUBLIC_MARKETS_URL,
        timeout: float = 10.0,
        snapshots_path: str = "data/snapshots.parquet",
    ) -> None:
        self.base_url = base_url
        self.timeout = timeout
        self.snapshots_path = Path(snapshots_path)

    def get_active_markets(self, limit: int = 50) -> list[ActiveMarket]:
        try:
            response = requests.get(
                self.base_url,
                params={"status": "open", "limit": min(max(limit * 4, 200), 1000)},
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise DataUnavailableError(f"kalshi_request_failed: {exc}") from exc

        payload = response.json()
        market_history = self._load_market_history()
        markets: list[ActiveMarket] = []
        for item in payload.get("markets", []):
            history = market_history.get(str(item.get("ticker") or "").strip(), {})
            parsed = self._parse_market(
                item,
                previous_p_market=history.get("previous_p_market"),
                rolling_mean_p_market=history.get("rolling_mean_p_market"),
                rolling_std_p_market=history.get("rolling_std_p_market"),
                previous_deviation=history.get("previous_deviation"),
                last_snapshot_ts=history.get("last_snapshot_ts"),
            )
            if parsed is not None:
                markets.append(parsed)
        if not markets:
            raise DataUnavailableError("kalshi_no_usable_markets")
        markets.sort(key=lambda market: ((market.volume or 0.0), market.p_market), reverse=True)
        return markets[:limit]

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
        history = market_history.get(str(item.get("ticker") or "").strip(), {})
        parsed = self._parse_market(
            item,
            previous_p_market=history.get("previous_p_market"),
            rolling_mean_p_market=history.get("rolling_mean_p_market"),
            rolling_std_p_market=history.get("rolling_std_p_market"),
            previous_deviation=history.get("previous_deviation"),
            last_snapshot_ts=history.get("last_snapshot_ts"),
        )
        if parsed is None:
            raise DataUnavailableError("kalshi_market_missing_orderbook")
        return parsed

    def _parse_market(
        self,
        item: dict[str, Any],
        previous_p_market: float | None = None,
        rolling_mean_p_market: float | None = None,
        rolling_std_p_market: float | None = None,
        previous_deviation: float | None = None,
        last_snapshot_ts: datetime | None = None,
    ) -> ActiveMarket | None:
        market_id = str(item.get("ticker") or "").strip()
        if not market_id:
            return None

        yes_bid = self._parse_price(
            item.get("yes_bid_dollars"),
            item.get("yes_bid"),
        )
        yes_ask = self._parse_price(
            item.get("yes_ask_dollars"),
            item.get("yes_ask"),
        )
        last_price = self._parse_price(
            item.get("last_price_dollars"),
            item.get("last_price"),
        )
        p_market = self._compute_p_market(yes_bid=yes_bid, yes_ask=yes_ask, last_price=last_price)
        if p_market is None:
            return None

        return ActiveMarket(
            market_id=market_id,
            title=str(item.get("title") or item.get("subtitle") or market_id),
            market_type=str(item.get("market_type") or "binary"),
            status=str(item.get("status") or "open"),
            yes_bid=yes_bid,
            yes_ask=yes_ask,
            p_market=p_market,
            previous_p_market=previous_p_market,
            volume=self._parse_quantity(item.get("volume"), item.get("volume_fp"), item.get("volume_24h_fp")),
            rolling_mean_p_market=rolling_mean_p_market,
            rolling_std_p_market=rolling_std_p_market,
            previous_deviation=previous_deviation,
            last_snapshot_ts=last_snapshot_ts,
        )

    def _load_market_history(self) -> dict[str, dict[str, float]]:
        if not self.snapshots_path.exists():
            return {}
        try:
            snapshots = pd.read_parquet(self.snapshots_path, columns=["market_id", "ts", "yes_bid", "yes_ask"])
        except (FileNotFoundError, ValueError, OSError):
            return {}
        if snapshots.empty:
            return {}

        snapshots = snapshots.dropna(subset=["market_id", "yes_bid", "yes_ask"])
        if snapshots.empty:
            return {}

        snapshots["ts"] = pd.to_datetime(snapshots["ts"], utc=True, errors="coerce")
        snapshots = snapshots.dropna(subset=["ts"])
        if snapshots.empty:
            return {}

        snapshots["p_market"] = ((snapshots["yes_bid"] + snapshots["yes_ask"]) / 2.0).clip(lower=0.01, upper=0.99)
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
            market_history: dict[str, float] = {
                "previous_p_market": float(latest["p_market"]),
                "rolling_mean_p_market": float(latest["rolling_mean_history"]),
                "previous_deviation": float(latest["deviation"]),
                "last_snapshot_ts": latest["timestamp"].to_pydatetime(),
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
            if value in (None, ""):
                continue
            try:
                parsed = float(value)
            except (TypeError, ValueError):
                continue
            if parsed > 1.0 and parsed <= 100.0:
                parsed /= 100.0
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
    def _compute_p_market(yes_bid: float | None, yes_ask: float | None, last_price: float | None) -> float | None:
        if yes_bid is not None and yes_ask is not None:
            if yes_bid <= 0.0 and yes_ask <= 0.0:
                if last_price is None or last_price <= 0.0 or last_price >= 1.0:
                    return None
                return max(0.01, min(0.99, last_price))
            return max(0.01, min(0.99, (yes_bid + yes_ask) / 2.0))
        if yes_bid is not None:
            return max(0.01, min(0.99, yes_bid))
        if yes_ask is not None:
            return max(0.01, min(0.99, yes_ask))
        if last_price is not None and 0.0 < last_price < 1.0:
            return max(0.01, min(0.99, last_price))
        return None
