from __future__ import annotations

import json
from urllib import request


API_URL = "http://127.0.0.1:8000/predict"
MARKETS = [
    "BTC-2026-06-ABOVE-80000",
    "ETH-2026-06-ABOVE-5000",
    "CPI-2026-05-ABOVE-3PCT",
]


def predict(market_id: str) -> dict:
    payload = {"market_id": market_id}
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(
        API_URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> None:
    results = [predict(market_id) for market_id in MARKETS]
    results.sort(key=lambda body: abs(float(body.get("edge") or 0.0)), reverse=True)

    for body in results:
        print(
            "market_id={market_id} p_market={p_market} p_model={p_model} "
            "signal={signal} tradeable={tradeable} status={status} reason={reason}".format(
                market_id=body["market_id"],
                p_market=body["p_market"],
                p_model=body["p_model"],
                signal=body["signal"],
                tradeable=body["tradeable"],
                status=body["status"],
                reason=body["reason"],
            )
        )


if __name__ == "__main__":
    main()
