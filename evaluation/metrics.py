from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score


@dataclass(slots=True)
class ProbMetrics:
    brier: float
    logloss: float
    auc: float | None


def evaluate_probabilistic(y_true: np.ndarray, y_prob: np.ndarray) -> ProbMetrics:
    auc = None
    if len(np.unique(y_true)) > 1:
        auc = float(roc_auc_score(y_true, y_prob))
    return ProbMetrics(
        brier=float(brier_score_loss(y_true, y_prob)),
        logloss=float(log_loss(y_true, y_prob, labels=[0, 1])),
        auc=auc,
    )
