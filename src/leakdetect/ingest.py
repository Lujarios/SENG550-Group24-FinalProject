"""Workstream A: Ingestion. Load the raw BattLeDIM files into PostgreSQL.

Owner: Luca

Every run is a FULL RELOAD: the data tables are emptied first, then loaded in
foreign-key order:

    network_nodes, network_links   <- L-TOWN.inp (via WNTR)
    sensors                        <- dataset_configuration.yaml + network coordinates
    leak_events                    <- dataset_configuration.yaml
    leak_flows                     <- {year}_Leakages.csv (non-zero values only)
    readings                       <- {year}_SCADA_*.csv, wide -> long, bulk COPY

Raw file format (checked by hand, see docs/ml-notes.md): ';' delimiter, ','
decimal separator, 'YYYY-MM-DD HH:MM:SS' timestamps, CRLF line endings, a
'Timestamp' column followed by one column per sensor (element ID).

Usage:
    python -m leakdetect.ingest                       # both years, everything
    python -m leakdetect.ingest --years 2018          # one year
    python -m leakdetect.ingest --until 2018-02-01    # small subset for testing
"""

import argparse
import time

import pandas as pd
import wntr
import yaml
from sqlalchemy import Engine

from leakdetect.config import (
    BATTLEDIM_DIR, DATASET_CONFIG_FILE, NETWORK_FILE, RESULTS_DIR, SENSOR_FILES, YEARS,
)
from leakdetect.db import get_engine, init_schema

# Rows written to the COPY stream per chunk. Bounds memory: only one chunk's CSV
# text exists at a time.
COPY_CHUNK_ROWS = 500_000


# --------------------------------------------------------------------------- readers

def read_scada(year: int, sensor_type: str, until: str | None = None) -> pd.DataFrame:
    """Read one SCADA CSV as a WIDE frame: index 'ts', one column per element ID."""
    file_part = SENSOR_FILES[sensor_type][0]
    path = BATTLEDIM_DIR / f"{year}_SCADA_{file_part}.csv"
    df = pd.read_csv(path, sep=";", decimal=",", index_col="Timestamp", parse_dates=["Timestamp"])
    df.index.name = "ts"
    if until is not None:
        df = df[df.index < until]
    return df


def read_leak_flows(year: int, until: str | None = None) -> pd.DataFrame:
    """Read {year}_Leakages.csv (leak outflow in m3/h, one column per leaking pipe)."""
    path = BATTLEDIM_DIR / f"{year}_Leakages.csv"
    df = pd.read_csv(path, sep=";", decimal=",", index_col="Timestamp", parse_dates=["Timestamp"])
    df.index.name = "ts"
    if until is not None:
        df = df[df.index < until]
    return df


