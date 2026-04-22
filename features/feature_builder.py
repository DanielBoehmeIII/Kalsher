from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


REQUIRED_COLUMNS = [
    "ts",
    "market_id",
    "yes_bid",
    "yes_ask",
    "volume",
    "depth_yes",
    "depth_no",
    "expires_at",
]


@dataclass(slots=True)
class FeatureBuilder:
    horizons: tuple[int, ...] = (5, 15, 60)

    def build(self, snapshots: pd.DataFrame, external: pd.DataFrame | None = None) -> pd.DataFrame:
        self._validate_columns(snapshots)
        df = snapshots.copy()
        df["ts"] = pd.to_datetime(df["ts"], utc=True)
        df["expires_at"] = pd.to_datetime(df["expires_at"], utc=True)
        df = df.sort_values(["market_id", "ts"])
        df["p_mkt"] = ((df["yes_bid"] + df["yes_ask"]) / 2.0).clip(0.0, 1.0)
        df["spread"] = (df["yes_ask"] - df["yes_bid"]).clip(lower=0.0)
        df["book_imbalance"] = (df["depth_yes"] - df["depth_no"]) / (df["depth_yes"] + df["depth_no"] + 1e-6)
        df["ret_1"] = df.groupby("market_id")["p_mkt"].diff().fillna(0.0)
        df["vol_10"] = (
            df.groupby("market_id")["ret_1"]
            .rolling(window=10, min_periods=3)
            .std()
            .reset_index(level=0, drop=True)
            .fillna(0.0)
        )
        df["mom_10"] = (
            df.groupby("market_id")["p_mkt"]
            .diff(10)
            .fillna(0.0)
        )
        df["volume_accel"] = df.groupby("market_id")["volume"].diff().fillna(0.0)
        df["mins_to_expiry"] = (df["expires_at"] - df["ts"]).dt.total_seconds() / 60.0

        for h in self.horizons:
            future = df.groupby("market_id")["p_mkt"].shift(-h)
            df[f"target_dir_{h}m"] = (future > df["p_mkt"]).astype(int)
            df[f"target_ret_{h}m"] = future - df["p_mkt"]

        if external is not None and not external.empty:
            ext = external.copy()
            ext["available_at"] = pd.to_datetime(ext["available_at"], utc=True)
            ext = ext.sort_values("available_at")
            df = pd.merge_asof(
                df.sort_values("ts"),
                ext[["available_at", "forecast_prob", "dispersion", "sentiment"]],
                left_on="ts",
                right_on="available_at",
                direction="backward",
            )
            df["ext_gap"] = df["forecast_prob"] - df["p_mkt"]

        return df

    @staticmethod
    def _validate_columns(df: pd.DataFrame) -> None:
        missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"Missing required columns: {missing}")
