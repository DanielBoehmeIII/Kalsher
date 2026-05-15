from __future__ import annotations

import re

from fastapi import APIRouter, FastAPI, HTTPException, Response
from pydantic import BaseModel

app = FastAPI(title="Kalsher API", version="0.2.0")

# All data/live imports happen lazily inside _init_backend() / _init_evidence()
# so the app boots on Vercel without heavy deps (cachetools, numpy, etc.).
_backend_initialized = False
_BACKEND_AVAILABLE = False
_BACKEND_ERROR = ""
_evidence_initialized = False

forecaster = None
kalshi_client = None
macro_client = None
crypto_client = None
evidence_adapters = None
DataUnavailableError: type | None = None
MIN_RANKED_VOLUME: float = 500.0


def _init_backend() -> bool:
    global _backend_initialized, _BACKEND_AVAILABLE, _BACKEND_ERROR
    global forecaster, kalshi_client, macro_client, crypto_client
    global DataUnavailableError, MIN_RANKED_VOLUME
    if _backend_initialized:
        return _BACKEND_AVAILABLE
    _backend_initialized = True
    try:
        from data.crypto_client import CryptoClient
        from data.exceptions import DataUnavailableError as _Err
        from data.kalshi_client import KalshiClient, MIN_RANKED_VOLUME as _MinVol
        from data.macro_client import MacroClient
        from live.inference import LiveForecaster
        forecaster = LiveForecaster()
        kalshi_client = KalshiClient()
        macro_client = MacroClient()
        crypto_client = CryptoClient()
        DataUnavailableError = _Err
        MIN_RANKED_VOLUME = _MinVol
        _BACKEND_AVAILABLE = True
    except Exception as exc:
        _BACKEND_ERROR = f"{type(exc).__name__}: {exc}"
    return _BACKEND_AVAILABLE


def _init_evidence() -> bool:
    global _evidence_initialized, evidence_adapters
    if _evidence_initialized:
        return evidence_adapters is not None
    _evidence_initialized = True
    try:
        from data.evidence_adapters import DomainEvidenceAdapters
        evidence_adapters = DomainEvidenceAdapters()
    except Exception:
        pass
    return evidence_adapters is not None


def _degraded_response(reason: str) -> dict[str, object]:
    return {"status": "degraded", "reason": reason, "data": []}


class PredictRequest(BaseModel):
    market_id: str


def _resolve_macro_signals() -> tuple[MacroSignals | None, str]:
    try:
        signals = macro_client.get_macro_signals()
        status = getattr(macro_client, "last_status", "live")
        return signals, "fred" if status in {"live", "cached"} else f"fred:{status}"
    except DataUnavailableError as exc:
        return None, f"fail:{exc}"


def _resolve_crypto_signals() -> tuple[CryptoSignals | None, str]:
    try:
        return crypto_client.get_crypto_signals(), "coingecko"
    except DataUnavailableError as exc:
        return None, f"fail:{exc}"


