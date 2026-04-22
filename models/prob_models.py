from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression


@dataclass(slots=True)
class ResolutionModelBundle:
    logistic: LogisticRegression
    gbt: GradientBoostingClassifier
    calibrated: CalibratedClassifierCV


def train_resolution_models(x_train: pd.DataFrame, y_train: pd.Series) -> ResolutionModelBundle:
    logistic = LogisticRegression(max_iter=1000)
    logistic.fit(x_train, y_train)

    gbt = GradientBoostingClassifier(random_state=42)
    gbt.fit(x_train, y_train)

    calibrated = CalibratedClassifierCV(gbt, method="isotonic", cv=3)
    calibrated.fit(x_train, y_train)

    return ResolutionModelBundle(logistic=logistic, gbt=gbt, calibrated=calibrated)
