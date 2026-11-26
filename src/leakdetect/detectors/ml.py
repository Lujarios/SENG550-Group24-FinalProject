"""Workstream D: Machine-learning detection (scikit-learn).

Owner: TBD

Candidates: Isolation Forest (unsupervised, trained on leak-free periods) and a
supervised classifier (e.g. Random Forest) trained on 2018 labels, tested on 2019.
Watch for class imbalance and time leakage. Never shuffle across time.
"""


class IsolationForestDetector:
    def fit(self, train_df):
        raise NotImplementedError

    def score(self, test_df):
        raise NotImplementedError
