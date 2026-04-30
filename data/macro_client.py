from __future__ import annotations
from dotenv import load_dotenv

import os
from dataclasses import dataclass
import time

import numpy as np
import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from data.exceptions import DataUnavailableError


FRED_OBSERVATIONS_URL = "https://api.stlouisfed.org/fred/series/observations"
load_dotenv()


@dataclass(slots=True)
class MacroSignals:
    inflation_trend: float
    rate_trend: float


class MacroClient:
    def __init__(
        self,
        api_key: str | None = None,
        timeout: float = 10.0,
        cache_ttl_s: float = 300.0,
    ) -> None:
        self.api_key = (
            api_key or os.getenv("FRED_API_KEY") or os.getenv("FRED_API_TOKEN")
        )
        self.timeout = timeout
        self.cache_ttl_s = cache_ttl_s
        self._cached_signals: MacroSignals | None = None
        self._cached_at: float | None = None
        self.last_status = "not_requested"

    def get_macro_signals(self) -> MacroSignals:
        if not self.api_key:
            self.last_status = "missing_key"
            raise DataUnavailableError("fred_api_key_missing")

        now = time.monotonic()
        if (
            self._cached_signals is not None
            and self._cached_at is not None
            and now - self._cached_at < self.cache_ttl_s
        ):
            self.last_status = "cached"
            return self._cached_signals

        try:
            cpi_values = self._fetch_series("CPIAUCSL")
            fedfunds_values = self._fetch_series("FEDFUNDS")
        except DataUnavailableError:
            if (
                self._cached_signals is not None
                and self._cached_at is not None
                and now - self._cached_at < max(self.cache_ttl_s * 12.0, 3600.0)
            ):
                self.last_status = "degraded_cache"
                return self._cached_signals
            self.last_status = "source_failed"
            raise
        if len(cpi_values) < 4:
            raise DataUnavailableError("fred_insufficient_cpi_history")
        if len(fedfunds_values) < 4:
            raise DataUnavailableError("fred_insufficient_fedfunds_history")

        inflation_base = cpi_values[-4]
        if inflation_base == 0.0:
            raise DataUnavailableError("fred_invalid_cpi_base")

        inflation_trend = (cpi_values[-1] - inflation_base) / inflation_base
        rate_trend = float(
            np.polyfit(
                np.arange(len(fedfunds_values[-6:])), np.array(fedfunds_values[-6:]), 1
            )[0]
        )
        signals = MacroSignals(
            inflation_trend=float(inflation_trend),
            rate_trend=rate_trend,
        )
        self._cached_signals = signals
        self._cached_at = now
        self.last_status = "live"
        return signals

    @retry(wait=wait_exponential(multiplier=0.25, min=0.25, max=2.0), stop=stop_after_attempt(3), reraise=True)
    def _fetch_series(self, series_id: str) -> list[float]:
        try:
            response = requests.get(
                FRED_OBSERVATIONS_URL,
                params={
                    "series_id": series_id,
                    "api_key": self.api_key,
                    "file_type": "json",
                    "sort_order": "asc",
                    "limit": 24,
                },
                timeout=self.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise DataUnavailableError(
                f"fred_request_failed:{series_id}:{exc}"
            ) from exc

        observations = response.json().get("observations", [])
        values: list[float] = []
        for observation in observations:
            value = observation.get("value")
            if value in (None, ".", ""):
                continue
            try:
                values.append(float(value))
            except (TypeError, ValueError):
                continue
        return values
