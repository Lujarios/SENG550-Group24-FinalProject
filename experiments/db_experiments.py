"""Workstream E: Database experiments (needs the loaded PostgreSQL from leakdetect.ingest).

Owner: Luca

  ingest   COPY vs pandas.to_sql (default executemany and method='multi'), for
           10k / 100k / 1M rows into an empty scratch table without indexes.
  queries  Typical queries timed WITH the indexes (PK btree + BRIN) and with index
           use switched off (SET enable_indexscan / bitmapscan / indexonlyscan = off),
           which forces sequential scans without dropping anything. Each query is
           run once to warm the cache, then 5 times; the median is reported, plus
           the scan type PostgreSQL chose (from EXPLAIN).
  storage  LONG table (readings: one row per sensor per timestamp) vs a WIDE table
           (one row per timestamp, one REAL column per sensor) holding the same
           25M values: table and index size, plus a one-sensor query on each.
  sql_vs_pandas  Hourly averaging and a 24 h moving average computed inside
           PostgreSQL vs pulling raw rows into pandas and computing there.

Usage:
    python experiments/db_experiments.py                 # everything (~10-20 min)
    python experiments/db_experiments.py --only queries storage
    python experiments/db_experiments.py --quick         # smaller sizes (smoke test)
Output: results/db_<experiment>.csv
"""

import argparse
import statistics
import time

import pandas as pd
from sqlalchemy import Engine, text

from leakdetect import clean, features
from leakdetect.config import RESULTS_DIR, YEARS
from leakdetect.db import get_engine
from leakdetect.ingest import copy_dataframe, insert_with_to_sql, read_scada, wide_to_long
from leakdetect.perf import measure

SCRATCH = "bench_readings"


# --------------------------------------------------------------------------- ingest

def exp_ingest(engine: Engine, quick: bool) -> pd.DataFrame:
    sensors = pd.read_sql("SELECT sensor_id, element_id FROM sensors WHERE sensor_type = 'demand'", engine)
    id_map = dict(zip(sensors["element_id"], sensors["sensor_id"]))
    long = wide_to_long(read_scada(2018, "demand"), id_map)        # 8.6M rows to sample from
    sizes = [10_000, 100_000] if quick else [10_000, 100_000, 1_000_000]
    methods = {"COPY": copy_dataframe, "to_sql (multi-row INSERT)": insert_with_to_sql,
               "to_sql (executemany)": lambda e, df, t: df.to_sql(t, e, if_exists="append", index=False)}
    rows = []
    for n in sizes:
        chunk = long.iloc[:n]
        for name, load in methods.items():
            if name == "to_sql (executemany)" and n > 100_000:
                continue                                              # far too slow at 1M
            with engine.begin() as conn:
                conn.exec_driver_sql(f"DROP TABLE IF EXISTS {SCRATCH}")
                conn.exec_driver_sql(f"CREATE TABLE {SCRATCH} (sensor_id SMALLINT, ts TIMESTAMP, value REAL)")
            t0 = time.perf_counter()
            load(engine, chunk, SCRATCH)
            seconds = time.perf_counter() - t0
            rows.append({"method": name, "rows": n, "seconds": seconds, "rows_per_s": n / seconds})
            print(f"  {name:<28} {n:>9,} rows  {seconds:7.2f}s  {n / seconds:>10,.0f} rows/s", flush=True)
    with engine.begin() as conn:
        conn.exec_driver_sql(f"DROP TABLE IF EXISTS {SCRATCH}")
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- queries

