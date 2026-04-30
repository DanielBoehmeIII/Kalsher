from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from data.kalshi_client import ActiveMarket
from live.inference import LiveForecaster


REQUIRED_SNAPSHOT_COLUMNS = ["market_id", "ts", "yes_bid", "yes_ask"]


@dataclass(slots=True)
class BacktestConfig:
    snapshots_path: str = "data/snapshots.parquet"
    trade_size: float = 100.0
    fee_bps: float = 20.0
    slippage_bps: float = 10.0
    min_history: int = 3
    settlement_horizon_steps: int = 15
    weak_signal_edge_threshold: float = 0.05
    min_agreeing_signals: int = 2


@dataclass(slots=True)
class BacktestResult:
    pnl: float
    trades: int
    hit_rate: float
    average_edge: float
    average_realized_edge: float
    cumulative_return: float
    sharpe_like: float
    max_drawdown: float
    equity_curve: pd.DataFrame
    trades_frame: pd.DataFrame


def load_snapshots(path: str | Path) -> pd.DataFrame:
    snapshots = pd.read_parquet(path)
    return _normalize_snapshots(snapshots)


def build_backtest_frame(df: pd.DataFrame, cfg: BacktestConfig) -> pd.DataFrame:
    frame = _normalize_snapshots(df)
    frame = _compute_past_only_features(frame, cfg)
    frame = _compute_signals(frame, cfg)
    frame = _compute_future_outcomes(frame, cfg)
    return frame


def run_backtest(df: pd.DataFrame, cfg: BacktestConfig) -> BacktestResult:
    frame = build_backtest_frame(df, cfg)
    qualifying_edge = frame["entry_edge"].abs() >= frame["required_edge_threshold"]
    trade_mask = frame["signal"].isin(["BUY_YES", "BUY_NO"]) & frame["future_p_market"].notna() & qualifying_edge
    trades = frame.loc[trade_mask].copy()
    if trades.empty:
        return _summarize_trades(trades)

    cost = cfg.trade_size * (cfg.fee_bps + cfg.slippage_bps) / 10000.0
    trades["pnl"] = trades["realized_edge"] * cfg.trade_size - cost
    trades["return"] = trades["pnl"] / cfg.trade_size
    trades["predicted_edge"] = trades["predicted_edge"].astype(float)
    return _summarize_trades(trades)


def run_backtest_from_parquet(cfg: BacktestConfig | None = None) -> BacktestResult:
    config = cfg or BacktestConfig()
    snapshots = load_snapshots(config.snapshots_path)
    return run_backtest(snapshots, config)


def summarize_signal_contributions(trades: pd.DataFrame) -> pd.DataFrame:
    if trades.empty:
        return pd.DataFrame(columns=["signal_family", "active_trades", "aligned_trades", "pnl", "hit_rate", "average_realized_edge"])

    component_columns = {
        "momentum": "momentum_component",
        "deviation": "deviation_component",
        "dislocation": "dislocation_component",
        "macro": "macro_component",
        "volatility": "volatility_component",
    }
    rows: list[dict[str, object]] = []
    entry_sign = np.sign(trades["entry_edge"].astype(float))
    for label, column in component_columns.items():
        component = trades[column].astype(float)
        active = component.abs() > 1e-12
        aligned = active & (np.sign(component) == entry_sign)
        active_trades = trades.loc[active]
        aligned_trades = trades.loc[aligned]
        rows.append(
            {
                "signal_family": label,
                "active_trades": int(active.sum()),
                "aligned_trades": int(aligned.sum()),
                "pnl": float(active_trades["pnl"].sum()) if not active_trades.empty else 0.0,
                "hit_rate": float((active_trades["pnl"] > 0.0).mean()) if not active_trades.empty else 0.0,
                "average_realized_edge": float(active_trades["realized_edge"].mean()) if not active_trades.empty else 0.0,
            }
        )
    return pd.DataFrame(rows).sort_values(["pnl", "aligned_trades"], ascending=False).reset_index(drop=True)


def _normalize_snapshots(df: pd.DataFrame) -> pd.DataFrame:
    missing = [column for column in REQUIRED_SNAPSHOT_COLUMNS if column not in df.columns]
    if missing:
        raise ValueError(f"Missing required snapshot columns: {missing}")
    snapshots = df.copy()
    snapshots["timestamp"] = pd.to_datetime(snapshots["ts"], utc=True, errors="coerce")
    snapshots = snapshots.dropna(subset=["market_id", "timestamp", "yes_bid", "yes_ask"])
    snapshots["p_market"] = ((snapshots["yes_bid"] + snapshots["yes_ask"]) / 2.0).clip(lower=0.01, upper=0.99)
    snapshots = snapshots.sort_values(["market_id", "timestamp"]).reset_index(drop=True)
    return snapshots