def read_dataset_config() -> dict:
    with open(DATASET_CONFIG_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


def parse_leaks(config: dict) -> pd.DataFrame:
    """Turn the 'leakages' list into a table.

    Each entry is one string 'linkID, startTime, endTime, leakDiameter, leakType, peakTime'.
    The first entry is a '# ...' comment, which YAML reads as None, so it is skipped.
    """
    rows = []
    for entry in config["leakages"]:
        if not isinstance(entry, str):
            continue
        link_id, start, end, diameter, leak_type, peak = [part.strip() for part in entry.split(",")]
        rows.append({
            "link_id": link_id,
            "start_ts": pd.Timestamp(start),
            "end_ts": pd.Timestamp(end),
            "peak_ts": pd.Timestamp(peak),
            "leak_diameter_m": float(diameter),
            "leak_type": leak_type,
        })
    return pd.DataFrame(rows).sort_values("start_ts").reset_index(drop=True)


# --------------------------------------------------------------------------- network

def network_tables(wn: wntr.network.WaterNetworkModel) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Nodes and links of the EPANET model as two DataFrames."""
    nodes = []
    for name, node in wn.nodes():
        # Reservoirs have no elevation, only a fixed hydraulic head; we store that.
        elevation = node.base_head if node.node_type == "Reservoir" else node.elevation
        nodes.append({
            "node_id": name,
            "node_type": node.node_type.lower(),
            "x": node.coordinates[0],
            "y": node.coordinates[1],
            "elevation_m": elevation,
        })
    links = []
    for name, link in wn.links():
        links.append({
            "link_id": name,
            "link_type": link.link_type.lower(),
            "start_node": link.start_node_name,
            "end_node": link.end_node_name,
            "length_m": getattr(link, "length", None),     # pumps/valves have no length
            "diameter_m": getattr(link, "diameter", None),  # pumps have no diameter
        })
    return pd.DataFrame(nodes), pd.DataFrame(links)


def sensor_table(config: dict, wn: wntr.network.WaterNetworkModel) -> pd.DataFrame:
    """One row per sensor with a SMALLINT id, its network element and x/y position."""
    groups = [
        ("pressure", config["pressure_sensors"]),
        ("flow", config["flow_sensors"]),
        ("level", config["level_sensors"]),
        ("demand", config["amrs"]),
    ]
    rows = []
    for sensor_type, element_ids in groups:
        for element_id in element_ids:
            if sensor_type == "flow":
                # Flow sensors sit on a link: place them at the link's midpoint.
                link = wn.get_link(element_id)
                (x1, y1) = wn.get_node(link.start_node_name).coordinates
                (x2, y2) = wn.get_node(link.end_node_name).coordinates
                node_id, link_id, x, y = None, element_id, (x1 + x2) / 2, (y1 + y2) / 2
            else:
                x, y = wn.get_node(element_id).coordinates
                node_id, link_id = element_id, None
            rows.append({
                "sensor_id": len(rows) + 1,
                "sensor_type": sensor_type,
                "element_id": element_id,
                "node_id": node_id,
                "link_id": link_id,
                "unit": SENSOR_FILES[sensor_type][1],
                "x": x,
                "y": y,
            })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- loaders

def wide_to_long(wide: pd.DataFrame, id_map: dict[str, int]) -> pd.DataFrame:
    """WIDE (ts x element columns) -> LONG rows (sensor_id, ts, value)."""
    long = (
        wide.rename(columns=id_map)
        .melt(ignore_index=False, var_name="sensor_id", value_name="value")
        .reset_index()
    )
    return long[["sensor_id", "ts", "value"]]


def copy_dataframe(engine: Engine, df: pd.DataFrame, table: str) -> None:
    """Bulk-load a DataFrame with PostgreSQL COPY.

    COPY streams CSV text straight into the table in one statement, instead of
    one INSERT per row, which is why it is much faster than to_sql. The frame is
    written in chunks so the CSV text never holds the whole table in memory.
    """
    columns = ", ".join(df.columns)
    raw = engine.raw_connection()  # plain psycopg connection (has cursor.copy)
    try:
        with raw.cursor() as cur:
            with cur.copy(f"COPY {table} ({columns}) FROM STDIN (FORMAT csv)") as copy:
                for start in range(0, len(df), COPY_CHUNK_ROWS):
                    chunk = df.iloc[start:start + COPY_CHUNK_ROWS]
                    copy.write(chunk.to_csv(header=False, index=False))
        raw.commit()
    finally:
        raw.close()


def insert_with_to_sql(engine: Engine, df: pd.DataFrame, table: str) -> None:
    """The slower alternative, kept for the COPY vs to_sql comparison.

    method='multi' packs many rows into one INSERT; 5,000 rows x 3 columns stays
    under PostgreSQL's 65,535 bind-parameter limit.
    """
    df.to_sql(table, engine, if_exists="append", index=False, method="multi", chunksize=5_000)


def truncate_data_tables(engine: Engine) -> None:
    """Empty all ingested tables (CASCADE follows the foreign keys from network_nodes).

    RESTART IDENTITY resets the SERIAL counter of leak_events, so the leaks always
    get ids 1..33 in start-time order (otherwise every reload would shift them).
    """
    with engine.begin() as conn:
        conn.exec_driver_sql("TRUNCATE network_nodes RESTART IDENTITY CASCADE")


def drop_readings_indexes(engine: Engine) -> None:
    """Bulk loads are faster into a table without indexes; rebuild them afterwards."""
    with engine.begin() as conn:
        conn.exec_driver_sql("ALTER TABLE readings DROP CONSTRAINT IF EXISTS readings_pkey")
        conn.exec_driver_sql("DROP INDEX IF EXISTS readings_ts_brin")


def build_readings_indexes(engine: Engine) -> dict[str, float]:
    """Recreate the readings indexes and refresh planner statistics; return timings."""
    timings = {}
    steps = {
        "primary_key": "ALTER TABLE readings ADD CONSTRAINT readings_pkey PRIMARY KEY (sensor_id, ts)",
        "brin_ts": "CREATE INDEX readings_ts_brin ON readings USING BRIN (ts)",
        "analyze": "ANALYZE readings",
    }
    for name, sql in steps.items():
        t0 = time.perf_counter()
        with engine.begin() as conn:
            conn.exec_driver_sql(sql)
        timings[name] = time.perf_counter() - t0
    return timings


def load_static(engine: Engine) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Network, sensors and leak events. Returns (sensors, leaks)."""
    wn = wntr.network.WaterNetworkModel(str(NETWORK_FILE))
    config = read_dataset_config()
    nodes, links = network_tables(wn)
    sensors = sensor_table(config, wn)
    leaks = parse_leaks(config)
    # These tables are small (< 1,000 rows), so plain to_sql is fine here.
    nodes.to_sql("network_nodes", engine, if_exists="append", index=False)
    links.to_sql("network_links", engine, if_exists="append", index=False)
    sensors.to_sql("sensors", engine, if_exists="append", index=False)
    leaks.to_sql("leak_events", engine, if_exists="append", index=False)
    print(f"  network: {len(nodes)} nodes, {len(links)} links | "
          f"{len(sensors)} sensors | {len(leaks)} leak events")
    return sensors, leaks


def load_leak_flows(engine: Engine, years, until: str | None = None) -> int:
    total = 0
    for year in years:
        wide = read_leak_flows(year, until)
        long = wide.melt(ignore_index=False, var_name="link_id", value_name="flow_m3h").reset_index()
        long = long[long["flow_m3h"] > 0][["link_id", "ts", "flow_m3h"]]
        copy_dataframe(engine, long, "leak_flows")
        total += len(long)
    print(f"  leak_flows: {total:,} non-zero rows")
    return total


def load_readings(engine: Engine, sensors: pd.DataFrame, years, until: str | None = None) -> list[dict]:
    """Load all SCADA files with COPY. Returns one timing record per file."""
    drop_readings_indexes(engine)
    records = []
    for year in years:
        for sensor_type in SENSOR_FILES:
            t0 = time.perf_counter()
            wide = read_scada(year, sensor_type, until)
            t_read = time.perf_counter() - t0

            of_type = sensors[sensors["sensor_type"] == sensor_type]
            id_map = dict(zip(of_type["element_id"], of_type["sensor_id"]))
            long = wide_to_long(wide, id_map)
            if long.empty:  # e.g. --until cuts off a whole year
                continue
            t_melt = time.perf_counter() - t0 - t_read

            copy_dataframe(engine, long, "readings")
            t_copy = time.perf_counter() - t0 - t_read - t_melt

            records.append({
                "year": year, "sensor_type": sensor_type, "rows": len(long),
                "read_s": t_read, "melt_s": t_melt, "copy_s": t_copy,
                "copy_rows_per_s": len(long) / t_copy,
            })
            print(f"  {year} {sensor_type:<8} {len(long):>10,} rows  "
                  f"read {t_read:5.1f}s  melt {t_melt:5.1f}s  COPY {t_copy:6.1f}s "
                  f"({len(long) / t_copy:,.0f} rows/s)")
    index_timings = build_readings_indexes(engine)
    print("  indexes: " + ", ".join(f"{k} {v:.1f}s" for k, v in index_timings.items()))
    for name, seconds in index_timings.items():
        records.append({"sensor_type": f"index:{name}", "copy_s": seconds})
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--years", type=int, nargs="+", default=list(YEARS))
    parser.add_argument("--until", help="only load timestamps before this date (testing subsets)")
    args = parser.parse_args()

    engine = get_engine()
    init_schema(engine)
    truncate_data_tables(engine)

    t0 = time.perf_counter()
    print("Loading static tables...")
    sensors, _ = load_static(engine)
    load_leak_flows(engine, args.years, args.until)
    print("Loading readings (COPY)...")
    records = load_readings(engine, sensors, args.years, args.until)
    print(f"Done in {time.perf_counter() - t0:.1f}s")

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / "ingest_timings.csv"
    pd.DataFrame(records).to_csv(out, index=False)
    print(f"Timings written to {out}")


if __name__ == "__main__":
    main()