QUERIES = {
    "one sensor, one week": """
        SELECT ts, value FROM readings
        WHERE sensor_id = 1 AND ts >= '2019-03-01' AND ts < '2019-03-08'""",
    "one sensor, two years": """
        SELECT ts, value FROM readings WHERE sensor_id = 1""",
    "all sensors, one hour": """
        SELECT sensor_id, ts, value FROM readings
        WHERE ts >= '2019-03-01 10:00' AND ts < '2019-03-01 11:00'""",
    "hourly mean of pressure sensors, one month": """
        SELECT date_bin('1 hour', r.ts, TIMESTAMP '2018-01-01') AS hour, r.sensor_id, AVG(r.value)
        FROM readings r JOIN sensors s USING (sensor_id)
        WHERE s.sensor_type = 'pressure' AND r.ts >= '2019-03-01' AND r.ts < '2019-04-01'
        GROUP BY 1, 2""",
}
NO_INDEX_SETTINGS = ["SET enable_indexscan = off", "SET enable_bitmapscan = off", "SET enable_indexonlyscan = off"]


def scan_types(plan: dict) -> set[str]:
    """All scan node types in an EXPLAIN (FORMAT JSON) plan, e.g. {'Index Scan'}."""
    found = {plan["Node Type"]} if "Scan" in plan["Node Type"] else set()
    for child in plan.get("Plans", []):
        found |= scan_types(child)
    return found


def time_query(engine: Engine, sql: str, use_indexes: bool, repeats: int) -> tuple[float, str]:
    with engine.connect() as conn:
        if not use_indexes:
            for setting in NO_INDEX_SETTINGS:
                conn.exec_driver_sql(setting)
        plan = conn.exec_driver_sql("EXPLAIN (FORMAT JSON) " + sql).scalar()[0]["Plan"]
        conn.exec_driver_sql(sql).fetchall()                         # warm-up run
        times = []
        for _ in range(repeats):
            t0 = time.perf_counter()
            conn.exec_driver_sql(sql).fetchall()
            times.append(time.perf_counter() - t0)
    return statistics.median(times), ", ".join(sorted(scan_types(plan)))


def exp_queries(engine: Engine, quick: bool) -> pd.DataFrame:
    rows = []
    for name, sql in QUERIES.items():
        for use_indexes in (True, False):
            seconds, scans = time_query(engine, sql, use_indexes, repeats=3 if quick else 5)
            rows.append({"query": name, "indexes": "on" if use_indexes else "off (forced seq scan)",
                         "median_ms": 1000 * seconds, "scan_types": scans})
            print(f"  {name:<44} indexes {'on ' if use_indexes else 'off'}  {1000 * seconds:9.1f} ms  [{scans}]", flush=True)
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- storage

def exp_storage(engine: Engine, quick: bool) -> pd.DataFrame:
    """Build readings_wide (ts + one REAL column per sensor) and compare with readings."""
    sensors = pd.read_sql("SELECT sensor_id, sensor_type, element_id FROM sensors ORDER BY sensor_id", engine)
    years = YEARS[:1] if quick else YEARS
    parts = []
    for sensor_type, group in sensors.groupby("sensor_type", sort=False):
        wide = pd.concat([read_scada(y, sensor_type) for y in years])
        parts.append(wide.rename(columns={e: f"s{i}" for e, i in zip(group["element_id"], group["sensor_id"])}))
    wide = pd.concat(parts, axis=1)[[f"s{i}" for i in sensors["sensor_id"]]].reset_index()

    columns_sql = ", ".join(f"s{i} REAL" for i in sensors["sensor_id"])
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE IF EXISTS readings_wide")
        conn.exec_driver_sql(f"CREATE TABLE readings_wide (ts TIMESTAMP, {columns_sql})")
    _, load_s, _ = measure(copy_dataframe, engine, wide, "readings_wide")
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE readings_wide ADD PRIMARY KEY (ts)")
        conn.exec_driver_sql("ANALYZE readings_wide")

    size_sql = """SELECT pg_relation_size(CAST(:t AS regclass)), pg_indexes_size(CAST(:t AS regclass)),
                         pg_total_relation_size(CAST(:t AS regclass)),
                         (SELECT CAST(reltuples AS bigint) FROM pg_class WHERE oid = CAST(:t AS regclass))"""
    period = "ts >= '2018-03-01' AND ts < '2018-03-08'"
    one_sensor = {"readings": f"SELECT ts, value FROM readings WHERE sensor_id = 1 AND {period}",
                  "readings_wide": f"SELECT ts, s1 FROM readings_wide WHERE {period}"}
    all_sensors = {"readings": f"SELECT sensor_id, ts, value FROM readings WHERE {period}",
                   "readings_wide": f"SELECT * FROM readings_wide WHERE {period}"}
    rows = []
    for table in ("readings", "readings_wide"):
        with engine.connect() as conn:
            heap, idx, total, n_rows = conn.execute(text(size_sql), {"t": table}).one()
        q1, _ = time_query(engine, one_sensor[table], True, 5)
        q2, _ = time_query(engine, all_sensors[table], True, 5)
        rows.append({"table": table, "layout": "long" if table == "readings" else "wide",
                     "rows": n_rows, "table_mb": heap / 1e6, "indexes_mb": idx / 1e6, "total_mb": total / 1e6,
                     "one_sensor_one_week_ms": 1000 * q1, "all_sensors_one_week_ms": 1000 * q2,
                     "load_s": load_s if table == "readings_wide" else None})
        print(f"  {table:<14} rows {n_rows:>11,}  table {heap / 1e6:7.0f} MB  indexes {idx / 1e6:6.0f} MB  "
              f"one sensor/week {1000 * q1:6.1f} ms  all sensors/week {1000 * q2:7.1f} ms", flush=True)
    if quick:
        print("  (quick mode: readings_wide holds 2018 only, readings holds whatever was ingested)")
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- SQL vs pandas

