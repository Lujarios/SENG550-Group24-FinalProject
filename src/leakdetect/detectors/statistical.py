"""CUSUM detector on the pressure residuals.

CUSUM adds up small deviations over time, so a small but steady pressure drop
(a slow leak) eventually trips it even if no single reading looks odd.

For each sensor:  S(t) = max(0, S(t-1) + max(0, -z(t)) - k)
The network score is the max over sensors; when it passes h we alarm and reset.
k is the allowance: drops smaller than k per step are treated as noise.
"""

import numpy as np
import pandas as pd

from leakdetect.detectors import Detector
from leakdetect.features import pressure_columns


class CusumDetector(Detector):
    name = "cusum"
    threshold_in_score = True   # the reset happens at the threshold

    def __init__(self, k: float = 2.0):
        super().__init__()
        self.k = k
        self.last_sensor_scores = None   # per-sensor S_j, kept for inspection

    def score(self, features: pd.DataFrame) -> pd.Series:
        deficit = np.clip(-features[pressure_columns(features)].to_numpy(), 0, None)
        h = self.threshold
        S = np.zeros(deficit.shape[1])
        network_score = np.empty(len(deficit))
        per_sensor = np.empty(deficit.shape)
        for t in range(len(deficit)):
            S = np.maximum(0.0, S + deficit[t] - self.k)
            per_sensor[t] = S
            network_score[t] = S.max()
            if network_score[t] > h:
                S = np.zeros_like(S)       # restart after an alarm
        self.last_sensor_scores = pd.DataFrame(per_sensor, index=features.index,
                                               columns=pressure_columns(features))
        return pd.Series(network_score, index=features.index, name="score")

    def params(self) -> dict:
        return {"threshold": float(self.threshold), "k": self.k}

    def candidate_thresholds(self, train_scores: pd.Series, n: int = 40) -> np.ndarray:
        """Fixed log-spaced grid of h values. Quantiles of the training scores
        don't work here: those scores are computed before a threshold exists,
        so S never resets and keeps growing."""
        return np.geomspace(2, 2000, n)
