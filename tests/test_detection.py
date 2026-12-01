"""Detector comparison figures (scripts/results_charts/detection.py)."""

import pytest

from results_charts import common, detection


@pytest.mark.parametrize("chart", detection.CHARTS)
def test_each_chart_writes_a_png(chart, results, tmp_path):
    paths = chart(results, tmp_path / "figs", ["png"])
    assert paths[0].exists() and paths[0].stat().st_size > 0


def test_pdf_format_is_supported(results, tmp_path):
    paths = detection.plot_detector_comparison(results, tmp_path / "figs", ["png", "pdf"])
    assert [p.suffix for p in paths] == [".png", ".pdf"]


def test_same_detector_twice_is_rejected(results, edit):
    edit(results, "detection_metrics.csv", lambda df: df.assign(detector="cusum"))
    with pytest.raises(common.ResultsError, match="more than once"):
        detection.load_metrics(results, ["leaks_detected"])


def test_different_leak_totals_are_rejected(results, edit):
    def change(df):
        df.loc[0, "leaks_total"] = 12
    edit(results, "detection_metrics.csv", change)
    with pytest.raises(common.ResultsError, match="different numbers of leaks"):
        detection.plot_detector_comparison(results, results / "figs", ["png"])


def test_more_detected_than_total_is_rejected(results, edit):
    def change(df):
        df.loc[0, "leaks_detected"] = 11
    edit(results, "detection_metrics.csv", change)
    with pytest.raises(common.ResultsError, match="larger than"):
        detection.plot_detector_comparison(results, results / "figs", ["png"])


def test_blank_chance_value_is_rejected(results, edit):
    def change(df):
        df.loc[1, "chance_detected"] = None
    edit(results, "detection_metrics.csv", change)
    with pytest.raises(common.ResultsError, match="blank"):
        detection.plot_detector_comparison(results, results / "figs", ["png"])


def test_missing_false_alarm_column_is_named(results, edit):
    edit(results, "detection_metrics.csv", lambda df: df.drop(columns="false_alarms_per_week"))
    with pytest.raises(common.ResultsError, match="false_alarms_per_week"):
        detection.plot_false_alarms(results, results / "figs", ["png"])


def test_comparison_chart_does_not_need_the_other_charts_columns(results, edit):
    edit(results, "detection_metrics.csv", lambda df: df[["detector", "leaks_total", "leaks_detected", "chance_detected"]])
    assert detection.plot_detector_comparison(results, results / "figs", ["png"])[0].exists()


def test_delay_chart_copes_with_a_detector_that_detected_nothing(results, edit):
    def change(df):
        df.loc[0, ["leaks_detected", "median_delay_h", "mean_delay_h"]] = [0, None, None]
    edit(results, "detection_metrics.csv", change)
    assert detection.plot_detection_delay(results, results / "figs", ["png"])[0].exists()