def exp_sql_vs_pandas(engine: Engine, quick: bool) -> pd.DataFrame:
    rows = []
    spans = {"1 month": ("2019-03-01", "2019-04-01")} if quick else \
        {"1 month": ("2019-03-01", "2019-04-01"), "1 year": ("2019-01-01", "2020-01-01")}
    for label, (start, end) in spans.items():
        _, t_sql, _ = measure(clean.resample_sql, engine, "pressure", start, end, 60)
        raw, t_load, _ = measure(clean.load_wide_from_db, engine, "pressure", start, end)
        _, t_pd, _ = measure(clean.resample, raw, 60)
        rows.append({"task": "hourly mean (33 pressure sensors)", "span": label,
                     "sql_s": t_sql, "pandas_load_s": t_load, "pandas_compute_s": t_pd,
                     "pandas_total_s": t_load + t_pd})
        window = 24 * 12                                             # 24 h of 5-min steps
        _, t_sql, _ = measure(features.rolling_mean_sql, engine, "pressure", start, end, window)
        _, t_pd, _ = measure(features.rolling_mean_pandas, raw, window)
        rows.append({"task": "24 h moving average (33 pressure sensors)", "span": label,
                     "sql_s": t_sql, "pandas_load_s": t_load, "pandas_compute_s": t_pd,
                     "pandas_total_s": t_load + t_pd})
    for r in rows:
        print(f"  {r['task']:<42} {r['span']:<8} SQL {r['sql_s']:6.2f}s | pandas load {r['pandas_load_s']:6.2f}s "
              f"+ compute {r['pandas_compute_s']:5.2f}s", flush=True)
    return pd.DataFrame(rows)


EXPERIMENTS = {"ingest": exp_ingest, "queries": exp_queries, "storage": exp_storage,
               "sql_vs_pandas": exp_sql_vs_pandas}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="+", choices=list(EXPERIMENTS), default=list(EXPERIMENTS))
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()

    engine = get_engine()
    RESULTS_DIR.mkdir(exist_ok=True)
    for name in args.only:
        print(f"\n== {name} ==", flush=True)
        table = EXPERIMENTS[name](engine, args.quick)
        out = RESULTS_DIR / f"db_{name}{'_quick' if args.quick else ''}.csv"
        table.to_csv(out, index=False)
        print(f"  -> {out}")


if __name__ == "__main__":
    main()