def _serialize_prediction(out: InferenceOutput) -> dict[str, object]:
    edge = None if out.edge is None else float(out.edge.edge)
    required_edge = out.signal_inputs.required_edge
    expected_profit_per_contract = (
        None
        if edge is None or required_edge is None
        else max(abs(edge) - float(required_edge), 0.0)
    )
    expected_profit_on_position = (
        None
        if expected_profit_per_contract is None
        else expected_profit_per_contract * float(out.position_size or 0.0)
    )
    return {
        "market_id": out.market_id,
        "stable_id": out.stable_id,
        "title": out.title,
        "market_type": out.market_type,
        "asset_class": out.asset_class,
        "domain": out.domain,
        "visible_category": out.visible_category,
        "internal_domain": out.internal_domain,
        "category_mapping_reason": out.category_mapping_reason,
        "category_reclassified": out.category_reclassified,
        "status": out.status,
        "reason": out.reason,
        "yes_bid": out.yes_bid,
        "yes_ask": out.yes_ask,
        "last_price": out.last_price,
        "volume": out.volume,
        "p_market": out.p_market,
        "p_model": out.p_model,
        "edge": edge,
        "gross_profit_per_contract": None if edge is None else abs(edge),
        "required_edge": required_edge,
        "expected_profit_per_contract": expected_profit_per_contract,
        "expected_profit_on_position": expected_profit_on_position,
        "profit_rank_score": expected_profit_on_position or 0.0,
        "signal": out.signal if out.status == "ok" else "insufficient_data",
        "tradeable": out.tradeable,
        "signal_adjustment": out.signal_adjustment,
        "domain_model_name": out.domain_model_name,
        "domain_signal_adjustment": out.domain_signal_adjustment,
        "snapshot_signal_adjustment": out.snapshot_signal_adjustment,
        "microstructure_signal_adjustment": out.microstructure_signal_adjustment,
        "total_signal_adjustment": out.total_signal_adjustment,
        "domain_signal_status": out.domain_signal_status,
        "domain_confidence": out.domain_confidence,
        "domain_evidence_used": out.domain_evidence_used,
        "domain_missing_evidence": out.domain_missing_evidence,
        "domain_explanation": out.domain_explanation,
        "domain_debug": out.domain_debug or {},
        "parsed_market_type": (out.domain_debug or {}).get("parsed_market_type"),
        "evidence_quality": (out.domain_debug or {}).get("evidence_quality"),
        "adjustment_reason": (out.domain_debug or {}).get("adjustment_reason"),
        "missing_data_reason": (out.domain_debug or {}).get("missing_data_reason"),
        "confidence_rationale": (out.domain_debug or {}).get("confidence_rationale"),
        "sports_form": (out.domain_debug or {}).get("sports_form"),
        "sports_complexity_score": (out.domain_debug or {}).get("complexity_score"),
        "sports_participants": (out.domain_debug or {}).get("participants"),
        "sports_legs_count": (out.domain_debug or {}).get("legs_count"),
        "sports_thresholds": (out.domain_debug or {}).get("thresholds"),
        "sports_sport": (out.domain_debug or {}).get("sport"),
        "external_prob": (out.domain_debug or {}).get("external_prob"),
        "provider_match_confidence": (out.domain_debug or {}).get("provider_match_confidence"),
        "provider_freshness": (out.domain_debug or {}).get("provider_freshness"),
        "parsed_entertainment_form": (out.domain_debug or {}).get("parsed_entertainment_form"),
        "entertainment_vertical": (out.domain_debug or {}).get("entertainment_vertical"),
        "entertainment_metric": (out.domain_debug or {}).get("entertainment_metric"),
        "entertainment_platform": (out.domain_debug or {}).get("entertainment_platform"),
        "entertainment_entity": (out.domain_debug or {}).get("entertainment_entity"),
        "entertainment_evidence_status": (out.domain_debug or {}).get("entertainment_evidence_status"),
        "entertainment_missing_reason": (out.domain_debug or {}).get("entertainment_missing_reason"),
        "entertainment_adjustment_components": (out.domain_debug or {}).get("entertainment_adjustment_components"),
        "entertainment_provider_statuses": (out.domain_debug or {}).get("entertainment_provider_statuses"),
        "snapshot_signal_status": out.snapshot_signal_status,
        "prior_snapshot_count": out.prior_snapshot_count,
        "previous_p_market": out.signal_inputs.previous_p_market,
        "momentum": out.signal_inputs.momentum,
        "rolling_mean": out.signal_inputs.rolling_mean,
        "deviation": out.signal_inputs.deviation,
        "rolling_std": out.signal_inputs.rolling_std,
        "domain_adj": out.domain_signal_adjustment,
        "snapshot_adj": out.snapshot_signal_adjustment,
        "microstructure_adj": out.microstructure_signal_adjustment,
        "total_adj": out.total_signal_adjustment,
        "evidence_sources_used": out.evidence_sources_used,
        "missing_evidence_sources": out.missing_evidence_sources,
        "evidence_used": out.evidence_sources_used,
        "missing_evidence": out.missing_evidence_sources,
        "signal_inputs": out.signal_inputs.to_dict(),
        "data_sources": out.data_sources.to_dict(),
        "confidence": out.confidence if out.status == "ok" else 0.0,
        "position_size": out.position_size if out.status == "ok" else 0.0,
    }


def _build_prediction(
    market: ActiveMarket,
    macro_signals: MacroSignals | None,
    macro_status: str,
    crypto_signals: CryptoSignals | None,
    crypto_status: str,
) -> dict[str, object]:
    external_datasets = evidence_adapters.collect(market) if evidence_adapters is not None else {}
    result = _serialize_prediction(
        forecaster.predict(
            market=market,
            macro_signals=macro_signals,
            crypto_signals=crypto_signals,
            macro_status=macro_status,
            crypto_status=crypto_status,
            external_datasets=external_datasets,
        )
    )
    result["quote_status"] = market.quote_status
    result["quote_reason"] = market.quote_reason
    result["quote_source"] = market.quote_source
    result["quote_confidence"] = market.quote_confidence
    result["lifecycle_status"] = market.lifecycle_status
    result["active"] = market.is_active
    result["rankable_quote"] = market.has_rankable_quote
    result["raw_kalshi_category"] = market.category
    result["external_evidence_status"] = evidence_adapters.status_snapshot()["statuses"] if evidence_adapters is not None else {}
    return result


