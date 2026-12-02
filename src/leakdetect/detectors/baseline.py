"""Baseline: minimum night flow (MNF) threshold.

Between 02:00 and 04:00 almost nobody uses water, so extra inflow at night is mostly
leakage. Alarm when the night-flow z-score passes the threshold. It's the standard
first check at water utilities, but it only updates once a day and can't say where
the leak is.
"""

import pandas as pd

from leakdetect.detectors import Detector


class ThresholdBaseline(Detector):
    name = "threshold_baseline"

    def score(self, features: pd.DataFrame) -> pd.Series:
        return features["mnf_z"].rename("score")
