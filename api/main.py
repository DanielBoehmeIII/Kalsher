from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from data.crypto_client import CryptoClient, CryptoSignals
from data.exceptions import DataUnavailableError
from data.kalshi_client import ActiveMarket, KalshiClient
from data.macro_client import MacroClient, MacroSignals
from execution.signal_engine import generate_signal
from live.inference import InferenceOutput, LiveForecaster

app = FastAPI(title="Kalsher API", version="0.2.0")
forecaster = LiveForecaster()
kalshi_client = KalshiClient()
macro_client = MacroClient()
crypto_client = CryptoClient()


class PredictRequest(BaseModel):
    market_id: str


def _resolve_macro_signals() -> tuple[MacroSignals | None, str]:
    try:
        return macro_client.get_macro_signals(), "fred"
    except DataUnavailableError:
        return None, "fail"


def _resolve_crypto_signals() -> tuple[CryptoSignals | None, str]:
    try:
        return crypto_client.get_crypto_signals(), "coingecko"
    except DataUnavailableError:
        return None, "fail"


def _serialize_prediction(out: InferenceOutput) -> dict[str, object]:
    signal = generate_signal(out.edge)
    return {
        "market_id": out.market_id,
        "title": out.title,
        "market_type": out.market_type,
        "asset_class": out.asset_class,
        "status": out.status,
        "reason": out.reason,
        "yes_bid": out.yes_bid,
        "yes_ask": out.yes_ask,
        "volume": out.volume,
        "p_market": out.p_market,
        "p_model": out.p_model,
        "edge": None if out.edge is None else out.edge.edge,
        "signal": out.signal if out.status == "ok" else "insufficient_data",
        "tradeable": out.tradeable,
        "signal_adjustment": out.signal_adjustment,
        "signal_inputs": out.signal_inputs.to_dict(),
        "data_sources": out.data_sources.to_dict(),
        "confidence": signal.confidence if out.status == "ok" else 0.0,
    }


def _build_prediction(
    market: ActiveMarket,
    macro_signals: MacroSignals | None,
    macro_status: str,
    crypto_signals: CryptoSignals | None,
    crypto_status: str,
) -> dict[str, object]:
    return _serialize_prediction(
        forecaster.predict(
            market=market,
            macro_signals=macro_signals,
            crypto_signals=crypto_signals,
            macro_status=macro_status,
            crypto_status=crypto_status,
        )
    )


@app.get("/health")
def health() -> dict[str, object]:
    macro_signals, macro_status = _resolve_macro_signals()
    crypto_signals, crypto_status = _resolve_crypto_signals()
    return {
        "status": "ok",
        "data_source_status": {
            "kalshi": "unknown",
            "macro": macro_status,
            "crypto": crypto_status,
        },
        "macro_available": macro_signals is not None,
        "crypto_available": crypto_signals is not None,
    }


@app.post("/predict")
def predict(req: PredictRequest) -> dict[str, object]:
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
    results = all_results
    results.sort(
        key=lambda item: (
            item["status"] != "ok",
            -abs(float(item["edge"])) if item["edge"] is not None else 0.0,
        )
    )
    return {
        "count": len(results),
        "markets": results,
        "data_source_status": {
            "kalshi": "live",
            "macro": macro_status,
            "crypto": crypto_status,
        },
    }
