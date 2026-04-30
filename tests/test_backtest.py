from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from backtest.engine import BacktestConfig, build_backtest_frame, load_snapshots, run_backtest, run_backtest_from_parquet
from live.inference import LiveForecaster


def _build_snapshot_frame() -> pd.DataFrame:
    start = datetime(2026, 4, 24, 0, 0, tzinfo=timezone.utc)
    probabilities = [0.48, 0.50, 0.52, 0.90, 0.60, 0.25, 0.55]
    rows = []
    for idx, probability in enumerate(probabilities):
        ts = start + timedelta(seconds=idx)
        rows.append(
            {
                "market_id": "MKT-001",
                "ts": ts,
                "yes_bid": probability - 0.01,
                "yes_ask": probability + 0.01,
                "volume": 1000.0,
            }
        )
    return pd.DataFrame(rows)


def _cfg() -> BacktestConfig:
    return BacktestConfig(
        trade_size=100.0,
        fee_bps=0.0,
        slippage_bps=0.0,
        min_history=3,
        settlement_horizon_steps=1,
    )


def test_run_backtest_generates_positive_returns_for_mean_reversion_path() -> None:
    snapshots = _build_snapshot_frame()
    result = run_backtest(snapshots, _cfg())

    assert result.trades >= 1
    assert result.pnl > 0.0
    assert result.hit_rate > 0.0
    assert result.average_edge > 0.0
    assert result.average_realized_edge > 0.0
    assert result.cumulative_return > 0.0
    assert result.sharpe_like >= 0.0
    assert result.max_drawdown <= 0.0
    assert not result.equity_curve.empty
    assert set(result.trades_frame["signal"]) <= {"BUY_YES", "BUY_NO"}


def test_run_backtest_from_parquet_loads_snapshot_file(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "snapshots.parquet"
    snapshots = _build_snapshot_frame()
    snapshots.to_parquet(path, index=False)

    loaded = load_snapshots(path)
    cfg = _cfg()
    result = run_backtest_from_parquet(
        BacktestConfig(
            snapshots_path=str(path),
            trade_size=cfg.trade_size,
            fee_bps=cfg.fee_bps,
            slippage_bps=cfg.slippage_bps,
            min_history=cfg.min_history,
            settlement_horizon_steps=cfg.settlement_horizon_steps,
        )
    )

    assert len(loaded) == len(snapshots)
    assert result.trades > 0


def test_time_shuffle_degrades_backtest_performance() -> None:
    ordered = _build_snapshot_frame()
    shuffled = ordered.copy()
    shuffled["ts"] = list(reversed(shuffled["ts"].tolist()))

    ordered_result = run_backtest(ordered, _cfg())
    shuffled_result = run_backtest(shuffled, _cfg())

    assert shuffled_result.pnl < ordered_result.pnl
    assert shuffled_result.cumulative_return < ordered_result.cumulative_return


def test_past_only_features_use_strictly_prior_values() -> None:
    frame = build_backtest_frame(_build_snapshot_frame(), _cfg())
    row = frame.iloc[4]
    prior = frame.iloc[:4]["p_market"]

    assert row["timestamp"] > frame.iloc[3]["timestamp"]
    assert round(float(row["rolling_mean_p_market"]), 6) == round(float(prior.mean()), 6)
    assert round(float(row["prev_p_market"]), 6) == round(float(prior.iloc[-1]), 6)
    assert round(float(row["prev_deviation"]), 6) == round(float(frame.iloc[3]["deviation"]), 6)
    assert row["prev_ts"] == frame.iloc[3]["timestamp"]


def test_future_markout_uses_strictly_future_price() -> None:
    frame = build_backtest_frame(_build_snapshot_frame(), _cfg())
    row = frame.iloc[3]

    assert round(float(row["future_p_market"]), 6) == round(float(frame.iloc[4]["p_market"]), 6)


def test_disabling_dislocation_does_not_improve_returns(monkeypatch) -> None:
    baseline = run_backtest(_build_snapshot_frame(), _cfg())
    monkeypatch.setattr(LiveForecaster, "GENERAL_DISLOCATION_K", 0.0)
    reduced = run_backtest(_build_snapshot_frame(), _cfg())

    assert reduced.pnl <= baseline.pnl