def _profit_rank_score(item: dict[str, object]) -> tuple[float, float, float, float]:
    edge = abs(float(item.get("edge") or 0.0))
    signal_inputs = item.get("signal_inputs")
    required_edge = item.get("required_edge")
    if required_edge is None and isinstance(signal_inputs, dict):
        required_edge = signal_inputs.get("required_edge")
    net_edge = item.get("expected_profit_per_contract")
    if net_edge is None:
        net_edge = max(edge - float(required_edge or 0.0), 0.0)
    position_profit = item.get("expected_profit_on_position")
    if position_profit is None:
        position_profit = float(net_edge or 0.0) * float(
            item.get("position_size") or item.get("confidence") or 0.0
        )
    return (
        float(position_profit or 0.0),
        float(net_edge or 0.0),
        edge,
        float(item.get("volume") or 0.0),
    )


def _edge_metrics(item: dict[str, object]) -> dict[str, object]:
    edge_value = item.get("edge")
    required_edge = item.get("required_edge")
    signal_inputs = item.get("signal_inputs")
    if required_edge is None and isinstance(signal_inputs, dict):
        required_edge = signal_inputs.get("required_edge")
    abs_edge = abs(float(edge_value or 0.0)) if edge_value is not None else None
    required = float(required_edge) if required_edge not in (None, "") else None
    edge_ratio = None
    edge_after_cost = None
    if abs_edge is not None and required is not None and required > 0.0:
        edge_ratio = abs_edge / required
        edge_after_cost = abs_edge - required
    quote_quality = _quote_quality_score(item)
    liquidity_score = min(1.0, max(0.0, float(item.get("volume") or 0.0) / 2000.0))
    confidence = max(0.0, min(1.0, float(item.get("confidence") or item.get("domain_confidence") or 0.0)))
    missing_evidence = item.get("missing_evidence_sources") if isinstance(item.get("missing_evidence_sources"), list) else []
    spread = _quote_spread(item)
    penalty = 0.0
    if item.get("rankable_quote") is not True:
        penalty += 15.0
    if missing_evidence:
        penalty += min(20.0, 3.0 * len(missing_evidence))
    if spread is not None and spread > 0.10:
        penalty += min(20.0, spread * 100.0)
    rank_score = (
        45.0 * min(float(edge_ratio or 0.0), 2.0)
        + 100.0 * float(abs_edge or 0.0)
        + 15.0 * confidence
        + 10.0 * quote_quality
        + 10.0 * liquidity_score
        - penalty
    )
    blockers = _blocker_reasons(item, required)
    unlocks = _what_would_improve(item)
    return {
        "abs_edge": None if abs_edge is None else round(abs_edge, 6),
        "edge_ratio": None if edge_ratio is None else round(edge_ratio, 6),
        "edge_after_cost": None if edge_after_cost is None else round(edge_after_cost, 6),
        "rank_score": round(max(0.0, rank_score), 4),
        "blocker_reason": "; ".join(blockers) if blockers else str(item.get("reason") or "below_threshold"),
        "what_would_improve": unlocks,
    }


def _quote_spread(item: dict[str, object]) -> float | None:
    bid = item.get("yes_bid")
    ask = item.get("yes_ask")
    if bid is None or ask is None:
        return None
    return max(float(ask) - float(bid), 0.0)


def _quote_quality_score(item: dict[str, object]) -> float:
    if item.get("quote_status") != "usable" or item.get("p_market") is None:
        return 0.0
    spread = _quote_spread(item)
    if spread is None:
        return 0.30
    return max(0.0, min(1.0, 1.0 - spread / 0.20))


def _blocker_reasons(item: dict[str, object], required_edge: float | None) -> list[str]:
    blockers: list[str] = []
    edge = item.get("edge")
    if item.get("tradeable") is not True and edge is not None and required_edge is not None:
        blockers.append(f"edge below required {required_edge:.4f}")
    if item.get("quote_status") != "usable":
        blockers.append(str(item.get("quote_reason") or item.get("quote_status") or "unusable_quote"))
    if item.get("rankable_quote") is not True:
        blockers.append("non-rankable quote")
    if float(item.get("volume") or 0.0) < MIN_RANKED_VOLUME:
        blockers.append("low liquidity")
    missing = item.get("missing_evidence_sources")
    if isinstance(missing, list) and missing:
        blockers.append("missing " + ", ".join(str(value) for value in missing[:4]))
    reason = item.get("reason")
    if reason and not blockers:
        blockers.append(str(reason))
    return blockers


