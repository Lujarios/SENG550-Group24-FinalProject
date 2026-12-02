"""Shared detector interface and threshold calibration.

Every detector has fit(train), score(features) (higher = more leak-like) and
predict(features), so evaluation treats them all the same way.

The alarm threshold is the only tuned parameter. calibrate_threshold() picks the
most sensitive threshold that keeps 2018 under FA_BUDGET_PER_WEEK = 0.25 false
alarms per week (about one wasted crew call-out a month). We tried "best F1 on
2018" first, but with only 13 usable leaks it was unstable; a false-alarm budget
is steadier and is how a utility would think about it. 2019 is only used for testing.
"""

import numpy as np
import pandas as pd

from leakdetect.evaluate import evaluate_alarms

FA_BUDGET_PER_WEEK = 0.25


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
                        period_start, period_end, fa_budget: float = FA_BUDGET_PER_WEEK) -> pd.DataFrame:
    """Set detector.threshold to the lowest candidate reached by lowering it from the
    top while 2018 false alarms/week stay <= fa_budget (if even the highest breaks
    the budget, the highest candidate).

    Returns the full search table (one row per candidate threshold, with its 2018
    metrics), saved to results/ so the trade-off can be plotted.
    """
    rows = []
    base_scores = detector.score(train_features)
    for th in detector.candidate_thresholds(base_scores):
        detector.threshold = th
        scores = detector.score(train_features) if detector.threshold_in_score else base_scores
        metrics, _, _ = evaluate_alarms(detector.predict(train_features, scores),
                                        train_targets, period_start, period_end)
        rows.append({"threshold": th, **metrics})
    # Walk DOWN from the highest threshold and stop just before the budget is broken.
    # (Simply taking the lowest threshold within budget is unsafe: a very low
    # threshold can merge alarms into a few huge episodes and look like few false alarms.)
    table = pd.DataFrame(rows).sort_values("threshold", ascending=False).reset_index(drop=True)
    chosen = table["threshold"].iloc[0]
    for row in table.itertuples():
        if row.false_alarms_per_week > fa_budget:
            break
        chosen = row.threshold
    detector.threshold = float(chosen)
    table["chosen"] = table["threshold"] == chosen
    return table
