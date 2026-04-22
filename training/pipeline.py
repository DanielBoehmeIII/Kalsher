from __future__ import annotations

import pandas as pd

from evaluation.metrics import evaluate_probabilistic
from features.feature_builder import FeatureBuilder
from models.baselines import baseline_market_implied
from models.prob_models import train_resolution_models
from training.time_split import TimeSplit, split_by_time


FEATURE_COLUMNS = ["p_mkt", "spread", "book_imbalance", "ret_1", "vol_10", "mom_10", "volume_accel", "mins_to_expiry"]


def run_training(df: pd.DataFrame) -> dict[str, float]:
    fb = FeatureBuilder()
    feat = fb.build(df)

    by_market = feat.groupby("market_id")["p_mkt"].last().reset_index()
    resolution = (by_market["p_mkt"] > 0.5).astype(int)
    feat = feat.merge(by_market.rename(columns={"p_mkt": "terminal_proxy"}), on="market_id", how="left")
    feat["target_resolution"] = resolution.reindex(feat.index % len(resolution)).values

    feat = feat.dropna(subset=FEATURE_COLUMNS + ["target_resolution"])
    split = TimeSplit(train_end=feat["ts"].quantile(0.7), val_end=feat["ts"].quantile(0.85))
    train, _, test = split_by_time(feat, split)

    model = train_resolution_models(train[FEATURE_COLUMNS], train["target_resolution"])
    probs = model.calibrated.predict_proba(test[FEATURE_COLUMNS])[:, 1]
    m = evaluate_probabilistic(test["target_resolution"].to_numpy(), probs)

    b_probs = baseline_market_implied(test)
    b = evaluate_probabilistic(test["target_resolution"].to_numpy(), b_probs.to_numpy())

    return {
        "model_brier": m.brier,
        "baseline_brier": b.brier,
        "model_logloss": m.logloss,
        "baseline_logloss": b.logloss,
    }