def _what_would_improve(item: dict[str, object]) -> list[str]:
    improvements: list[str] = []
    missing = item.get("missing_evidence_sources")
    if isinstance(missing, list):
        for source in missing:
            source_name = str(source)
            if source_name not in improvements:
                improvements.append(source_name)
    if item.get("rankable_quote") is not True:
        improvements.append("needs_rankable_quote")
    if item.get("quote_status") != "usable":
        improvements.append("needs_usable_quote")
    spread = _quote_spread(item)
    if spread is not None and spread > 0.10:
        improvements.append("needs_tighter_spread")
    if float(item.get("volume") or 0.0) < MIN_RANKED_VOLUME:
        improvements.append("needs_better_liquidity")
    if item.get("previous_p_market") is None:
        improvements.append("needs_more_snapshot_history")
    return improvements[:8]


def _annotate_rank_fields(items: list[dict[str, object]]) -> None:
    for item in items:
        item.update(_edge_metrics(item))


def _empty_scan_message(all_results: list[dict[str, object]]) -> str:
    usable_quotes = sum(
        1 for item in all_results if item.get("quote_status") == "usable"
    )
    rankable_quotes = sum(
        1 for item in all_results if item.get("rankable_quote") is True
    )
    model_ready = sum(1 for item in all_results if item.get("status") == "ok")
    tradeable = sum(1 for item in all_results if item.get("tradeable") is True)

    if usable_quotes == 0:
        return "No scanned markets currently have usable live quotes."
    if model_ready == 0:
        return (
            f"{usable_quotes} scanned markets have usable live quotes, but none have sufficient "
            "model inputs yet. General markets need at least one prior live snapshot before "
            "the scanner can estimate an edge."
        )
    if tradeable == 0:
        return (
            f"{model_ready} markets have live model inputs and {rankable_quotes} have rankable "
            "quotes, but no edge clears the cost-adjusted threshold."
        )
    return (
        f"{tradeable} markets have cost-adjusted trade signals, but they were excluded from "
        "the ranked list by quote quality or volume filters."
    )


@app.get("/")
def root() -> dict[str, object]:
    return {"status": "ok", "service": "Kalsher API", "version": "0.2.0"}


@app.get("/health")
def health() -> dict[str, object]:
    if not _init_backend():
        return {
            "status": "degraded",
            "reason": _BACKEND_ERROR or "backend_unavailable",
            "data_source_status": {
                "kalshi": "unavailable",
                "macro": "unavailable",
                "crypto": "unavailable",
                "snapshots": "unavailable",
            },
        }
    macro_signals, macro_status = _resolve_macro_signals()
    crypto_signals, crypto_status = _resolve_crypto_signals()
    return {
        "status": "ok",
        "data_source_status": {
            "kalshi": "unknown",
            "macro": macro_status,
            "crypto": crypto_status,
            "snapshots": kalshi_client.last_snapshot_status,
        },
        "details": {
            "kalshi": {"status": "unknown", "base_url": kalshi_client.base_url},
            "snapshots": {
                "status": kalshi_client.last_snapshot_status,
                "error": kalshi_client.last_snapshot_error,
            },
            "fred": {"status": macro_status, "available": macro_signals is not None},
            "coingecko": {"status": crypto_status, "available": crypto_signals is not None},
        },
        "macro_available": macro_signals is not None,
        "crypto_available": crypto_signals is not None,
    }


@app.post("/predict")
def predict(req: PredictRequest) -> dict[str, object]:
    if not _init_backend():
        return _degraded_response(_BACKEND_ERROR or "backend_unavailable")
    _init_evidence()
    try:
        market = kalshi_client.get_market(req.market_id)
    except DataUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    macro_signals, macro_status = _resolve_macro_signals()
    crypto_signals, crypto_status = _resolve_crypto_signals()
    return _build_prediction(
        market=market,
        macro_signals=macro_signals,
        macro_status=macro_status,
        crypto_signals=crypto_signals,
        crypto_status=crypto_status,
    )


@app.get("/scan")
def scan() -> dict[str, object]:
    if not _init_backend():
        return _degraded_response(_BACKEND_ERROR or "backend_unavailable")
    _init_evidence()
    return _scan_payload()


