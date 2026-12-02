"""PostgreSQL experiment figures (scripts/results_charts/database.py)."""

import pandas as pd
import pytest

from results_charts import common, database


@pytest.mark.parametrize("chart", database.CHARTS)
def test_each_chart_writes_a_png(chart, results, tmp_path):
    paths = chart(results, tmp_path / "figs", ["png"])
    assert paths[0].exists() and paths[0].stat().st_size > 0


def test_index_state_accepts_both_spellings_and_rejects_others():
    assert database.index_state("on") == "on"
    assert database.index_state("off (forced seq scan)") == "off"
    assert database.index_state("off") == "off"
    with pytest.raises(common.ResultsError, match="unexpected"):
        database.index_state("maybe")


def test_queries_are_paired_and_keep_file_order(results):
    wide = database.load_queries(results)
    assert list(wide.index) == ["q1", "q2"]
    assert wide.loc["q1", "on"] == 1.0 and wide.loc["q1", "off"] == 100.0


def test_query_without_an_off_measurement_is_rejected(results, edit):
    edit(results, "db_queries.csv", lambda df: df.iloc[:3])
    with pytest.raises(common.ResultsError, match="both"):
        database.load_queries(results)


def test_repeated_ingest_run_is_rejected(results, edit):
    edit(results, "db_ingest.csv", lambda df: pd.concat([df, df.iloc[[0]]]))
    with pytest.raises(common.ResultsError, match="more than once"):
        database.load_ingest(results)


def test_ingest_chart_handles_a_method_that_was_not_run_at_every_size(results, tmp_path):
    # the fake file has no 'executemany' row at the larger size
    assert database.plot_ingest(results, tmp_path / "figs", ["png"])[0].exists()


def test_storage_needs_both_layouts(results, edit):
    edit(results, "db_storage.csv", lambda df: df.iloc[:1])
    with pytest.raises(common.ResultsError, match="'long' and a 'wide'"):
        database.load_storage(results)


def test_storage_rows_come_back_as_long_then_wide(results, edit):
    edit(results, "db_storage.csv", lambda df: df.iloc[::-1])
    assert list(database.load_storage(results).index) == ["long", "wide"]


def test_sql_vs_pandas_blank_value_is_rejected(results, edit):
    def change(df):
        df.loc[0, "sql_s"] = None
    edit(results, "db_sql_vs_pandas.csv", change)
    with pytest.raises(common.ResultsError, match="blank"):
        database.load_sql_vs_pandas(results)


def test_human_rows():
    assert [database.human_rows(n) for n in (10_000, 100_000, 1_000_000)] == ["10k", "100k", "1M"]
