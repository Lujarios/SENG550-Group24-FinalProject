"""The command-line runner (scripts/plot_results.py)."""

import plot_results


def run(results, tmp_path, *extra):
    return plot_results.main(["--results-dir", str(results), "--figures-dir", str(tmp_path / "figs"),
                              "--tables-dir", str(tmp_path / "tables"), *extra])


def test_full_run_makes_every_figure_and_table(results, tmp_path):
    assert run(results, tmp_path) == 0
    assert len(list((tmp_path / "figs").glob("*.png"))) == 11
    assert len(list((tmp_path / "tables").glob("*.md"))) == 7


def test_only_limits_the_output(results, tmp_path):
    assert run(results, tmp_path, "--only", "detection") == 0
    assert len(list((tmp_path / "figs").glob("*.png"))) == 3
    assert not (tmp_path / "tables").exists()


def test_pdf_copies_are_written_on_request(results, tmp_path):
    run(results, tmp_path, "--only", "database", "--format", "png", "pdf")
    assert len(list((tmp_path / "figs").glob("*.pdf"))) == 4


def test_missing_results_skip_everything_and_report_it(tmp_path, capsys):
    empty = tmp_path / "nothing"
    empty.mkdir()
    assert run(empty, tmp_path) == 1
    err = capsys.readouterr().err
    assert err.count("SKIP") == 18 and "not found" in err


def test_one_bad_file_does_not_stop_the_other_charts(results, tmp_path, edit, capsys):
    edit(results, "db_ingest.csv", lambda df: df.drop(columns="rows_per_s"))
    assert run(results, tmp_path) == 1
    assert "plot_ingest" in capsys.readouterr().err
    assert (tmp_path / "figs" / "db_query_indexes.png").exists()           # a later chart still ran


def test_quick_flag_writes_separate_quick_files(results, tmp_path):
    for name in ("scalability_sensors", "scalability_frequency", "scalability_volume", "scalability_latency",
                 "db_ingest", "db_queries", "db_storage", "db_sql_vs_pandas"):
        (results / f"{name}_quick.csv").write_bytes((results / f"{name}.csv").read_bytes())
    plot_results.main(["--results-dir", str(results), "--figures-dir", str(tmp_path / "figs"),
                       "--tables-dir", str(tmp_path / "tables"), "--only", "database", "--quick"])
    assert (tmp_path / "figs" / "db_ingest_quick.png").exists()
    assert not (tmp_path / "figs" / "db_ingest.png").exists()
