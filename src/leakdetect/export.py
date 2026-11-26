"""Workstream E: Export network, sensor and leak data for the visualization teammates.

Owner: Luca

Reads the tables filled by ingest.py and writes, to results/:
  network_nodes.geojson   Point per node (junction / reservoir / tank)
  network_pipes.geojson   LineString per link (pipe / pump / valve), start -> end node
  sensors.geojson         Point per sensor (pressure / flow / level / demand)
  leaks.geojson           LineString per leak pipe with the leak's properties
  leak_events.csv         the 33 leaks (same as the leak_events table)
  leak_flows_hourly.csv   leak outflow per leaking pipe, hourly mean (m3/h)

IMPORTANT: coordinates are the LOCAL units of the EPANET model (L-TOWN.inp), not
longitude/latitude. Plot them as plain x/y (equal aspect ratio). See
docs/data-outputs.md for every field.

Usage:
    python -m leakdetect.export
"""

import json

import pandas as pd
from sqlalchemy import Engine

from leakdetect.config import RESULTS_DIR
from leakdetect.db import get_engine


def _clean(value):
    """JSON can't hold NaN or pandas timestamps: convert them."""
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    return value.item() if hasattr(value, "item") else value


def feature_collection(features: list[dict]) -> dict:
    return {"type": "FeatureCollection", "features": features}


def point_features(df: pd.DataFrame, x: str = "x", y: str = "y") -> list[dict]:
    props = [c for c in df.columns if c not in (x, y)]
    return [
        {"type": "Feature",
         "geometry": {"type": "Point", "coordinates": [float(row[x]), float(row[y])]},
         "properties": {c: _clean(row[c]) for c in props}}
        for _, row in df.iterrows()
    ]


def line_features(df: pd.DataFrame) -> list[dict]:
    """df needs x1, y1 (start node) and x2, y2 (end node) columns."""
    coords = ["x1", "y1", "x2", "y2"]
    props = [c for c in df.columns if c not in coords]
    return [
        {"type": "Feature",
         "geometry": {"type": "LineString",
                      "coordinates": [[float(row.x1), float(row.y1)], [float(row.x2), float(row.y2)]]},
         "properties": {c: _clean(row[c]) for c in props}}
        for _, row in df.iterrows()
    ]


def write_geojson(path, features: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(feature_collection(features), f)


def export_all(engine: Engine) -> None:
    RESULTS_DIR.mkdir(exist_ok=True)
    nodes = pd.read_sql("SELECT * FROM network_nodes ORDER BY node_id", engine)
    links = pd.read_sql("""
        SELECT l.*, a.x AS x1, a.y AS y1, b.x AS x2, b.y AS y2
        FROM network_links l
        JOIN network_nodes a ON a.node_id = l.start_node
        JOIN network_nodes b ON b.node_id = l.end_node
        ORDER BY l.link_id
    """, engine)
    sensors = pd.read_sql("SELECT * FROM sensors ORDER BY sensor_id", engine)
    leaks = pd.read_sql("SELECT * FROM leak_events ORDER BY start_ts", engine,
                        parse_dates=["start_ts", "end_ts", "peak_ts"])

    leak_ids = leaks.groupby("link_id")["leak_id"].apply(lambda s: ",".join(map(str, s)))
    links["leak_ids"] = links["link_id"].map(leak_ids)          # NULL if the pipe never leaks

    write_geojson(RESULTS_DIR / "network_nodes.geojson", point_features(nodes))
    write_geojson(RESULTS_DIR / "network_pipes.geojson", line_features(links))
    write_geojson(RESULTS_DIR / "sensors.geojson", point_features(sensors))
    leak_lines = leaks.merge(links[["link_id", "x1", "y1", "x2", "y2"]], on="link_id")
    write_geojson(RESULTS_DIR / "leaks.geojson", line_features(leak_lines))
    leaks.to_csv(RESULTS_DIR / "leak_events.csv", index=False)

    # Hourly mean leak outflow, aggregated inside PostgreSQL (date_trunc to the hour).
    flows = pd.read_sql("""
        SELECT link_id, date_trunc('hour', ts) AS ts, AVG(flow_m3h) AS flow_m3h
        FROM leak_flows GROUP BY 1, 2 ORDER BY 1, 2
    """, engine)
    flows.to_csv(RESULTS_DIR / "leak_flows_hourly.csv", index=False)

    print(f"Exported {len(nodes)} nodes, {len(links)} links, {len(sensors)} sensors, "
          f"{len(leaks)} leaks, {len(flows):,} hourly leak-flow rows to {RESULTS_DIR}")


def main() -> None:
    export_all(get_engine())


if __name__ == "__main__":
    main()