@app.get("/scan/summary")
def scan_summary() -> dict[str, object]:
    if not _init_backend():
        return _degraded_response(_BACKEND_ERROR or "backend_unavailable")
    _init_evidence()
    payload = _scan_payload()
    return {
        "count": payload["count"],
        "ranked_count": payload["ranked_count"],
        "near_miss_count": payload["near_miss_count"],
        "message": payload["message"],
        "data_source_status": payload["data_source_status"],
        "external_evidence_status": payload["external_evidence_status"],
        "blocker_counts": payload["blocker_counts"],
        "trade_blocker_counts": payload["trade_blocker_counts"],
        "edge_status_counts": payload["edge_status_counts"],
        "top_missing_evidence": payload["top_missing_evidence"],
        "top_unknown_tokens": payload["top_unknown_tokens"],
        "rankable_but_no_edge": payload["rankable_but_no_edge"],
        "nonrankable_but_edge": payload["nonrankable_but_edge"],
        "entertainment_market_count": payload["entertainment_market_count"],
        "entertainment_scored_count": payload["entertainment_scored_count"],
        "entertainment_missing_evidence_counts": payload["entertainment_missing_evidence_counts"],
        "entertainment_provider_status_by_source": payload["entertainment_provider_status_by_source"],
        "entertainment_unsupported_contract_examples": payload["entertainment_unsupported_contract_examples"],
        "entertainment_top_entities": payload["entertainment_top_entities"],
        "entertainment_direct_metric_count": payload["entertainment_direct_metric_count"],
        "entertainment_context_only_count": payload["entertainment_context_only_count"],
        "entertainment_discovery_enabled": payload["entertainment_discovery_enabled"],
        "entertainment_discovered_count": payload["entertainment_discovered_count"],
        "entertainment_discovery_query_count": payload["entertainment_discovery_query_count"],
        "entertainment_discovery_error_count": payload["entertainment_discovery_error_count"],
        "entertainment_discovery_examples": payload["entertainment_discovery_examples"],
        "entertainment_discovery_missing_reason": payload["entertainment_discovery_missing_reason"],
    }


@app.get("/diagnostics/export", response_model=None)
def diagnostics_export(format: str = "json"):
    if not _init_backend():
        return _degraded_response(_BACKEND_ERROR or "backend_unavailable")
    _init_evidence()
    payload = _scan_payload()
    export = {
        "model_coverage": payload["model_coverage"],
        "unclassified_examples": payload["unclassified_examples"],
        "top_missing_evidence": payload["top_missing_evidence"],
        "top_unknown_tokens": payload["top_unknown_tokens"],
        "blocker_counts": payload["blocker_counts"],
        "trade_blocker_counts": payload["trade_blocker_counts"],
    }
    if format.lower() != "csv":
        return export
    lines = ["section,name,value"]
    for section, values in export.items():
        if isinstance(values, dict):
            for name, value in values.items():
                lines.append(f"{section},{name},{value}")
        elif isinstance(values, list):
            for index, value in enumerate(values):
                lines.append(f"{section},{index},{str(value).replace(',', ';')}")
    return Response("\n".join(lines) + "\n", media_type="text/csv")


