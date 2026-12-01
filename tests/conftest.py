"""Test setup: make scripts/ importable and provide a folder of small, made-up result CSVs.

The numbers in the fake files are invented for testing and are not results.
"""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from results_charts import common  # noqa: E402


@pytest.fixture(autouse=True)
def normal_mode():
    """Every test starts (and ends) outside quick mode."""
    common.set_quick(False)
    yield
    common.set_quick(False)


def sweep_rows(settings: list[dict], n_sensors: int = 33) -> pd.DataFrame:
    """Two detectors x the given settings; rows and timings grow with the setting's position."""
    rows = []
    for det in ("cusum", "isolation_forest"):
        for i, extra in enumerate(settings):
            rows.append({"detector": det, "n_sensors": n_sensors, "rows": 1000 * 4 ** i,
                         "readings": 33000 * 4 ** i, "pipeline_s": 1.0 + i,
                         "throughput_readings_per_s": 1e5 * (i + 1), "peak_mem_mb": 5.0 + i, **extra})
    return pd.DataFrame(rows)


def write_fake_results(folder: Path) -> None:
    pd.DataFrame([
        {"run_id": 1, "detector": "threshold_baseline", "leaks_total": 10, "leaks_detected": 5, "chance_detected": 3.0,
         "false_alarms": 10, "false_alarms_per_week": 0.2, "precision": 0.33, "recall": 0.5, "f1": 0.4,
         "median_delay_h": 10.0, "mean_delay_h": 20.0, "detected_abrupt": "3/4", "detected_incipient": "2/6"},
        {"run_id": 2, "detector": "cusum", "leaks_total": 10, "leaks_detected": 8, "chance_detected": 4.5,
         "false_alarms": 20, "false_alarms_per_week": 0.4, "precision": 0.28, "recall": 0.8, "f1": 0.41,
         "median_delay_h": 5.0, "mean_delay_h": 12.0, "detected_abrupt": "4/4", "detected_incipient": "4/6"},
        {"run_id": 3, "detector": "isolation_forest", "leaks_total": 10, "leaks_detected": 7, "chance_detected": 3.5,
         "false_alarms": 15, "false_alarms_per_week": 0.3, "precision": 0.31, "recall": 0.7, "f1": 0.43,
         "median_delay_h": 26.25, "mean_delay_h": 30.0, "detected_abrupt": "3/4", "detected_incipient": "4/6"},
    ]).to_csv(folder / "detection_metrics.csv", index=False)

    sensors = sweep_rows([{"sensor_set": "pressure"}] * 3 + [{"sensor_set": "pressure+amr"}])
    sensors["n_sensors"] = sensors.groupby("detector").cumcount().map({0: 5, 1: 10, 2: 33, 3: 115})
    sensors.to_csv(folder / "scalability_sensors.csv", index=False)
    sweep_rows([{"freq_minutes": f, "synthetic": f == 1} for f in (60, 15, 1)]).to_csv(
        folder / "scalability_frequency.csv", index=False)
    sweep_rows([{"volume": v} for v in ("1 month", "1 year")]).to_csv(folder / "scalability_volume.csv", index=False)
    pd.DataFrame([
        {"stage": "features_only", "n_sensors": 33, "per_reading_ms": 0.01, "max_readings_per_s": 100000.0, "daily_refit_ms": 5.0},
        {"stage": "cusum", "n_sensors": 33, "per_reading_ms": 0.02, "max_readings_per_s": 50000.0, "daily_refit_ms": 5.0},
        {"stage": "isolation_forest", "n_sensors": 33, "per_reading_ms": 8.0, "max_readings_per_s": 125.0, "daily_refit_ms": 5.0},
    ]).to_csv(folder / "scalability_latency.csv", index=False)

    pd.DataFrame([
        {"method": "COPY", "rows": 100, "seconds": 1.0, "rows_per_s": 100.0},
        {"method": "to_sql (executemany)", "rows": 100, "seconds": 2.0, "rows_per_s": 50.0},
        {"method": "COPY", "rows": 1000, "seconds": 5.0, "rows_per_s": 200.0},     # executemany not run at 1000
    ]).to_csv(folder / "db_ingest.csv", index=False)
    pd.DataFrame([
        {"query": "q1", "indexes": "on", "median_ms": 1.0},
        {"query": "q1", "indexes": "off (forced seq scan)", "median_ms": 100.0},
        {"query": "q2", "indexes": "on", "median_ms": 5.0},
        {"query": "q2", "indexes": "off (forced seq scan)", "median_ms": 50.0},
    ]).to_csv(folder / "db_queries.csv", index=False)
    pd.DataFrame([
        {"layout": "long", "table_mb": 90.0, "indexes_mb": 10.0, "total_mb": 100.0,
         "one_sensor_one_week_ms": 2.0, "all_sensors_one_week_ms": 20.0},
        {"layout": "wide", "table_mb": 9.0, "indexes_mb": 1.0, "total_mb": 10.0,
         "one_sensor_one_week_ms": 1.0, "all_sensors_one_week_ms": 4.0},
    ]).to_csv(folder / "db_storage.csv", index=False)
    pd.DataFrame([
        {"task": "task a", "span": "1 month", "sql_s": 1.0, "pandas_load_s": 0.5, "pandas_compute_s": 0.1, "pandas_total_s": 0.6},
        {"task": "task a", "span": "1 year", "sql_s": 10.0, "pandas_load_s": 5.0, "pandas_compute_s": 1.0, "pandas_total_s": 6.0},
    ]).to_csv(folder / "db_sql_vs_pandas.csv", index=False)


@pytest.fixture
def results(tmp_path) -> Path:
    """A folder holding all nine fake result files."""
    folder = tmp_path / "results"
    folder.mkdir()
    write_fake_results(folder)
    return folder


@pytest.fixture
def edit():
    """edit(folder, 'file.csv', fn): read the CSV, let fn change the DataFrame, write it back."""
    def apply(folder: Path, name: str, change) -> None:
        df = pd.read_csv(folder / name)
        changed = change(df)
        (df if changed is None else changed).to_csv(folder / name, index=False)
    return apply
