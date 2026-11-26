"""Workstream C: Baseline detector (required comparison point).

Owner: Luca

Minimum night flow (MNF) threshold, the standard first check in water utilities:
between 02:00 and 04:00 almost nobody uses water, so extra water entering the
network at night is mostly leakage. The score is the night-flow z-score against
the previous 14 nights (features.mnf_z); alarm when it exceeds a threshold.

One value per day, so it cannot detect a leak faster than the next night, and it
gives no hint WHERE the leak is (it uses network-level flow only).
"""

import pandas as pd

from leakdetect.detectors import Detector


class ThresholdBaseline(Detector):
    name = "threshold_baseline"

    def score(self, features: pd.DataFrame) -> pd.Series:
        return features["mnf_z"].rename("score")
