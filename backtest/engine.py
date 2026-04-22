from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(slots=True)
class BacktestConfig:
    fee_bps: float = 20.0
    slippage_bps: float = 10.0
    max_position: float = 1000.0
    edge_threshold: float = 0.02


@dataclass(slots=True)
class BacktestResult:
    pnl: float
    trades: int
    hit_rate: float
    max_drawdown: float


def run_backtest(df: pd.DataFrame, cfg: BacktestConfig) -> BacktestResult:
    cash = 0.0
    equity_curve: list[float] = []
    trades = 0
    wins = 0

    for _, row in df.iterrows():
        edge = row.get("edge", 0.0)
        future_ret = row.get("target_ret_15m", 0.0)
        if abs(edge) < cfg.edge_threshold:
            equity_curve.append(cash)
            continue

        direction = 1 if edge > 0 else -1
        gross = direction * future_ret * cfg.max_position
        cost = cfg.max_position * (cfg.fee_bps + cfg.slippage_bps) / 10000.0
        trade_pnl = gross - cost
        cash += trade_pnl
        trades += 1
        wins += int(trade_pnl > 0)
        equity_curve.append(cash)

    if not equity_curve:
        return BacktestResult(0.0, 0, 0.0, 0.0)

    curve = pd.Series(equity_curve)
    running_max = curve.cummax()
    drawdown = (curve - running_max).min()
    hit_rate = float(wins / trades) if trades > 0 else 0.0
    return BacktestResult(pnl=float(cash), trades=trades, hit_rate=hit_rate, max_drawdown=float(drawdown))
