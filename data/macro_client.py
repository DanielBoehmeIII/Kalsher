from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np
import requests

from data.exceptions import DataUnavailableError


FRED_OBSERVATIONS_URL = "https://api.stlouisfed.org/fred/series/observations"


@dataclass(slots=True)
class MacroSignals:
    inflation_trend: float
    rate_trend: float


class MacroClient:
    def __init__(self, api_key: str | None = None, timeout: float = 10.0) -> None:
        self.api_key = api_key or os.getenv("FRED_API_KEY")
        self.timeout = timeout

    def get_macro_signals(self) -> MacroSignals:
        if not self.api_key:
            raise DataUnavailableError("fred_api_key_missing")

        cpi_values = self._fetch_series("CPIAUCSL")
        fedfunds_values = self._fetch_series("FEDFUNDS")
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
        return MacroSignals(
            inflation_trend=float(inflation_trend),
            rate_trend=rate_trend,
        )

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
