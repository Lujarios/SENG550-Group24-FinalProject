"""Workstream C: Baseline detector (required comparison point).

Owner: TBD

Simple fixed threshold, e.g. alarm when total inflow (or minimum night flow)
exceeds the 2018 leak-free mean + k*std. Everything else is compared against this.
"""


class ThresholdBaseline:
    def fit(self, train_df):
        raise NotImplementedError

    def score(self, test_df):
        raise NotImplementedError
