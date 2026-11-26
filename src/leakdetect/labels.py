"""Ground truth derived from the leak events.

Owner: Luca

A per-timestamp "any leak active" label is useless for BattLeDIM: several leaks
are never repaired, so it is 1 almost all the time. We evaluate at EVENT level
instead (see evaluate.py): the targets are the leaks that START inside the
evaluation period. new_leak_label() gives an optional per-timestamp label
("a leak started in the last k days") for diagnostics only.
"""

import pandas as pd
from sqlalchemy import Engine

LEAK_COLUMNS = ["leak_id", "link_id", "start_ts", "end_ts", "peak_ts", "leak_diameter_m", "leak_type"]


def leak_events_from_db(engine: Engine) -> pd.DataFrame:
    sql = f"SELECT {', '.join(LEAK_COLUMNS)} FROM leak_events ORDER BY start_ts"
    return pd.read_sql(sql, engine, parse_dates=["start_ts", "end_ts", "peak_ts"])


def leak_events_from_file() -> pd.DataFrame:
    """Same table straight from dataset_configuration.yaml (no database needed).

    leak_id = position in start-time order, which matches the SERIAL ids the
    ingest assigns (it inserts the leaks sorted by start time).
    """
    from leakdetect.ingest import parse_leaks, read_dataset_config  # ingest imports wntr
    leaks = parse_leaks(read_dataset_config())
    leaks.insert(0, "leak_id", range(1, len(leaks) + 1))
    return leaks[LEAK_COLUMNS]


def target_leaks(leaks: pd.DataFrame, start, end) -> pd.DataFrame:
    """Leaks whose onset lies in [start, end): the events a detector should find.

    For 2019 these are the 19 new leaks; the 4 leaks carried over from 2018 have
    no onset in 2019, so they are not targets.
    """
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    mask = (leaks["start_ts"] >= start) & (leaks["start_ts"] < end)
    return leaks[mask].reset_index(drop=True)


def new_leak_label(index: pd.DatetimeIndex, leaks: pd.DataFrame, k_days: int = 7) -> pd.Series:
    """1 if some leak started within the previous k_days (and is still active)."""
    label = pd.Series(0, index=index, name=f"new_leak_{k_days}d")
    for leak in leaks.itertuples():
        window_end = min(leak.start_ts + pd.Timedelta(days=k_days), leak.end_ts)
        label[(index >= leak.start_ts) & (index <= window_end)] = 1
    return label
