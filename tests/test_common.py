"""Loading, checking and formatting helpers (scripts/results_charts/common.py)."""

import matplotlib.pyplot as plt
import pandas as pd
import pytest

from results_charts import common


def test_missing_file_raises(tmp_path):
    with pytest.raises(common.ResultsError, match="not found"):
        common.load_csv("detection_metrics.csv", tmp_path)


def test_missing_column_is_named_in_the_error(results, edit):
    edit(results, "detection_metrics.csv", lambda df: df.drop(columns="chance_detected"))
    with pytest.raises(common.ResultsError, match="chance_detected"):
        common.load_csv("detection_metrics.csv", results, ["detector", "chance_detected"])


def test_header_only_file_is_rejected(tmp_path):
    (tmp_path / "a.csv").write_text("x,y\n")
    with pytest.raises(common.ResultsError, match="no rows"):
        common.load_csv("a.csv", tmp_path)


def test_valid_file_loads(results):
    assert len(common.load_csv("detection_metrics.csv", results, ["detector"])) == 3


def test_to_numeric_rejects_text_but_keeps_blanks():
    with pytest.raises(common.ResultsError, match="non-numeric"):
        common.to_numeric(pd.DataFrame({"a": ["1", "oops"]}), ["a"], "x.csv")
    out = common.to_numeric(pd.DataFrame({"a": ["1", None]}), ["a"], "x.csv")
    assert out["a"].iloc[0] == 1 and pd.isna(out["a"].iloc[1])


def test_require_values_rejects_blank():
    with pytest.raises(common.ResultsError, match="blank"):
        common.require_values(pd.DataFrame({"a": [1.0, None]}), ["a"], "x.csv")


def test_check_unique_rejects_repeats():
    df = pd.DataFrame({"d": ["a", "a"], "n": [1, 1]})
    with pytest.raises(common.ResultsError, match="more than once"):
        common.check_unique(df, ["d", "n"], "x.csv")
    common.check_unique(df.assign(n=[1, 2]), ["d", "n"], "x.csv")     # different n: fine


def test_order_detectors_known_first_unknown_last():
    df = pd.DataFrame({"detector": ["zzz", "cusum", "threshold_baseline"]})
    assert common.order_detectors(df)["detector"].tolist() == ["threshold_baseline", "cusum", "zzz"]


def test_round_half_up_differs_from_python_on_exact_halves():
    assert f"{26.25:.1f}" == "26.2"                      # Python rounds halves to even
    assert common.round_half_up(26.25, 1) == 26.3
    assert common.round_half_up(0.125, 2) == 0.13
    assert common.round_half_up(2.4, 0) == 2.0


def test_fixed_keeps_trailing_zeros_and_blanks():
    out = common.fixed(pd.Series([0.4, None, 26.25]), 2)
    assert out.iloc[0] == "0.40" and pd.isna(out.iloc[1]) and out.iloc[2] == "26.25"


def test_quick_mode_reads_quick_files_for_experiments_only(tmp_path):
    pd.DataFrame({"m": [1]}).to_csv(tmp_path / "db_ingest_quick.csv", index=False)
    common.set_quick(True)
    assert len(common.load_csv("db_ingest.csv", tmp_path)) == 1
    with pytest.raises(common.ResultsError, match="detection_metrics.csv"):    # detection has no quick version
        common.load_csv("detection_metrics.csv", tmp_path)


def test_quick_mode_marks_saved_figures(tmp_path):
    common.set_quick(True)
    paths = common.save_figure(plt.figure(), tmp_path, "demo", ["png"])
    assert paths[0].name == "demo_quick.png" and paths[0].exists()


def test_normal_mode_keeps_the_plain_name(tmp_path):
    paths = common.save_figure(plt.figure(), tmp_path, "demo", ["png"])
    assert paths[0].name == "demo.png"
