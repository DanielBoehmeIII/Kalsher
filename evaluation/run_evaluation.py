from __future__ import annotations

import pandas as pd

from backtest.engine import BacktestConfig, run_backtest
from evaluation.mispricing import estimate_edge
from features.feature_builder import FeatureBuilder


def evaluate_with_backtest(df: pd.DataFrame) -> dict[str, float]:
    feat = FeatureBuilder().build(df)
    feat = feat.dropna(subset=["target_ret_15m"])
    feat["edge"] = feat.apply(
        lambda r: estimate_edge(p_model_samples=(r["p_mkt"] + 0.01) * pd.Series([0.95, 1.0, 1.05]).to_numpy(), p_market=r["p_mkt"]).edge,
        axis=1,
    )
    res = run_backtest(feat, BacktestConfig())
    return {
        "pnl": res.pnl,
        "trades": float(res.trades),
        "hit_rate": res.hit_rate,
        "max_drawdown": res.max_drawdown,
    }
