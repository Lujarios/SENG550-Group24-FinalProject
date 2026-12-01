"""Report tables (scripts/results_charts/tables.py)."""

import pandas as pd
import pytest

from results_charts import common, tables


@pytest.mark.parametrize("name", list(tables.TABLES))
def test_each_table_writes_csv_and_markdown(name, results, tmp_path):
    csv_path, md_path = tables.write_table(tables.TABLES[name](results), name, tmp_path / "t")
    assert csv_path.exists() and md_path.exists()
    assert md_path.read_text(encoding="utf-8").startswith("| ")


def test_detector_table_values_come_from_the_csv(results):
    table = tables.detector_comparison(results).set_index("Detector")
    assert table.loc["CUSUM", "Leaks detected"] == "8 / 10"
    assert table.loc["CUSUM", "Chance level"] == "4.5"
    assert table.loc["Night-flow baseline", "False alarms / week"] == "0.20"      # trailing zero kept
    assert table.loc["Night-flow baseline", "Abrupt leaks detected"] == "3/4"


def test_detector_table_rounds_halves_up(results):
    table = tables.detector_comparison(results).set_index("Detector")
    assert table.loc["Isolation Forest", "Median delay (h)"] == "26.3"            # 26.25 in the CSV


def test_table_follows_the_csv_not_fixed_text(results, edit):
    def change(df):
        df.loc[df["detector"] == "cusum", "leaks_detected"] = 9
    edit(results, "detection_metrics.csv", change)
    assert tables.detector_comparison(results).set_index("Detector").loc["CUSUM", "Leaks detected"] == "9 / 10"


def test_query_table_has_the_slowdown_factor(results):
    table = tables.db_queries(results).set_index("Query")
    assert table.loc["q1", "Slowdown without indexes (x)"] == "100"
    assert table.loc["q2", "Slowdown without indexes (x)"] == "10"


def test_scalability_table_marks_the_special_rows(results):
    table = tables.scalability_sweeps(results)
    assert set(table["Sweep"]) == {"Sensors", "Sampling frequency", "Data volume"}
    amr = table[table["Setting"] == "115 sensors"]
    assert (amr["Note"] == "pressure + AMR demand meters").all()
    assert (table[table["Setting"] == "5 sensors"]["Note"] == "").all()


def test_markdown_shows_blanks_as_n_a():
    md = tables.to_markdown(pd.DataFrame({"a": ["x", pd.NA], "b": [1, 2]}))
    assert md.splitlines() == ["| a | b |", "|---|---|", "| x | 1 |", "| n/a | 2 |"]


def test_quick_tables_get_a_quick_suffix(tmp_path):
    common.set_quick(True)
    paths = tables.write_table(pd.DataFrame({"a": [1]}), "demo", tmp_path)
    assert [p.name for p in paths] == ["demo_quick.csv", "demo_quick.md"]
