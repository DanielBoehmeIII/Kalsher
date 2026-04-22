from __future__ import annotations

import pandas as pd


def baseline_market_implied(df: pd.DataFrame) -> pd.Series:
    return df["p_mkt"].clip(0.0, 1.0)


def baseline_twap(df: pd.DataFrame, window: int = 30) -> pd.Series:
    return (
        df.groupby("market_id")["p_mkt"]
        .rolling(window=window, min_periods=1)
        .mean()
        .reset_index(level=0, drop=True)
        .clip(0.0, 1.0)
    )


def baseline_persistence_direction(df: pd.DataFrame) -> pd.Series:
    return (df["ret_1"] > 0).astype(int)
