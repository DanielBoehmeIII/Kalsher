from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
import os
from typing import Any

from cachetools import TTLCache
from pydantic import BaseModel, Field
from tenacity import retry, stop_after_attempt, wait_exponential


class ProviderStatus(StrEnum):
    ACTIVE = "active"
    MISSING_KEY = "missing_key"
    UNSUPPORTED_CONTRACT = "unsupported_contract"
    NO_MATCH = "no_match"
    RATE_LIMITED = "rate_limited"
    NOT_CONFIGURED = "not_configured"
    DISABLED = "disabled"
    INSUFFICIENT_DATA = "insufficient_data"
    SOURCE_FAILED = "source_failed"
    DEGRADED_CACHE = "degraded_cache"
    NO_ADJUSTMENT = "no_adjustment"


class ProviderResult(BaseModel):
    source_key: str
    status: str
    provider: str
    data: dict[str, Any] = Field(default_factory=dict)
    missing_evidence: list[str] = Field(default_factory=list)
    error: str | None = None
    freshness: str | None = None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def redact_error(error: Exception | str) -> str:
    text = str(error)
    for key, value in os.environ.items():
        if value and any(secret in key.upper() for secret in ("KEY", "TOKEN", "SECRET", "PASSWORD")):
            text = text.replace(value, "***")
    return text[:300]


@retry(wait=wait_exponential(multiplier=0.25, min=0.25, max=2.0), stop=stop_after_attempt(3), reraise=True)
def safe_get_json(
    url: str,
    *,
    params: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 8.0,
) -> object:
    try:
        import httpx

        with httpx.Client(timeout=timeout) as client:
            response = client.get(url, params=params, headers=headers)
            response.raise_for_status()
            payload = response.json()
    except ModuleNotFoundError:
        import requests

        response = requests.get(url, params=params, headers=headers, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict | list):
        raise ValueError("provider returned non-JSON payload")
    return payload


class BaseProviderClient:
    def __init__(
        self,
        *,
        provider: str,
        source_key: str,
        api_key_env: str | None = None,
        timeout: float = 8.0,
        cache_ttl: int = 300,
        enabled: bool = True,
    ) -> None:
        self.provider = provider
        self.source_key = source_key
        self.api_key_env = api_key_env
        self.timeout = timeout
        self.enabled = enabled
        self.cache: TTLCache[str, object] = TTLCache(maxsize=512, ttl=cache_ttl)
        self.last_success_cache: TTLCache[str, object] = TTLCache(maxsize=512, ttl=max(cache_ttl * 12, 3600))

    @property
    def api_key(self) -> str | None:
        return os.getenv(self.api_key_env) if self.api_key_env else None

    @property
    def api_key_present(self) -> bool:
        return bool(self.api_key) if self.api_key_env else True

    def cached_json(
        self,
        cache_key: str,
        url: str,
        *,
        params: dict[str, object] | None = None,
        headers: dict[str, str] | None = None,
        allow_degraded: bool = False,
    ) -> tuple[object, bool]:
        if cache_key in self.cache:
            return self.cache[cache_key], False
        try:
            payload = safe_get_json(url, params=params, headers=headers, timeout=self.timeout)
        except Exception:
            if allow_degraded and cache_key in self.last_success_cache:
                return self.last_success_cache[cache_key], True
            raise
        self.cache[cache_key] = payload
        self.last_success_cache[cache_key] = payload
        return payload, False

    def missing_key(self, missing: list[str] | None = None) -> ProviderResult:
        return ProviderResult(
            source_key=self.source_key,
            status=ProviderStatus.MISSING_KEY.value,
            provider=self.provider,
            missing_evidence=missing or [self.source_key],
        )

    def insufficient(self, reason: str, data: dict[str, Any] | None = None, missing: list[str] | None = None) -> ProviderResult:
        return ProviderResult(
            source_key=self.source_key,
            status=ProviderStatus.INSUFFICIENT_DATA.value,
            provider=self.provider,
            data={"reason": reason, **(data or {})},
            missing_evidence=missing or [self.source_key],
        )

    def failed(self, error: Exception | str, missing: list[str] | None = None) -> ProviderResult:
        return ProviderResult(
            source_key=self.source_key,
            status=ProviderStatus.SOURCE_FAILED.value,
            provider=self.provider,
            missing_evidence=missing or [self.source_key],
            error=redact_error(error),
        )
