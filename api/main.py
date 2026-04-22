from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel

from execution.signal_engine import generate_signal
from live.inference import LiveForecaster

app = FastAPI(title="Kalsher API", version="0.1.0")
forecaster = LiveForecaster()


class PredictRequest(BaseModel):
    market_id: str
    p_market: float


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/predict")
def predict(req: PredictRequest) -> dict[str, object]:
    out = forecaster.predict(req.market_id, req.p_market)
    signal = generate_signal(out.edge)
    return {
        "market_id": out.market_id,
        "p_market": out.p_market,
        "p_model": out.p_model,
        "edge": out.edge.edge,
        "sigma": out.edge.sigma,
        "zscore": out.edge.zscore,
        "tradeable": out.edge.tradeable,
        "signal": signal.action,
        "confidence": signal.confidence,
        "reason": signal.reason,
    }
