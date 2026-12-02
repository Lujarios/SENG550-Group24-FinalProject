"""Check what the charts and tables are built from against the real CSVs in results/.

Skipped when results/ is not on this machine. These tests do not use made-up data; they
re-read the CSVs independently of the plotting code and compare.
"""

import pandas as pd
import pytest

from results_charts import common, database, detection, scalability, tables

REAL = common.RESULTS_DIR
needs_results = pytest.mark.skipif(not (REAL / "detection_metrics.csv").exists(),
                                   reason="results/ is not available")


@needs_results
def test_detector_table_matches_detection_metrics():
    raw = pd.read_csv(REAL / "detection_metrics.csv").set_index("detector")
    table = tables.detector_comparison(REAL).set_index("Detector")
    for key, name in common.DETECTOR_NAMES.items():
        assert table.loc[name, "Leaks detected"] == f"{raw.loc[key, 'leaks_detected']} / {raw.loc[key, 'leaks_total']}"
        assert float(table.loc[name, "Chance level"]) == pytest.approx(raw.loc[key, "chance_detected"], abs=0.05)
        assert float(table.loc[name, "False alarms / week"]) == pytest.approx(raw.loc[key, "false_alarms_per_week"], abs=0.005)


@needs_results
def test_detection_loader_values_equal_the_csv():
    cols = ["leaks_detected", "chance_detected", "false_alarms_per_week", "median_delay_h"]
    loaded = detection.load_metrics(REAL, cols).set_index("detector")[cols]
    raw = pd.read_csv(REAL / "detection_metrics.csv").set_index("detector")[cols]
    pd.testing.assert_frame_equal(loaded.sort_index(), raw.sort_index())


@needs_results
@pytest.mark.parametrize("file, loader, keys", [
    ("scalability_sensors.csv", scalability.load_sensor_sweep, ["detector", "n_sensors", "sensor_set"]),
    ("scalability_frequency.csv", scalability.load_frequency_sweep, ["detector", "freq_minutes"]),
    ("scalability_volume.csv", scalability.load_volume_sweep, ["detector", "volume"]),
])
def test_sweep_loaders_keep_every_row_and_value(file, loader, keys):
    raw = pd.read_csv(REAL / file)
    loaded = loader(REAL)
    merged = raw.merge(loaded, on=keys, suffixes=("_raw", "_plotted"))
    assert len(raw) == len(loaded) == len(merged)
    for col in ("pipeline_s", "peak_mem_mb", "throughput_readings_per_s"):
        assert (merged[f"{col}_raw"] == merged[f"{col}_plotted"]).all()


@needs_results
def test_query_pairs_match_the_csv():
    raw = pd.read_csv(REAL / "db_queries.csv")
    wide = database.load_queries(REAL)
    for query, row in wide.iterrows():
        mask = raw["query"] == query
        assert row["on"] == raw[mask & (raw["indexes"] == "on")]["median_ms"].iloc[0]
        assert row["off"] == raw[mask & raw["indexes"].str.startswith("off")]["median_ms"].iloc[0]


@needs_results
def test_storage_values_match_the_csv():
    raw = pd.read_csv(REAL / "db_storage.csv").set_index("layout")
    loaded = database.load_storage(REAL)
    for layout in ("long", "wide"):
        assert loaded.loc[layout, "total_mb"] == raw.loc[layout, "total_mb"]
