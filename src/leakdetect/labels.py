"""Ground-truth labels derived from `leak_events`.

Owner: TBD

To do:
  * Per-timestamp binary label: 1 if any leak is active (start_ts <= t <= end_ts).
  * Event list for event-level scoring (detected? detection delay?).
"""


def timestep_labels(index, leak_events):
    raise NotImplementedError
