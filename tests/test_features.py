from __future__ import annotations

from scripts.generate_synthetic_data import make_dataset
from features.feature_builder import FeatureBuilder


def test_feature_builder_generates_targets() -> None:
    df = make_dataset(n_markets=2, steps=120)
    feat = FeatureBuilder().build(df)
    assert "p_mkt" in feat.columns
    assert "target_dir_5m" in feat.columns
    assert feat["p_mkt"].between(0, 1).all()
