from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import pandas as pd

from data_models.schemas import ExternalObservation, MarketSnapshot


class ParquetStore:
    def __init__(self, root: str = "data") -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def append_snapshots(self, table: str, rows: list[MarketSnapshot]) -> Path:
        path = self.root / f"{table}.parquet"
        df = pd.DataFrame([asdict(r) for r in rows])
        if path.exists():
            prev = pd.read_parquet(path)
            df = pd.concat([prev, df], ignore_index=True)
        df.to_parquet(path, index=False)
        return path

    def append_external(self, table: str, rows: list[ExternalObservation]) -> Path:
        path = self.root / f"{table}.parquet"
        df = pd.DataFrame([asdict(r) for r in rows])
        if path.exists():
            prev = pd.read_parquet(path)
            df = pd.concat([prev, df], ignore_index=True)
        df.to_parquet(path, index=False)
        return path
