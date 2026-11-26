"""Leak detectors with one shared interface, so evaluation treats them all the same.

Owner: Luca

    det.fit(train_features)      learn anything the method needs from 2018
    det.score(features)          pd.Series of anomaly scores (higher = more leak-like)
    det.predict(features)        pd.Series of booleans: score > det.threshold

`features` is the frame from leakdetect.features.build_features (columns z_<sensor>
for pressure residual z-scores, mnf_z for the night-flow z-score).

The alarm threshold is the only hyperparameter tuned, by calibrate_threshold():
it tries candidate thresholds on the TRAINING year (2018) and keeps the one with
the best event-level F1 there. 2019 is never looked at before the final test.
"""

import numpy as np
import pandas as pd

from leakdetect.evaluate import evaluate_alarms


class Detector:
    name = "detector"
    # True when the score itself depends on the threshold (CUSUM resets at it).
    threshold_in_score = False

    def __init__(self):
        self.threshold = np.inf

    def fit(self, train_features: pd.DataFrame) -> "Detector":
        return self

    def score(self, features: pd.DataFrame) -> pd.Series:
        raise NotImplementedError

    def predict(self, features: pd.DataFrame, scores: pd.Series | None = None) -> pd.Series:
        if scores is None:
            scores = self.score(features)
        return (scores > self.threshold).rename("is_alarm")

    def params(self) -> dict:
        """Settings stored with each run in detection_runs.params."""
        return {"threshold": float(self.threshold)}

    def candidate_thresholds(self, train_scores: pd.Series, n: int = 40) -> np.ndarray:
        """Thresholds to try during calibration: upper quantiles of the training
        scores (90% ... 99.99%), log-spaced in (1 - q) so there are more candidates
        near the extreme tail."""
        tail = np.logspace(np.log10(0.1), np.log10(0.0001), n)
        return np.unique(np.quantile(train_scores.dropna(), 1 - tail))


def calibrate_threshold(detector: Detector, train_features: pd.DataFrame, train_targets: pd.DataFrame,
                        period_start, period_end) -> pd.DataFrame:
    """Pick the threshold with the best 2018 event F1 (ties: fewer false alarms).

    Returns the full search table (one row per candidate) for the report.
    """
    rows = []
    base_scores = detector.score(train_features)
    for th in detector.candidate_thresholds(base_scores):
        detector.threshold = th
        scores = detector.score(train_features) if detector.threshold_in_score else base_scores
        metrics, _, _ = evaluate_alarms(detector.predict(train_features, scores),
                                        train_targets, period_start, period_end)
        rows.append({"threshold": th, **metrics})
    table = pd.DataFrame(rows)
    best = table.sort_values(["f1", "false_alarms"], ascending=[False, True]).iloc[0]
    detector.threshold = float(best["threshold"])
    return table
