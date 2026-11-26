"""Workstream D: Machine-learning detection with Isolation Forest (scikit-learn).

Owner: Luca

Isolation Forest (Liu et al., 2008) builds random trees that split the data on
random features at random values. Unusual points are separated ("isolated") in
fewer splits, so a short average path length = anomalous. It is unsupervised: it
needs no leak labels, which suits BattLeDIM (only 14 leaks in 2018).

Input per time step: the one-sided features max(0, -z_j) for every pressure
sensor (pressure drops) and max(0, mnf_z) (extra night flow). One-sided because
leaks only lower pressure and raise flow; rises (e.g. after a repair) are ignored.
Score = -score_samples, so higher = more anomalous. The z inputs are already
smoothed over 6 h in features.py; smooth_steps can smooth the score further
(default 1 = off, which tested best on top of the feature smoothing).

A supervised classifier was considered and not used: with 14 training leaks and
a "new leak in the last k days" label, it would mostly learn those 14 events.
"""

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from leakdetect.detectors import Detector
from leakdetect.features import pressure_columns


def one_sided(features: pd.DataFrame) -> pd.DataFrame:
    out = np.clip(-features[pressure_columns(features)], 0, None)
    out["mnf_excess"] = np.clip(features["mnf_z"], 0, None)
    return out


class IsolationForestDetector(Detector):
    name = "isolation_forest"

    def __init__(self, n_estimators: int = 200, smooth_steps: int = 1, random_state: int = 0):
        super().__init__()
        self.n_estimators = n_estimators
        self.smooth_steps = smooth_steps
        self.random_state = random_state
        self.model = None

    def fit(self, train_features: pd.DataFrame) -> "IsolationForestDetector":
        self.model = IsolationForest(n_estimators=self.n_estimators, random_state=self.random_state, n_jobs=-1)
        self.model.fit(one_sided(train_features).to_numpy())
        return self

    def score(self, features: pd.DataFrame) -> pd.Series:
        raw = -self.model.score_samples(one_sided(features).to_numpy())
        s = pd.Series(raw, index=features.index, name="score")
        return s.rolling(self.smooth_steps, min_periods=1).mean()

    def params(self) -> dict:
        return {"threshold": float(self.threshold), "n_estimators": self.n_estimators,
                "smooth_steps": self.smooth_steps, "random_state": self.random_state}
