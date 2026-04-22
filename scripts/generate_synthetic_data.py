from __future__ import annotations

from datetime import datetime, timedelta, timezone
import random

import pandas as pd


def make_dataset(n_markets: int = 6, steps: int = 240) -> pd.DataFrame:
    rng = random.Random(42)
    rows = []
    for m in range(n_markets):
        market_id = f"MKT-{m:03d}"
        p = 0.5 + rng.uniform(-0.1, 0.1)
        start = datetime.now(timezone.utc) - timedelta(hours=8)
        expiry = start + timedelta(hours=12)
        for i in range(steps):
            ts = start + timedelta(minutes=i)
            p = max(0.01, min(0.99, p + rng.uniform(-0.015, 0.015)))
            spread = 0.02 + abs(rng.gauss(0.0, 0.01))
            rows.append(
                {
                    "market_id": market_id,
                    "ts": ts,
                    "yes_bid": max(0.0, p - spread / 2),
                    "yes_ask": min(1.0, p + spread / 2),
                    "volume": max(1.0, 100 + rng.gauss(0, 25)),
                    "depth_yes": max(1.0, 60 + rng.gauss(0, 10)),
                    "depth_no": max(1.0, 60 + rng.gauss(0, 10)),
                    "expires_at": expiry,
                }
            )
    return pd.DataFrame(rows)


if __name__ == "__main__":
    df = make_dataset()
    df.to_parquet("data/snapshots.parquet", index=False)
    print(f"Wrote {len(df)} rows to data/snapshots.parquet")
