"""PostgreSQL experiment figures, from results/db_{ingest,queries,storage,sql_vs_pandas}.csv.

All of these ran on one machine, once (queries: the median of several runs after a warm-up).
Ingest throughput (rows per second, higher is better) and query latency (milliseconds,
lower is better) measure different things and are never drawn on the same axis.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from .common import (ResultsError, apply_style, check_unique, load_csv, require_values, save_figure,
                     to_numeric)

INGEST_ORDER = ["COPY", "to_sql (executemany)", "to_sql (multi-row INSERT)"]
INGEST_COLORS = {"COPY": "#009E73", "to_sql (executemany)": "#E69F00",
                 "to_sql (multi-row INSERT)": "#CC79A7"}
INDEX_ON_COLOR, INDEX_OFF_COLOR = "#0072B2", "#999999"
LAYOUT_COLORS = {"long": "#0072B2", "wide": "#D55E00"}
SQL_COLOR, PANDAS_COLOR = "#0072B2", "#E69F00"


def human_rows(n: float) -> str:
    """10000 -> '10k', 1000000 -> '1M'."""
    return f"{n / 1e6:g}M" if n >= 1e6 else f"{n / 1e3:g}k"


# --------------------------------------------------------------------------- ingest

def load_ingest(results_dir: Path) -> pd.DataFrame:
    file = "db_ingest.csv"
    cols = ["method", "rows", "seconds", "rows_per_s"]
    df = to_numeric(load_csv(file, results_dir, cols), cols[1:], file)
    require_values(df, cols[1:], file)
    check_unique(df, ["method", "rows"], file)
    return df


def plot_ingest(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """Ingest throughput of COPY and pandas to_sql for the same rows (higher is better).

    Each method loaded the same rows into an empty table without indexes, once per size.
    The y axis is logarithmic because the methods differ by more than 10x. A method that was
    not run at some size (to_sql executemany at 1M rows is too slow) is marked 'not run'.
    """
    df = load_ingest(results_dir)
    methods = [m for m in INGEST_ORDER if m in set(df["method"])]
    methods += [m for m in df["method"].drop_duplicates() if m not in methods]
    sizes = sorted(df["rows"].unique())
    width = 0.8 / len(methods)
    floor = df["rows_per_s"].min() / 3                         # bottom of the log axis

    apply_style()
    fig, ax = plt.subplots(figsize=(7.5, 4.4))
    for j, method in enumerate(methods):
        for i, size in enumerate(sizes):
            x = i + (j - (len(methods) - 1) / 2) * width
            hit = df[(df["method"] == method) & (df["rows"] == size)]
            if hit.empty:                                      # this combination was not run
                ax.text(x, floor * 1.3, "not run", rotation=90, ha="center", va="bottom", fontsize=8)
                continue
            rate = float(hit["rows_per_s"].iloc[0])
            ax.bar(x, rate, width=width * 0.92, color=INGEST_COLORS.get(method, "#666666"), zorder=2,
                   label=method if i == 0 else None)
            ax.text(x, rate * 1.08, f"{rate / 1e3:.0f}k", ha="center", va="bottom", fontsize=8)
    ax.set_yscale("log")
    ax.set_ylim(floor, df["rows_per_s"].max() * 3)
    ax.set_xticks(range(len(sizes)))
    ax.set_xticklabels([human_rows(s) + " rows" for s in sizes])
    ax.set_xlabel("Rows loaded (one run per size)")
    ax.set_ylabel("Ingest throughput (rows / s, log scale)")
    ax.set_title("PostgreSQL ingest: COPY vs pandas to_sql")
    ax.legend(loc="upper left", fontsize=9)
    return save_figure(fig, out_dir, "db_ingest", formats)


# --------------------------------------------------------------------------- query latency

def index_state(value: str) -> str:
    """Turn the CSV's 'on' / 'off (forced seq scan)' into 'on' / 'off'; anything else is an error."""
    v = str(value).strip().lower()
    if v == "on":
        return "on"
    if v.startswith("off"):
        return "off"
    raise ResultsError(f"db_queries.csv: unexpected value in the 'indexes' column: {value!r}")


