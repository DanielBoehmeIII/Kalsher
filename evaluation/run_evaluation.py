from __future__ import annotations

import pandas as pd

from backtest.engine import BacktestConfig, run_backtest


def evaluate_with_backtest(df: pd.DataFrame) -> dict[str, float]:
    res = run_backtest(df, BacktestConfig())
    return {
        "pnl": res.pnl,
        "trades": float(res.trades),
        "hit_rate": res.hit_rate,
        "average_edge": res.average_edge,
        "average_realized_edge": res.average_realized_edge,
        "cumulative_return": res.cumulative_return,
        "sharpe_like": res.sharpe_like,
        "max_drawdown": res.max_drawdown,
    }