def _scan_payload() -> dict[str, object]:
    try:
        markets = kalshi_client.get_active_markets(limit=500)
    except DataUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    macro_signals, macro_status = _resolve_macro_signals()
    crypto_signals, crypto_status = _resolve_crypto_signals()
    all_results = [
        _build_prediction(
            market=market,
            macro_signals=macro_signals,
            macro_status=macro_status,
            crypto_signals=crypto_signals,
            crypto_status=crypto_status,
        )
        for market in markets
    ]
    _annotate_rank_fields(all_results)
    top_opportunities = [
        item
        for item in all_results
        if (
            item["status"] == "ok"
            and item["p_market"] is not None
            and item["edge"] is not None
            and item["tradeable"] is True
            and item.get("quote_status") == "usable"
            and item.get("rankable_quote") is True
            and float(item["volume"] or 0.0) >= MIN_RANKED_VOLUME
        )
    ]
    top_opportunities.sort(
        key=_profit_rank_score,
        reverse=True,
    )
    near_misses = [
        item
        for item in all_results
        if (
            item.get("status") == "ok"
            and item.get("p_market") is not None
            and item.get("p_model") is not None
            and item.get("edge") is not None
            and item.get("required_edge") is not None
            and item.get("tradeable") is not True
        )
    ]
    near_misses.sort(
        key=lambda item: (
            float(item.get("rank_score") or 0.0),
            float(item.get("edge_ratio") or 0.0),
            float(item.get("abs_edge") or 0.0),
        ),
        reverse=True,
    )
    diagnostics = sorted(
        all_results,
        key=lambda item: (
            item["status"] == "ok",
            item["p_market"] is not None,
            float(item["volume"] or 0.0),
        ),
        reverse=True,
    )
    missing_evidence_counts = _missing_evidence_counts(all_results)
    unknown_tokens = _most_common_unknown_tokens(all_results)
    summary = _summary_diagnostics(all_results)
    provider_snapshot = evidence_adapters.status_snapshot() if evidence_adapters is not None else {"statuses": {}}
    provider_status_by_domain = _provider_status_by_domain(all_results)
    provider_errors_by_domain = _provider_errors_by_domain(all_results)
    entertainment_diagnostics = _entertainment_diagnostics(all_results)
    return {
        "count": len(diagnostics),
        "ranked_count": len(top_opportunities),
        "markets": diagnostics,
        "diagnostics": diagnostics,
        "ranked_markets": top_opportunities,
        "top_opportunities": top_opportunities,
        "near_misses": near_misses[:25],
        "closest_edges": near_misses[:25],
        "top_candidates": near_misses[:25],
        "near_miss_count": len(near_misses),
        "message": None if top_opportunities else _empty_scan_message(all_results),
        "data_source_status": {
            "kalshi": "live",
            "macro": macro_status,
            "crypto": crypto_status,
            "snapshots": kalshi_client.last_snapshot_status,
        },
        "data_source_errors": {
            "snapshots": kalshi_client.last_snapshot_error,
        },
        "external_evidence_status": provider_snapshot,
        "provider_status_by_domain": provider_status_by_domain,
        "provider_errors_by_domain": provider_errors_by_domain,
        **entertainment_diagnostics,
        "pages_fetched": kalshi_client.last_diagnostics.get("pages_fetched", 0),
        "markets_fetched": kalshi_client.last_diagnostics.get("markets_fetched", 0),
        "active_markets": kalshi_client.last_diagnostics.get("active_markets", 0),
        "usable_quotes": sum(1 for item in all_results if item.get("quote_status") == "usable"),
        "rankable_quotes": sum(1 for item in all_results if item.get("rankable_quote") is True),
        "live_models": sum(1 for item in all_results if item.get("status") == "ok"),
        "insufficient_data": sum(1 for item in all_results if item.get("status") != "ok"),
        "tradeable_count": sum(1 for item in all_results if item.get("tradeable") is True),
        "domain_counts": _count_values(all_results, "internal_domain"),
        "raw_kalshi_category_counts": _count_values(all_results, "visible_category"),
        "domain_model_status_counts": _count_values(all_results, "domain_signal_status"),
        "missing_model_counts": _count_missing_models(all_results),
        "missing_evidence_counts": missing_evidence_counts,
        "blocker_counts": summary["blocker_counts"],
        "trade_blocker_counts": summary["trade_blocker_counts"],
        "edge_status_counts": summary["edge_status_counts"],
        "top_missing_evidence": list(missing_evidence_counts.items())[:10],
        "top_unknown_tokens": unknown_tokens,
        "rankable_but_no_edge": summary["rankable_but_no_edge"],
        "nonrankable_but_edge": summary["nonrankable_but_edge"],
        "active_domain_models": _active_domain_models(all_results),
        "inactive_domain_models": _inactive_domain_models(all_results),
        "model_coverage": _model_coverage(all_results),
        "unsupported_domain_count": sum(
            1 for item in all_results if item.get("domain_signal_status") == "model_missing"
        ),
        "unclassified_examples": _unclassified_examples(all_results),
        "most_common_unknown_tokens": unknown_tokens,
        "markets_with_domain_adj": _count_nonzero(all_results, "domain_adj"),
        "markets_with_external_weather": _count_evidence_used(all_results, "weather_data"),
        "markets_with_external_news": _count_evidence_used(all_results, "culture_news_data") + _count_evidence_used(all_results, "legal_geo_news_data") + _count_evidence_used(all_results, "polling_data"),
        "markets_with_external_financial": _count_evidence_used(all_results, "financial_market_data"),
        "markets_with_external_crypto": _count_evidence_used(all_results, "coingecko"),
        "markets_with_external_sports": _count_evidence_used(all_results, "sports_evidence"),
        "markets_with_external_macro": _count_evidence_used(all_results, "fred"),
        "markets_with_snapshot_adj": _count_nonzero(all_results, "snapshot_adj"),
        "markets_with_microstructure_adj": _count_nonzero(all_results, "microstructure_adj"),
        "markets_with_any_adjustment": sum(
            1 for item in all_results if abs(float(item.get("total_adj") or 0.0)) > 0.0
        ),
        "snapshot_status": kalshi_client.last_snapshot_status,
        "entertainment_discovery_enabled": kalshi_client.last_diagnostics.get("entertainment_discovery_enabled", False),
        "entertainment_discovered_count": kalshi_client.last_diagnostics.get("entertainment_discovered_count", 0),
        "entertainment_discovery_query_count": kalshi_client.last_diagnostics.get("entertainment_discovery_query_count", 0),
        "entertainment_discovery_error_count": kalshi_client.last_diagnostics.get("entertainment_discovery_error_count", 0),
        "entertainment_discovery_examples": kalshi_client.last_diagnostics.get("entertainment_discovery_examples", []),
        "entertainment_discovery_missing_reason": kalshi_client.last_diagnostics.get("entertainment_discovery_missing_reason"),
    }


