# Kalshi Forecasting & Mispricing System: Research Design (Phase 1)

## 1) Problem Formulation

We separate three distinct predictive tasks:

1. **Task A: Event-resolution forecasting**  
   Estimate \(P(Y=1 \mid \mathcal{I}_t)\), where \(Y\) is final YES resolution for a contract and \(\mathcal{I}_t\) is information available at prediction time \(t\).
2. **Task B: Short-horizon price dynamics**  
   Estimate directional and magnitude movement of market-implied probability over horizons \(h\in\{5,15,60\}\) minutes.
3. **Task C: Mispricing and tradeability**  
   Compute \(\text{edge}_t = P_{model,t} - P_{market,t}\) with uncertainty, then map to execution-aware signals after cost/friction constraints.

These tasks are evaluated separately and never conflated.

## 2) Target Definitions

### Task A targets
- Binary label per market at resolution: `y_resolution ∈ {0,1}`.
- Optional auxiliary: terminal payoff-adjusted return for strategy analysis.

### Task B targets
For each horizon \(h\):
- `y_dir_h = 1{p_{t+h} - p_t > 0}`.
- `y_ret_h = p_{t+h} - p_t` (or logit-return for bounded probabilities).
- `y_up_prob_h` learned probability of upward move.

### Task C targets / decision variables
- `p_model` from Task A/B-calibrated estimators.
- `p_market` from mid-price or microprice.
- `edge = p_model - p_market`.
- `edge_z = edge / sigma_edge` where `sigma_edge` from bootstrap/ensemble dispersion.
- Trade only when edge exceeds threshold after costs and liquidity constraints.

## 3) Leakage Analysis

### Key leakage risks
- **Lookahead bias**: feature windows accidentally include post-`t` observations.
- **Survivorship bias**: retaining only resolved/active liquid markets.
- **Market-price target leakage**: using future price-derived features in Task A.
- **Timestamp misalignment**: external sources timestamped by publish time vs effective time.
- **Resolution leakage**: features generated too close to settlement with hidden outcomes.
- **Cross-sectional leakage**: using labels from linked markets resolving simultaneously.

### Controls
- Point-in-time joins (`as_of <= t`) with max staleness checks.
- Immutable raw append-only tables; reproducible feature snapshots.
- Training splits by contract listing date and prediction timestamp.
- Explicit feature lineage with allowed lag map.
- Audit tests ensuring no feature timestamp exceeds label timestamp.

## 4) Time-aware Validation Plan

- **Walk-forward validation** with rolling origin.
- Split dimensions:
  - train: `[T0, T1)`
  - validation: `[T1, T2)`
  - test: `[T2, T3)`
- Refit schedule configurable (daily/weekly).
- Purge/embargo window around split boundaries to prevent overlap leakage for horizon labels.
- Report aggregate and per-period stability.

## 5) Baseline Definitions

Mandatory baselines:
1. Current market-implied probability (`p_mkt_t`).
2. Time-weighted rolling average implied probability.
3. Last traded price persistence.
4. Naive no-change directional model for Task B.
5. Category heuristic:
   - weather: latest NOAA forecast mapped to threshold probability,
   - macro: consensus surprise sign heuristic,
   - news: sentiment-only logistic baseline.

Success criterion: model must beat baseline out-of-sample on proper scoring rules and execution-aware PnL.

## 6) System Architecture (diagram)

```mermaid
flowchart LR
  A[Kalshi WS/Poll Ingestion] --> R[(Raw Store: Postgres/Parquet)]
  B[External Connectors\nNOAA/FRED/RSS/Polls] --> R
  R --> C[Point-in-Time Feature Builder]
  C --> D[(Feature Store)]
  D --> E[Task A/B Trainers]
  E --> F[Calibration + Uncertainty]
  F --> G[(Model Registry)]
  G --> H[Live Inference Service]
  C --> H
  H --> I[Mispricing & Signal Engine]
  I --> J[Backtest/Execution Simulator]
  I --> K[API]
  J --> L[(Backtest Results)]
  H --> M[(Predictions Store)]
  K --> N[Next.js Dashboard]
```

## 7) Implementation Roadmap

1. Foundation: schemas, configs, logging, data contracts.
2. Ingestion: Kalshi + external connectors with PIT timestamps.
3. Feature pipeline with leakage guards and category adapters.
4. Baseline models and benchmark harness.
5. Task A/B model training + calibration.
6. Mispricing detector + uncertainty gating.
7. Event-driven backtester with friction model.
8. Live inference loop + API endpoints.
9. Dashboard and audit trail views.
10. CI tests: unit + temporal integrity tests.

## 8) Known Research Risks and Mitigations

- **Low-liquidity overfit**: bucketed evaluation + min-liquidity filters.
- **Regime shifts**: rolling retrain and decay weighting.
- **Class imbalance**: stratified-by-time weighting, proper scoring focus.
- **External data revisions**: store vintages and release timestamps.
- **Execution optimism**: conservative slippage and partial-fill assumptions.
