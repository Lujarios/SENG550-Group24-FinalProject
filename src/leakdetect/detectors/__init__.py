"""Leak detectors. Every detector exposes fit(train_df) and score(test_df) -> pd.Series
of anomaly scores indexed by timestamp, so evaluation code treats them all the same."""
