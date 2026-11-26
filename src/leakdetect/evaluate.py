"""Workstream E: Detection metrics.

Owner: TBD

Time-step metrics: precision, recall, F1, false-alarm rate (FP / negatives).
Event metrics: leaks detected / total, mean detection delay, false alarms per week.
Write each run to `detection_runs` / `alarms` so results are reproducible.
"""


def timestep_metrics(y_true, y_pred) -> dict:
    raise NotImplementedError


def event_metrics(alarms, leak_events) -> dict:
    raise NotImplementedError
