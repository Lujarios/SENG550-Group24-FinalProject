"""Isolation Forest detector (scikit-learn).

Isolation Forest isolates points with random splits; unusual points get isolated in
fewer splits. It's unsupervised, which matters because 2018 only has 14 leaks.

Inputs are one-sided: pressure drops max(0, -z) per sensor and extra night flow
max(0, mnf_z), since leaks only lower pressure and raise flow. We skipped a
supervised classifier because with 14 training leaks it would just memorize them.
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
