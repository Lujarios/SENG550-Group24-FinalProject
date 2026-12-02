"""Summary tables for the report, written as CSV and Markdown next to the figures.

Every value is copied or computed from a results CSV; nothing is typed in by hand. Numbers
are shown with a fixed number of decimals chosen per column below, so the tables hold text
ready to paste into the report (use the results CSVs for full precision).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import common
from .common import DETECTOR_NAMES, fixed
from .database import load_ingest, load_queries, load_sql_vs_pandas, load_storage
from .detection import load_metrics
from .scalability import LATENCY_STAGES, load_frequency_sweep, load_latency, load_sensor_sweep, load_volume_sweep


def to_markdown(df: pd.DataFrame) -> str:
    """Render a DataFrame as a GitHub-style Markdown table; blanks are shown as 'n/a'."""
    cells = [[("n/a" if pd.isna(v) else str(v)) for v in row] for row in df.itertuples(index=False)]
    header = "| " + " | ".join(df.columns) + " |"
    divider = "|" + "|".join("---" for _ in df.columns) + "|"
    return "\n".join([header, divider, *("| " + " | ".join(row) + " |" for row in cells)]) + "\n"


def write_table(df: pd.DataFrame, name: str, out_dir: Path) -> list[Path]:
    """Save the table as <name>.csv and <name>.md (quick runs get a _quick suffix)."""
    if common.QUICK:
        name += "_quick"
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path, md_path = out_dir / f"{name}.csv", out_dir / f"{name}.md"
    df.to_csv(csv_path, index=False)
    md_path.write_text(to_markdown(df), encoding="utf-8")
    return [csv_path, md_path]


def readable_names(detectors: pd.Series) -> pd.Series:
    return detectors.map(lambda d: DETECTOR_NAMES.get(d, d))


# --------------------------------------------------------------------------- detection

def detector_comparison(results_dir: Path) -> pd.DataFrame:
    numeric = ["leaks_total", "leaks_detected", "chance_detected", "false_alarms_per_week",
               "precision", "recall", "f1", "median_delay_h"]
    df = load_metrics(results_dir, numeric, ["detected_abrupt", "detected_incipient"])
    return pd.DataFrame({
        "Detector": readable_names(df["detector"]),
        "Leaks detected": [f"{int(d)} / {int(t)}" for d, t in zip(df["leaks_detected"], df["leaks_total"])],
        "Chance level": fixed(df["chance_detected"], 1),
        "False alarms / week": fixed(df["false_alarms_per_week"], 2),
        "Precision": fixed(df["precision"], 2),
        "Recall": fixed(df["recall"], 2),
        "F1": fixed(df["f1"], 2),
        "Median delay (h)": fixed(df["median_delay_h"], 1),
        "Abrupt leaks detected": df["detected_abrupt"],
        "Incipient leaks detected": df["detected_incipient"],
    })


# --------------------------------------------------------------------------- scalability

def scalability_sweeps(results_dir: Path) -> pd.DataFrame:
    """The three sweeps in one table: one row per detector and setting."""
    sweeps = [
        # (sweep name, loaded table, text after the setting label, note for the hollow-point rows)
        ("Sensors", load_sensor_sweep(results_dir), " sensors", "pressure + AMR demand meters"),
        ("Sampling frequency", load_frequency_sweep(results_dir), "", "synthetic: interpolated from 5-min data"),
        ("Data volume", load_volume_sweep(results_dir), "", ""),
    ]
    parts = []
    for name, df, suffix, note in sweeps:
        parts.append(pd.DataFrame({
            "Sweep": name,
            "Setting": df["xlabel"] + suffix,
            "Detector": readable_names(df["detector"]),
            "Pipeline runtime (s)": fixed(df["pipeline_s"], 2),
            "Throughput (million readings/s)": fixed(df["throughput_readings_per_s"] / 1e6, 2),
            "Peak memory (MB)": fixed(df["peak_mem_mb"], 1),
            "Note": df["special"].map({True: note, False: ""}),
        }))
    return pd.concat(parts, ignore_index=True)


def scalability_latency(results_dir: Path) -> pd.DataFrame:
    df = load_latency(results_dir)
    return pd.DataFrame({
        "Stage": df["stage"].map(lambda s: LATENCY_STAGES.get(s, s)),
        "Time per new reading (ms)": fixed(df["per_reading_ms"], 4),
        "Readings per second (max)": fixed(df["max_readings_per_s"], 0),
        "Daily model refit (ms)": fixed(df["daily_refit_ms"], 1),
    })


# --------------------------------------------------------------------------- database

def db_ingest(results_dir: Path) -> pd.DataFrame:
    df = load_ingest(results_dir)
    return pd.DataFrame({
        "Method": df["method"],
        "Rows": df["rows"].astype("int64"),
        "Time (s)": fixed(df["seconds"], 2),
        "Throughput (rows/s)": fixed(df["rows_per_s"], 0),
    })


def db_queries(results_dir: Path) -> pd.DataFrame:
    wide = load_queries(results_dir)
    return pd.DataFrame({
        "Query": wide.index,
        "Indexes on (ms)": fixed(wide["on"], 1).to_numpy(),
        "Indexes off (ms)": fixed(wide["off"], 1).to_numpy(),
        "Slowdown without indexes (x)": fixed(wide["off"] / wide["on"], 0).to_numpy(),
    })


def db_storage(results_dir: Path) -> pd.DataFrame:
    df = load_storage(results_dir)
    return pd.DataFrame({
        "Layout": df.index,
        "Table (MB)": fixed(df["table_mb"], 1).to_numpy(),
        "Indexes (MB)": fixed(df["indexes_mb"], 1).to_numpy(),
        "Total (MB)": fixed(df["total_mb"], 1).to_numpy(),
        "One sensor, one week (ms)": fixed(df["one_sensor_one_week_ms"], 1).to_numpy(),
        "All sensors, one week (ms)": fixed(df["all_sensors_one_week_ms"], 1).to_numpy(),
    })


def db_sql_vs_pandas(results_dir: Path) -> pd.DataFrame:
    df = load_sql_vs_pandas(results_dir)
    return pd.DataFrame({
        "Task": df["task"],
        "Span": df["span"],
        "SQL (s)": fixed(df["sql_s"], 2),
        "pandas load (s)": fixed(df["pandas_load_s"], 2),
        "pandas compute (s)": fixed(df["pandas_compute_s"], 3),
        "pandas total (s)": fixed(df["pandas_total_s"], 2),
    })


# table file name -> function that builds it
TABLES = {
    "detector_comparison": detector_comparison,
    "scalability_sweeps": scalability_sweeps,
    "scalability_latency": scalability_latency,
    "db_ingest": db_ingest,
    "db_queries": db_queries,
    "db_storage": db_storage,
    "db_sql_vs_pandas": db_sql_vs_pandas,
}
