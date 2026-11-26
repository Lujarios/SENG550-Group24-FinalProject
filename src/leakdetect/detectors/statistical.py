"""Workstream C: Statistical anomaly detection with CUSUM.

Owner: Luca

CUSUM (cumulative sum control chart, Page 1954) adds up small deviations over
time, so a small but persistent pressure drop (an incipient leak) eventually
crosses the threshold even if no single reading looks unusual.

Per pressure sensor j, at every time step t:
    deficit_j(t) = max(0, -z_j(t))                  only pressure DROPS count
    S_j(t)       = max(0, S_j(t-1) + deficit_j(t) - k)
Network score = max_j S_j(t). When it exceeds the threshold h an alarm is raised
and all S_j are reset to 0 (standard CUSUM restart). Because the features use a
rolling reference, the deficit returns to ~0 once the leak is "normal", so the
alarms stop by themselves after about two weeks.

k is the allowance: deficits below k per step are treated as noise. With
residual z-scores, k = 2 means we look for drops of roughly 4 standard
deviations (k is classically half the shift to detect).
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