def _count_values(items: list[dict[str, object]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        value = str(item.get(key) or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return counts


def _count_missing_models(items: list[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        missing = item.get("missing_evidence_sources")
        if not isinstance(missing, list):
            continue
        for source in missing:
            source_name = str(source)
            if source_name.endswith("_model_missing"):
                counts[source_name] = counts.get(source_name, 0) + 1
    return counts


def _missing_evidence_counts(items: list[dict[str, object]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        missing = item.get("missing_evidence_sources")
        if not isinstance(missing, list):
            continue
        for source in missing:
            source_name = str(source)
            counts[source_name] = counts.get(source_name, 0) + 1
    return dict(sorted(counts.items(), key=lambda pair: pair[1], reverse=True))


def _entertainment_diagnostics(items: list[dict[str, object]]) -> dict[str, object]:
    entertainment = [item for item in items if item.get("internal_domain") == "entertainment/culture"]
    missing_counts: dict[str, int] = {}
    provider_statuses: dict[str, dict[str, int]] = {}
    entities: dict[str, int] = {}
    unsupported_examples: list[dict[str, object]] = []
    direct_metric_count = 0
    context_only_count = 0
    scored_count = 0
    for item in entertainment:
        if item.get("domain_signal_status") == "active":
            scored_count += 1
        if item.get("entertainment_evidence_status") == "direct_metric_available":
            direct_metric_count += 1
        if item.get("entertainment_evidence_status") == "context_only":
            context_only_count += 1
        reason = item.get("entertainment_missing_reason")
        if reason:
            reason_text = str(reason)
            missing_counts[reason_text] = missing_counts.get(reason_text, 0) + 1
            if len(unsupported_examples) < 5 and reason_text in {"unsupported_or_ambiguous_entertainment_contract", "context_only_without_calibrated_social_baseline"}:
                unsupported_examples.append({"market_id": item.get("market_id"), "title": item.get("title"), "reason": reason_text})
        entity = item.get("entertainment_entity")
        if entity:
            entity_text = str(entity)
            entities[entity_text] = entities.get(entity_text, 0) + 1
        statuses = item.get("entertainment_provider_statuses")
        if isinstance(statuses, dict):
            for source, status in statuses.items():
                source_key = str(source)
                status_key = str(status)
                provider_statuses.setdefault(source_key, {})
                provider_statuses[source_key][status_key] = provider_statuses[source_key].get(status_key, 0) + 1
    return {
        "entertainment_market_count": len(entertainment),
        "entertainment_scored_count": scored_count,
        "entertainment_missing_evidence_counts": dict(sorted(missing_counts.items(), key=lambda pair: pair[1], reverse=True)),
        "entertainment_provider_status_by_source": provider_statuses,
        "entertainment_unsupported_contract_examples": unsupported_examples,
        "entertainment_top_entities": [entity for entity, _ in sorted(entities.items(), key=lambda pair: pair[1], reverse=True)[:10]],
        "entertainment_direct_metric_count": direct_metric_count,
        "entertainment_context_only_count": context_only_count,
    }


def _summary_diagnostics(items: list[dict[str, object]]) -> dict[str, object]:
    blocker_counts = {
        "model_missing": sum(1 for item in items if item.get("domain_signal_status") == "model_missing"),
        "flat_history": _count_reason(items, "flat_history"),
        "insufficient_history": _count_reason(items, "insufficient_history"),
        "spread_too_wide": sum(1 for item in items if item.get("quote_status") == "spread_too_wide" or _contains_reason(item, "spread")),
        "edge_below_threshold": sum(
            1
            for item in items
            if item.get("edge") is not None
            and abs(float(item.get("edge") or 0.0)) <= float(item.get("required_edge") or 0.0)
        ),
    }
    trade_blocker_counts = {
        "not_tradeable": sum(1 for item in items if item.get("tradeable") is not True),
        "nonrankable_quote": sum(1 for item in items if item.get("rankable_quote") is not True),
        "unusable_quote": sum(1 for item in items if item.get("quote_status") != "usable"),
        "low_volume": sum(1 for item in items if float(item.get("volume") or 0.0) < MIN_RANKED_VOLUME),
        "missing_edge": sum(1 for item in items if item.get("edge") is None),
    }
    edge_status_counts = {
        "cleared": sum(
            1
            for item in items
            if item.get("edge") is not None
            and abs(float(item.get("edge") or 0.0)) > float(item.get("required_edge") or 0.0)
        ),
        "below_threshold": blocker_counts["edge_below_threshold"],
        "missing": trade_blocker_counts["missing_edge"],
    }
    return {
        "blocker_counts": blocker_counts,
        "trade_blocker_counts": trade_blocker_counts,
        "edge_status_counts": edge_status_counts,
        "rankable_but_no_edge": sum(
            1 for item in items if item.get("rankable_quote") is True and item.get("edge") is None
        ),
        "nonrankable_but_edge": sum(
            1 for item in items if item.get("rankable_quote") is not True and item.get("edge") is not None
        ),
    }


def _contains_reason(item: dict[str, object], needle: str) -> bool:
    text = " ".join(
        str(item.get(key) or "")
        for key in ("reason", "quote_reason", "missing_data_reason", "adjustment_reason")
    ).lower()
    return needle in text


def _count_reason(items: list[dict[str, object]], needle: str) -> int:
    return sum(1 for item in items if _contains_reason(item, needle))


def _active_domain_models(items: list[dict[str, object]]) -> list[str]:
    active = {
        str(item.get("domain_model_name"))
        for item in items
        if item.get("domain_signal_status") == "active" and item.get("domain_model_name")
    }
    return sorted(active)


def _inactive_domain_models(items: list[dict[str, object]]) -> list[str]:
    active = set(_active_domain_models(items))
    seen = {
        str(item.get("domain_model_name"))
        for item in items
        if item.get("domain_model_name")
    }
    return sorted(name for name in seen if name not in active)


def _model_coverage(items: list[dict[str, object]]) -> list[dict[str, object]]:
    coverage: list[dict[str, object]] = []
    model_names = sorted({str(item.get("domain_model_name")) for item in items if item.get("domain_model_name")})
    for model_name in model_names:
        handled = [item for item in items if item.get("domain_model_name") == model_name]
        missing_counts = _missing_evidence_counts(handled)
        coverage.append(
            {
                "model_name": model_name,
                "domain": str(handled[0].get("domain") or "unknown") if handled else "unknown",
                "markets": len(handled),
                "evaluated": sum(1 for item in handled if item.get("domain_signal_status") != "not_evaluated"),
                "active": sum(1 for item in handled if item.get("domain_signal_status") == "active"),
                "nonzero_domain_adj": _count_nonzero(handled, "domain_adj"),
                "most_common_missing_evidence": list(missing_counts.items())[:3],
            }
        )
    return coverage


def _unclassified_examples(items: list[dict[str, object]], limit: int = 8) -> list[dict[str, object]]:
    examples: list[dict[str, object]] = []
    for item in items:
        if item.get("domain") != "general/unknown":
            continue
        examples.append(
            {
                "market_id": item.get("market_id"),
                "title": item.get("title"),
                "quote_status": item.get("quote_status"),
                "domain_signal_status": item.get("domain_signal_status"),
            }
        )
        if len(examples) >= limit:
            break
    return examples


def _most_common_unknown_tokens(items: list[dict[str, object]], limit: int = 12) -> list[tuple[str, int]]:
    counts: dict[str, int] = {}
    stop = {"WILL", "THE", "A", "AN", "YES", "NO", "OVER", "UNDER", "BY", "TO", "IN", "ON", "AND", "OR"}
    for item in items:
        if item.get("domain") != "general/unknown":
            continue
        text = f"{item.get('market_id') or ''} {item.get('title') or ''}".upper()
        for token in re.findall(r"[A-Z0-9]{3,}", text):
            if token in stop or token.isdigit():
                continue
            counts[token] = counts.get(token, 0) + 1
    return sorted(counts.items(), key=lambda pair: pair[1], reverse=True)[:limit]


def _count_nonzero(items: list[dict[str, object]], key: str) -> int:
    return sum(1 for item in items if abs(float(item.get(key) or 0.0)) > 0.0)


def _count_evidence_used(items: list[dict[str, object]], source: str) -> int:
    count = 0
    for item in items:
        used = item.get("evidence_sources_used")
        domain_used = item.get("domain_evidence_used")
        if (isinstance(used, list) and source in used) or (isinstance(domain_used, list) and source in domain_used):
            count += 1
    return count


def _provider_status_by_domain(items: list[dict[str, object]]) -> dict[str, dict[str, int]]:
    statuses: dict[str, dict[str, int]] = {}
    for item in items:
        domain = str(item.get("domain") or item.get("internal_domain") or "unknown")
        status = str(item.get("domain_signal_status") or "unknown")
        statuses.setdefault(domain, {})
        statuses[domain][status] = statuses[domain].get(status, 0) + 1
    return statuses


def _provider_errors_by_domain(items: list[dict[str, object]]) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = {}
    for item in items:
        debug = item.get("domain_debug")
        if not isinstance(debug, dict):
            continue
        error = debug.get("provider_error")
        if not error:
            continue
        domain = str(item.get("domain") or item.get("internal_domain") or "unknown")
        errors.setdefault(domain, []).append(str(error))
    return errors


# ---- Vercel /api prefix routes -------------------------------------------
_api_router = APIRouter(prefix="/api")

_api_router.get("/")(root)
_api_router.get("/health")(health)
_api_router.post("/predict")(predict)
_api_router.get("/scan")(scan)
_api_router.get("/scan/summary")(scan_summary)
_api_router.get("/diagnostics/export")(diagnostics_export)

app.include_router(_api_router)
