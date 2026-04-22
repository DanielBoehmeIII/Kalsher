# Kalsher

Production-oriented, research-first platform for probabilistic forecasting and mispricing detection in Kalshi prediction markets.

## What this repository contains

- Phase 1 research design document before full implementation: `docs/research_design.md`
- Modular Python backend with separate pipelines for:
  - Task A: final event resolution probability
  - Task B: short-horizon movement targets
  - Task C: mispricing + uncertainty-aware signals
- FastAPI inference endpoint: `api/main.py`
- Event-driven backtest scaffold: `backtest/engine.py`
- Synthetic dataset generator: `scripts/generate_synthetic_data.py`
- Evaluation and training scripts:
  - `training/pipeline.py`
  - `evaluation/run_evaluation.py`
- Frontend dashboard scaffold (Next.js): `ui/`
- Notebook demo: `notebooks/end_to_end_demo.ipynb`
- Unit tests: `tests/`

## Design principles

1. Strict temporal causality and point-in-time joining.
2. Baseline-first benchmarking against market-implied probability.
3. Separate forecasting from trade decisioning.
4. Calibration and uncertainty are mandatory for probabilities and edge estimation.
5. Research honesty: report if model does not beat market baseline.

## Repository structure

```
/ingestion
/data_models
/features
/models
/training
/evaluation
/backtest
/live
/execution
/api
/ui
/notebooks
/tests
/docs
```

## Local setup

### 1) Create environment

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
```

### 2) Configure environment variables

```bash
cp .env.example .env
```

### 3) Generate synthetic data

```bash
mkdir -p data
python scripts/generate_synthetic_data.py
```

### 4) Run tests

```bash
pytest -q
```

### 5) Run API

```bash
uvicorn api.main:app --reload --port 8000
```

### 6) Run dashboard

```bash
cd ui
npm install
npm run dev
```

## Notes on production hardening

- Replace ingestion stubs with authenticated Kalshi REST/WebSocket clients.
- Store all external connector payloads with both observed and available timestamps.
- Add model registry/versioning, drift checks, and reproducible training snapshots.
- Extend backtest to full order book simulation with partial fills and latency distributions.

## Scientific validation checklist

- Time-aware walk-forward only; no random shuffling.
- Out-of-sample comparisons against strong market baselines.
- Metrics include Brier/logloss/calibration + execution-aware PnL.
- Stratified results by category, liquidity bucket, and time-to-expiry bucket.