def load_queries(results_dir: Path) -> pd.DataFrame:
    """One row per query with its median time with indexes on and off (columns 'on', 'off')."""
    file = "db_queries.csv"
    df = to_numeric(load_csv(file, results_dir, ["query", "indexes", "median_ms"]), ["median_ms"], file)
    require_values(df, ["median_ms"], file)
    df["state"] = df["indexes"].map(index_state)
    check_unique(df, ["query", "state"], file)
    order = list(df["query"].drop_duplicates())                # keep the order of the file
    wide = df.pivot(index="query", columns="state", values="median_ms")
    if wide.isna().any().any() or set(wide.columns) != {"on", "off"}:
        raise ResultsError(f"{file}: every query needs both an 'on' and an 'off' measurement.")
    return wide.loc[order]


def plot_query_indexes(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """Query time with indexes on and with index use switched off (lower is better).

    Each query ran once to warm the cache and then several times; the CSV has the median in
    milliseconds. 'Off' does not drop the indexes: it switches off index, bitmap and
    index-only scans so PostgreSQL has to read the whole table. This shows what the indexes
    buy for reads, not what they cost on writes. The x axis is logarithmic because the gap
    reaches about 1000x.
    """
    wide = load_queries(results_dir)
    queries = list(wide.index)

    apply_style()
    fig, ax = plt.subplots(figsize=(8.0, 4.2))
    h = 0.36
    for i, q in enumerate(queries):
        y = len(queries) - 1 - i                               # first query at the top
        on, off = wide.loc[q, "on"], wide.loc[q, "off"]
        ax.barh(y + h / 2, on, height=h, color=INDEX_ON_COLOR, zorder=2, label="Indexes on" if i == 0 else None)
        ax.barh(y - h / 2, off, height=h, color=INDEX_OFF_COLOR, zorder=2,
                label="Indexes off (forced sequential scan)" if i == 0 else None)
        ax.text(on * 1.15, y + h / 2, f"{on:.1f} ms", va="center", fontsize=9)
        ax.text(off * 1.15, y - h / 2, f"{off:.0f} ms  ({off / on:.0f}x slower)", va="center", fontsize=9)
    ax.set_yticks(range(len(queries)))
    ax.set_yticklabels([textwrap.fill(q, 28) for q in reversed(queries)])
    ax.set_xscale("log")
    ax.set_xlim(wide.to_numpy().min() / 2, wide.to_numpy().max() * 12)
    ax.set_xlabel("Median query time (ms, log scale)")
    ax.set_title("Query latency on the readings table")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2, fontsize=9)   # below the axes, clear of the bars
    return save_figure(fig, out_dir, "db_query_indexes", formats)


# --------------------------------------------------------------------------- long vs wide

def load_storage(results_dir: Path) -> pd.DataFrame:
    file = "db_storage.csv"
    cols = ["layout", "table_mb", "indexes_mb", "total_mb", "one_sensor_one_week_ms", "all_sensors_one_week_ms"]
    df = to_numeric(load_csv(file, results_dir, cols), cols[1:], file)
    require_values(df, cols[1:], file)
    check_unique(df, ["layout"], file)
    if not {"long", "wide"} <= set(df["layout"]):
        raise ResultsError(f"{file} needs a 'long' and a 'wide' row, found {sorted(df['layout'])}")
    return df.set_index("layout").loc[["long", "wide"]]


