"""Workstream B: Feature engineering for detection.

Owner: TBD

Ideas: per-sensor rolling mean/std, deviation from same time-of-week profile
(demand is weekly-periodic), minimum night flow, pressure differences between
sensor pairs, inflow vs. total metered demand. Consider computing some features in
SQL (window functions) vs. pandas and timing both (a query-optimization result).
"""


def build_features(df):
    raise NotImplementedError