def _compute_past_only_features(frame: pd.DataFrame, cfg: BacktestConfig) -> pd.DataFrame:
    features = frame.copy()
    grouped = features.groupby("market_id", sort=False)

    features["prior_snapshot_count"] = grouped.cumcount()
    features["prev_p_market"] = grouped["p_market"].shift(1)
    features["rolling_mean_p_market"] = grouped["p_market"].transform(
        lambda series: series.shift(1).expanding(min_periods=cfg.min_history).mean()
    )
    features["rolling_std_p_market"] = grouped["p_market"].transform(
        lambda series: series.shift(1).expanding(min_periods=cfg.min_history).std(ddof=0)
    )
    features["rolling_std_p_market"] = features["rolling_std_p_market"].where(
        features["rolling_std_p_market"] > 0.0
    )
    features["deviation"] = features["p_market"] - features["rolling_mean_p_market"]
    deviation_grouped = features.groupby("market_id", sort=False)
    features["prev_deviation"] = deviation_grouped["deviation"].shift(1)
    features["prev_ts"] = deviation_grouped["timestamp"].shift(1)
    features["dt_seconds"] = (
        (features["timestamp"] - features["prev_ts"]).dt.total_seconds().clip(lower=1.0)
    )
    features["deviation_speed"] = (features["deviation"] - features["prev_deviation"]) / features["dt_seconds"]
    return features


def _compute_signals(frame: pd.DataFrame, cfg: BacktestConfig) -> pd.DataFrame:
    signaled = frame.copy()
    defaults = {
        "title": signaled["market_id"].astype(str),
        "market_type": "binary",
        "status": "open",
        "volume": np.nan,
    }
    for column, default_value in defaults.items():
        if column not in signaled.columns:
            signaled[column] = default_value

    predictions = signaled.apply(_predict_row, axis=1, result_type="expand")
    predictions.index = signaled.index
    for column in predictions.columns:
        signaled[column] = predictions[column]
    signaled = _apply_trade_quality_filters(signaled, cfg=cfg)
    return signaled


def _compute_future_outcomes(frame: pd.DataFrame, cfg: BacktestConfig) -> pd.DataFrame:
    outcomes = frame.copy()
    grouped = outcomes.groupby("market_id", sort=False)
    outcomes["future_p_market"] = grouped["p_market"].shift(-cfg.settlement_horizon_steps)
    buy_yes_edge = outcomes["future_p_market"] - outcomes["p_market"]
    buy_no_edge = outcomes["p_market"] - outcomes["future_p_market"]
    outcomes["realized_edge"] = np.where(
        outcomes["signal"] == "BUY_YES",
        buy_yes_edge,
        np.where(outcomes["signal"] == "BUY_NO", buy_no_edge, np.nan),
    )
    return outcomes


def _predict_row(row: pd.Series) -> dict[str, object]:
    market = ActiveMarket(
        market_id=str(row["market_id"]),
        title=str(row["title"]),
        market_type=str(row["market_type"]),
        status=str(row["status"]),
        yes_bid=float(row["yes_bid"]),
        yes_ask=float(row["yes_ask"]),
        p_market=float(row["p_market"]),
        volume=_safe_float(row.get("volume")),
        previous_p_market=_safe_float(row.get("prev_p_market")),
        rolling_mean_p_market=_safe_float(row.get("rolling_mean_p_market")),
        rolling_std_p_market=_safe_float(row.get("rolling_std_p_market")),
        previous_deviation=_safe_float(row.get("prev_deviation")),
        last_snapshot_ts=_safe_timestamp(row.get("prev_ts")),
        prior_snapshot_count=int(row.get("prior_snapshot_count") or 0),
    )
    output = LiveForecaster.predict(
        market=market,
        macro_signals=None,
        crypto_signals=None,
        macro_status="fail",
        crypto_status="fail",
        as_of=_safe_timestamp(row.get("timestamp")),
    )
    components = LiveForecaster.compute_signal_components(
        asset_class=output.asset_class,
        signal_inputs=output.signal_inputs,
    )
    return {
        "status": output.status,
        "signal": output.signal,
        "predicted_edge": None if output.edge is None else float(output.edge.edge),
        "entry_edge": None if output.edge is None else float(output.edge.edge),
        "signal_adjustment": output.signal_adjustment,
        "deviation": output.signal_inputs.deviation,
        "deviation_speed": output.signal_inputs.deviation_speed,
        "rolling_std": output.signal_inputs.rolling_std,
        "regime_classification": output.signal_inputs.regime_classification,
        "asset_class": output.asset_class,
        "momentum": output.signal_inputs.momentum,
        "momentum_component": components["momentum_component"],
        "deviation_component": components["deviation_component"],
        "dislocation_component": components["dislocation_component"],
        "macro_component": components["macro_component"],
        "volatility_component": components["volatility_component"],
        "confidence": output.confidence,
        "position_size": output.position_size,
        "required_edge_threshold": output.signal_inputs.required_edge,
    }


