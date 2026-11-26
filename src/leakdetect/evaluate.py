"""Workstream E: Event-level detection metrics.

Owner: Luca

Scoring rules (see docs/ml-notes.md and docs/findings.md):
  1. Alarm timesteps are merged into EPISODES: a new episode starts when the gap
     since the previous alarm timestep is longer than `merge_gap` (24 h).
  2. Each target leak has a DETECTION WINDOW [start_ts, start_ts + window_days]
     (cut at end_ts if the leak is repaired sooner). Primary metric: 7 days.
     window_days=None uses the whole leak lifetime [start_ts, end_ts], like the
     BattLeDIM competition. We report it only as a secondary number: 95% of 2019
     lies inside some leak's lifetime, so even random alarms score ~16/19 with it.
  3. Episodes are processed in time order. An episode DETECTS a leak if it starts
     inside that leak's window and the leak is not yet detected. If several
     undetected leaks qualify, the most recently started one is credited.
  4. Every other episode is a FALSE ALARM, including a second episode for a leak
     that was already detected (an operator would send a crew a second time).
  5. Detection delay = start of the detecting episode - leak start.

To show what is achievable by luck, chance_detections() places the same number
of alarm episodes at random times and scores them with the same rules.
"""

import numpy as np
import pandas as pd

MERGE_GAP = pd.Timedelta(hours=24)
WINDOW_DAYS = 7


def alarm_episodes(is_alarm: pd.Series, merge_gap: pd.Timedelta = MERGE_GAP) -> pd.DataFrame:
    """Group alarm timesteps into episodes (episode_id, start_ts, end_ts, n_alarm_steps)."""
    alarm_ts = is_alarm.index[is_alarm.to_numpy(dtype=bool)]
    if len(alarm_ts) == 0:
        return pd.DataFrame({"episode_id": pd.Series(dtype=int), "start_ts": pd.Series(dtype="datetime64[ns]"),
                             "end_ts": pd.Series(dtype="datetime64[ns]"), "n_alarm_steps": pd.Series(dtype=int)})
    new_episode = alarm_ts.to_series().diff() > merge_gap   # True where a new episode begins
    episode_id = new_episode.cumsum().to_numpy() + 1
    return (
        pd.DataFrame({"ts": alarm_ts, "episode_id": episode_id})
        .groupby("episode_id")["ts"].agg(start_ts="min", end_ts="max", n_alarm_steps="size")
        .reset_index()
    )


def detection_windows(targets: pd.DataFrame, window_days: float | None = WINDOW_DAYS) -> pd.Series:
    """End of each target's detection window (rule 2)."""
    if window_days is None:
        return targets["end_ts"]
    return np.minimum(targets["end_ts"], targets["start_ts"] + pd.Timedelta(days=window_days))


