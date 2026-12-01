"""Scalability figures (scripts/results_charts/scalability.py)."""

import pandas as pd
import pytest

from results_charts import common, scalability


@pytest.mark.parametrize("chart", scalability.CHARTS)
def test_each_chart_writes_a_png(chart, results, tmp_path):
    paths = chart(results, tmp_path / "figs", ["png"])
    assert paths[0].exists() and paths[0].stat().st_size > 0


def test_sensor_sweep_flags_the_amr_row_and_keeps_the_values(results):
    df = scalability.load_sensor_sweep(results)
    assert df.loc[df["n_sensors"] == 115, "special"].all()
    assert not df.loc[df["n_sensors"] != 115, "special"].any()
    raw = pd.read_csv(results / "scalability_sensors.csv")
    assert df["pipeline_s"].tolist() == raw["pipeline_s"].tolist()          # nothing altered or reordered


def test_frequency_sweep_goes_coarse_to_fine_and_flags_synthetic(results):
    df = scalability.load_frequency_sweep(results)
    cusum = df[df["detector"] == "cusum"]
    assert cusum["xlabel"].tolist() == ["60 min", "15 min", "1 min"]
    assert cusum["special"].tolist() == [False, False, True]


def test_volume_sweep_goes_small_to_large(results):
    df = scalability.load_volume_sweep(results)
    assert df[df["detector"] == "cusum"]["xlabel"].tolist() == ["1 month", "1 year"]


def test_repeated_configuration_is_rejected(results, edit):
    edit(results, "scalability_volume.csv", lambda df: pd.concat([df, df.iloc[[0]]]))
    with pytest.raises(common.ResultsError, match="more than once"):
        scalability.load_volume_sweep(results)


def test_mixed_sensor_counts_are_rejected(results, edit):
    def change(df):
        df.loc[0, "n_sensors"] = 5
    edit(results, "scalability_frequency.csv", change)
    with pytest.raises(common.ResultsError, match="different sensor counts"):
        scalability.load_frequency_sweep(results)


def test_blank_timing_value_is_rejected(results, edit):
    def change(df):
        df.loc[0, "pipeline_s"] = None
    edit(results, "scalability_volume.csv", change)
    with pytest.raises(common.ResultsError, match="blank"):
        scalability.load_volume_sweep(results)


def test_missing_sweep_column_is_named(results, edit):
    edit(results, "scalability_sensors.csv", lambda df: df.drop(columns="peak_mem_mb"))
    with pytest.raises(common.ResultsError, match="peak_mem_mb"):
        scalability.load_sensor_sweep(results)


def test_latency_stages_are_in_a_fixed_order(results, edit):
    edit(results, "scalability_latency.csv", lambda df: df.iloc[::-1])
    assert scalability.load_latency(results)["stage"].tolist() == ["features_only", "cusum", "isolation_forest"]


def test_latency_rows_must_agree_on_sensor_count(results, edit):
    def change(df):
        df.loc[0, "n_sensors"] = 10
    edit(results, "scalability_latency.csv", change)
    with pytest.raises(common.ResultsError, match="same on every row"):
        scalability.load_latency(results)
