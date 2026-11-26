"""Workstream B: Cleaning / data quality (Veracity).

Owner: TBD

To do:
  * Report missing values, duplicate timestamps, gaps and flat-lined sensors per sensor.
  * Decide and document a handling policy (interpolate short gaps, flag long gaps).
  * Resample to a coarser frequency (e.g. 15/30/60 min). Needed for the
    measurement-frequency scalability sweep.
"""


def quality_report(df):
    raise NotImplementedError


def resample(df, freq_minutes: int):
    raise NotImplementedError