def _apply_trade_quality_filters(frame: pd.DataFrame, cfg: BacktestConfig) -> pd.DataFrame:
    filtered = frame.copy()
    filtered["entry_edge"] = filtered["entry_edge"].fillna(0.0).astype(float)
    direction = np.sign(filtered["entry_edge"])
    component_columns = [
        "momentum_component",
        "deviation_component",
        "dislocation_component",
        "macro_component",
        "volatility_component",
    ]
    active_components = filtered[component_columns].abs() > 1e-12
    component_sign = np.sign(filtered[component_columns])
    direction_frame = pd.DataFrame(
        {column: direction for column in component_columns},
        index=filtered.index,
    )
    aligned_components = active_components & (component_sign == direction_frame)
    filtered["active_signal_count"] = active_components.sum(axis=1)
    filtered["agreeing_signal_count"] = aligned_components.sum(axis=1)
    fallback_threshold = np.where(
        filtered["agreeing_signal_count"] >= cfg.min_agreeing_signals,
        0.02,
        cfg.weak_signal_edge_threshold,
    )
    filtered["required_edge_threshold"] = filtered["required_edge_threshold"].fillna(
        pd.Series(fallback_threshold, index=filtered.index)
    )
    return filtered


def _summarize_trades(trades: pd.DataFrame) -> BacktestResult:
    if trades.empty:
        empty = pd.DataFrame(
            columns=[
                "timestamp",
                "market_id",
                "signal",
                "p_market",
                "future_p_market",
                "predicted_edge",
                "entry_edge",
                "realized_edge",
                "pnl",
                "return",
                "deviation",
                "rolling_std",
                "deviation_speed",
                "regime_classification",
                "momentum",
                "momentum_component",
                "deviation_component",
                "dislocation_component",
                "macro_component",
                "volatility_component",
                "agreeing_signal_count",
                "required_edge_threshold",
                "cumulative_pnl",
                "cumulative_return",
                "drawdown",
            ]
        )
        return BacktestResult(
            pnl=0.0,
            trades=0,
            hit_rate=0.0,
            average_edge=0.0,
            average_realized_edge=0.0,
            cumulative_return=0.0,
            sharpe_like=0.0,
            max_drawdown=0.0,
            equity_curve=empty[["timestamp", "cumulative_pnl", "cumulative_return", "drawdown"]].copy(),
            trades_frame=empty,
        )

    trades_frame = trades.sort_values(["timestamp", "market_id"]).reset_index(drop=True).copy()
    trades_frame["cumulative_pnl"] = trades_frame["pnl"].cumsum()
    wealth = (1.0 + trades_frame["return"]).cumprod()
    trades_frame["cumulative_return"] = wealth - 1.0
    running_max = wealth.cummax()
    trades_frame["drawdown"] = wealth / running_max - 1.0
    returns = trades_frame["return"]
    volatility = float(returns.std(ddof=0))
    sharpe_like = float(np.sqrt(len(returns)) * returns.mean() / volatility) if volatility > 0.0 else 0.0
    return BacktestResult(
        pnl=float(trades_frame["pnl"].sum()),
        trades=len(trades_frame),
        hit_rate=float((trades_frame["pnl"] > 0.0).mean()),
        average_edge=float(trades_frame["predicted_edge"].abs().mean()),
        average_realized_edge=float(trades_frame["realized_edge"].mean()),
        cumulative_return=float(trades_frame["cumulative_return"].iloc[-1]),
        sharpe_like=sharpe_like,
        max_drawdown=float(trades_frame["drawdown"].min()),
        equity_curve=trades_frame[["timestamp", "cumulative_pnl", "cumulative_return", "drawdown"]].copy(),
        trades_frame=trades_frame,
    )


def _safe_float(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    return float(value)


def _safe_timestamp(value: Any) -> pd.Timestamp | None:
    if value is None or pd.isna(value):
        return None
    return pd.Timestamp(value).to_pydatetime()
