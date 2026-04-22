from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(slots=True)
class TimeSplit:
    train_end: pd.Timestamp
    val_end: pd.Timestamp


def split_by_time(df: pd.DataFrame, split: TimeSplit) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    x = df.sort_values("ts")
    train = x[x["ts"] < split.train_end]
    val = x[(x["ts"] >= split.train_end) & (x["ts"] < split.val_end)]
    test = x[x["ts"] >= split.val_end]
    return train, val, test