def match_episodes(episodes: pd.DataFrame, targets: pd.DataFrame,
                   window_days: float | None = WINDOW_DAYS) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply rules 2-5. Returns (episodes + leak_id/outcome, targets + detection info)."""
    episodes = episodes.sort_values("start_ts").copy()
    targets = targets.copy()
    targets["window_end"] = detection_windows(targets, window_days)
    targets["detected"] = False
    targets["episode_id"] = np.nan
    targets["detection_ts"] = pd.NaT
    episodes["leak_id"] = np.nan
    episodes["outcome"] = "false_alarm"

    for i, ep in episodes.iterrows():
        in_window = (targets["start_ts"] <= ep.start_ts) & (ep.start_ts <= targets["window_end"])
        candidates = targets[in_window & ~targets["detected"]]
        if len(candidates) > 0:
            j = candidates["start_ts"].idxmax()          # most recently started leak
            targets.loc[j, ["detected", "episode_id", "detection_ts"]] = [True, ep.episode_id, ep.start_ts]
            episodes.loc[i, ["leak_id", "outcome"]] = [targets.loc[j, "leak_id"], "detection"]

    targets["delay_h"] = (targets["detection_ts"] - targets["start_ts"]).dt.total_seconds() / 3600
    return episodes, targets


def event_metrics(episodes: pd.DataFrame, targets: pd.DataFrame, period_start, period_end) -> dict:
    """Summary numbers for one detector run (inputs come from match_episodes)."""
    weeks = (pd.Timestamp(period_end) - pd.Timestamp(period_start)) / pd.Timedelta(weeks=1)
    tp = int((episodes["outcome"] == "detection").sum())
    fp = int((episodes["outcome"] == "false_alarm").sum())
    n_targets = len(targets)
    recall = tp / n_targets if n_targets else np.nan
    precision = tp / (tp + fp) if (tp + fp) else np.nan
    f1 = 2 * precision * recall / (precision + recall) if tp > 0 else 0.0
    detected = targets[targets["detected"]]
    metrics = {
        "leaks_total": n_targets,
        "leaks_detected": tp,
        "recall": recall,
        "precision": precision,
        "f1": f1,
        "episodes": len(episodes),
        "false_alarms": fp,
        "false_alarms_per_week": fp / weeks,
        "mean_delay_h": detected["delay_h"].mean(),
        "median_delay_h": detected["delay_h"].median(),
    }
    for leak_type in ("abrupt", "incipient"):
        of_type = targets[targets["leak_type"] == leak_type]
        metrics[f"detected_{leak_type}"] = f"{int(of_type['detected'].sum())}/{len(of_type)}"
    return metrics


def evaluate_alarms(is_alarm: pd.Series, targets: pd.DataFrame, period_start, period_end,
                    window_days: float | None = WINDOW_DAYS, merge_gap: pd.Timedelta = MERGE_GAP):
    """Episodes -> matching -> metrics. Returns (metrics, episodes, targets)."""
    episodes = alarm_episodes(is_alarm, merge_gap)
    episodes, matched = match_episodes(episodes, targets, window_days)
    return event_metrics(episodes, matched, period_start, period_end), episodes, matched


def save_run(engine, method: str, params: dict, n_sensors: int, freq_minutes: int,
             train_period: str, test_period: str, runtime_s: float, peak_memory_mb: float,
             scores: pd.Series, is_alarm: pd.Series, episodes: pd.DataFrame) -> int:
    """Store one detector run in detection_runs + alarms + alarm_episodes; return run_id."""
    import json
    from sqlalchemy import text
    from leakdetect.ingest import copy_dataframe

    with engine.begin() as conn:
        run_id = conn.execute(text("""
            INSERT INTO detection_runs (method, params, n_sensors, freq_minutes, train_period,
                                        test_period, runtime_s, peak_memory_mb)
            VALUES (:method, CAST(:params AS JSONB), :n_sensors, :freq, :train, :test, :runtime, :mem)
            RETURNING run_id
        """), {"method": method, "params": json.dumps(params), "n_sensors": n_sensors,
               "freq": freq_minutes, "train": train_period, "test": test_period,
               "runtime": runtime_s, "mem": peak_memory_mb}).scalar_one()

    alarms = pd.DataFrame({"run_id": run_id, "ts": scores.index,
                           "score": scores.to_numpy(), "is_alarm": is_alarm.to_numpy()})
    copy_dataframe(engine, alarms, "alarms")
    if len(episodes):
        cols = ["episode_id", "start_ts", "end_ts", "outcome", "leak_id", "top_sensors"]
        ep = episodes[cols].copy()
        ep["leak_id"] = ep["leak_id"].astype("Int64")     # integer with NULLs
        ep.insert(0, "run_id", run_id)
        copy_dataframe(engine, ep, "alarm_episodes")
    return run_id


def chance_detections(n_episodes: int, targets: pd.DataFrame, index: pd.DatetimeIndex,
                      window_days: float | None = WINDOW_DAYS, repeats: int = 200, seed: int = 0) -> float:
    """Expected leaks 'detected' by n_episodes alarms placed at random times in index.

    Each random alarm is one timestep, so each becomes its own episode (unless two
    land within merge_gap of each other, which is rare).
    """
    if n_episodes == 0:
        return 0.0
    rng = np.random.default_rng(seed)
    n = min(n_episodes, len(index))
    detected = []
    for _ in range(repeats):
        is_alarm = pd.Series(False, index=index)
        is_alarm.iloc[rng.choice(len(index), n, replace=False)] = True
        _, matched = match_episodes(alarm_episodes(is_alarm), targets, window_days)
        detected.append(matched["detected"].sum())
    return float(np.mean(detected))
