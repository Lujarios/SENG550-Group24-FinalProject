"""Workstream C: Statistical anomaly detection.

Owner: TBD

Candidates: rolling z-score on pressure residuals, EWMA control chart, CUSUM
(good for slowly growing incipient leaks).
"""


class CusumDetector:
    def fit(self, train_df):
        raise NotImplementedError

    def score(self, test_df):
        raise NotImplementedError