def plot_long_vs_wide(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """Long vs wide table layout: size on disk (a) and time to read one week (b).

    Long = one row per (sensor, time, value). Wide = one row per time with one column per
    sensor. Both hold the same values. (a) stacks table size and index size, labelled with
    the total from the CSV. (b) uses a log axis, lower is better, indexes on. The row
    counts in the CSV are PostgreSQL estimates, so they are not drawn.
    """
    df = load_storage(results_dir)
    colours = [LAYOUT_COLORS[layout] for layout in df.index]

    apply_style()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 4.2))
    x = range(len(df))
    ax1.bar(x, df["table_mb"], width=0.55, color=colours, zorder=2)
    ax1.bar(x, df["indexes_mb"], width=0.55, bottom=df["table_mb"], zorder=2,
            color=colours, alpha=0.45, hatch="//", edgecolor="white")
    for i, (layout, row) in enumerate(df.iterrows()):
        ax1.text(i, row["total_mb"] * 1.02, f"{row['total_mb']:,.0f} MB total", ha="center", va="bottom", fontsize=9)
    ax1.set_xticks(list(x))
    ax1.set_xticklabels(["Long\n(sensor, time, value)", "Wide\n(time, one column per sensor)"])
    ax1.set_ylabel("Size on disk (MB)")
    ax1.set_ylim(top=df["total_mb"].max() * 1.15)
    ax1.set_title("(a) Storage (solid = table, hatched = indexes)")

    width = 0.36
    reads = [("one_sensor_one_week_ms", "One sensor,\none week"), ("all_sensors_one_week_ms", "All sensors,\none week")]
    for j, layout in enumerate(df.index):
        values = [df.loc[layout, col] for col, _ in reads]
        positions = [i + (j - 0.5) * width for i in range(len(reads))]
        ax2.bar(positions, values, width=width * 0.92, color=LAYOUT_COLORS[layout], zorder=2, label=layout.capitalize())
        for pos, value in zip(positions, values):
            ax2.text(pos, value * 1.1, f"{value:.1f} ms", ha="center", va="bottom", fontsize=9)
    ax2.set_yscale("log")
    ax2.set_ylim(top=df[[col for col, _ in reads]].to_numpy().max() * 4)
    ax2.set_xticks(range(len(reads)))
    ax2.set_xticklabels([label for _, label in reads])
    ax2.set_ylabel("Median query time (ms, log scale)")
    ax2.set_title("(b) Reading one week of data (indexes on)")
    ax2.legend(loc="upper left", fontsize=9)
    fig.suptitle("Long vs wide table layout (same sensor values)", y=1.02)
    fig.tight_layout()
    return save_figure(fig, out_dir, "db_long_vs_wide", formats)


# --------------------------------------------------------------------------- SQL vs pandas

def load_sql_vs_pandas(results_dir: Path) -> pd.DataFrame:
    file = "db_sql_vs_pandas.csv"
    cols = ["task", "span", "sql_s", "pandas_load_s", "pandas_compute_s", "pandas_total_s"]
    df = to_numeric(load_csv(file, results_dir, cols), cols[2:], file)
    require_values(df, cols[2:], file)
    check_unique(df, ["task", "span"], file)
    return df


def plot_sql_vs_pandas(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """The same task done inside PostgreSQL and in pandas (lower is better, log axis).

    The SQL bar is the time of the query that does the whole job in the database. The pandas
    bar is the time to pull the raw rows out of PostgreSQL plus the time to compute in pandas;
    the label shows how much of it is loading. Loading was measured once per time span and
    reused for both tasks of that span.
    """
    df = load_sql_vs_pandas(results_dir)

    apply_style()
    fig, ax = plt.subplots(figsize=(10.5, 4.6))
    width = 0.38
    for i, row in enumerate(df.itertuples()):
        ax.bar(i - width / 2, row.sql_s, width=width * 0.92, color=SQL_COLOR, zorder=2,
               label="SQL (inside PostgreSQL)" if i == 0 else None)
        ax.bar(i + width / 2, row.pandas_total_s, width=width * 0.92, color=PANDAS_COLOR, zorder=2,
               label="pandas (load rows + compute)" if i == 0 else None)
        ax.text(i - width / 2, row.sql_s * 1.1, f"{row.sql_s:.1f} s", ha="center", va="bottom", fontsize=8.5)
        ax.text(i + width / 2, row.pandas_total_s * 1.1, f"{row.pandas_total_s:.1f} s\n(load {row.pandas_load_s:.1f} s)",
                ha="center", va="bottom", fontsize=8.5)
    ax.set_yscale("log")
    ax.set_ylim(top=max(df["sql_s"].max(), df["pandas_total_s"].max()) * 6)
    ax.set_xticks(range(len(df)))
    ax.set_xticklabels([f"{textwrap.fill(t, 22)}\n{s}" for t, s in zip(df["task"], df["span"])], fontsize=9)
    ax.set_ylabel("Time (s, log scale)")
    ax.set_title("Computing in SQL vs in pandas")
    ax.legend(loc="upper left", fontsize=9)
    return save_figure(fig, out_dir, "db_sql_vs_pandas", formats)


CHARTS = [plot_ingest, plot_query_indexes, plot_long_vs_wide, plot_sql_vs_pandas]
