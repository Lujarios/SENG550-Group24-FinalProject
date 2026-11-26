"""Workstream D/E: Coarse leak localization.

Owner: Luca

Idea: a leak lowers pressure most at the sensors closest to it. So when an alarm
episode starts, rank the pressure sensors by their pressure deficit at that moment
(max(0, -z), already 6-hour smoothed; only data up to the alarm is used) and send
the crew to the top-ranked sensor(s).

Quality = distance along the pipes (not straight-line) from the best of the top-k
sensors to the true leak pipe, in metres. Computed with Dijkstra's shortest-path
algorithm on the pipe network (networkx), edges weighted by pipe length. The
random baseline is the same distance for k sensors picked at random.
"""

import networkx as nx
import numpy as np
import pandas as pd

from leakdetect.features import pressure_columns


def pipe_graph(nodes: pd.DataFrame, links: pd.DataFrame) -> nx.Graph:
    """Undirected graph: one node per network node, one edge per link, weight = length (m).

    Pumps and valves have no length in the model; they get 1 m so they still connect.
    """
    G = nx.Graph()
    G.add_nodes_from(nodes["node_id"])
    for link in links.itertuples():
        length = link.length_m if pd.notna(link.length_m) else 1.0
        G.add_edge(link.start_node, link.end_node, length=length, link_id=link.link_id)
    return G


def distances_to_link(G: nx.Graph, links: pd.DataFrame, link_id: str) -> dict[str, float]:
    """Pipe distance (m) from every node to the nearer end of link_id."""
    link = links.set_index("link_id").loc[link_id]
    return nx.multi_source_dijkstra_path_length(G, {link.start_node, link.end_node}, weight="length")


def rank_sensors(features: pd.DataFrame, ts) -> list[str]:
    """Pressure sensors (node IDs) sorted from largest to smallest deficit at ts."""
    z = features.loc[ts, pressure_columns(features)]
    deficit = (-z).clip(lower=0)
    return [col.removeprefix("z_") for col in deficit.sort_values(ascending=False).index]


def top_k_distance(ranked: list[str], dist: dict[str, float], k: int) -> float:
    """Distance from the best of the top-k ranked sensors to the leak."""
    return min(dist[node] for node in ranked[:k])


def random_k_distance(sensor_nodes: list[str], dist: dict[str, float], k: int,
                      draws: int = 2000, seed: int = 0) -> float:
    """Expected top_k_distance when the k sensors are picked at random."""
    rng = np.random.default_rng(seed)
    d = np.array([dist[n] for n in sensor_nodes])
    picks = np.array([rng.choice(len(d), k, replace=False) for _ in range(draws)])
    return float(d[picks].min(axis=1).mean())


def localize_detections(features: pd.DataFrame, matched_targets: pd.DataFrame,
                        G: nx.Graph, links: pd.DataFrame, ks=(1, 3)) -> pd.DataFrame:
    """One row per DETECTED leak: top sensors at the alarm and distances vs random."""
    sensor_nodes = [c.removeprefix("z_") for c in pressure_columns(features)]
    columns = ["leak_id", "link_id", "top_sensors", "nearest_sensor", "nearest_sensor_m"]
    columns += [f"{kind}{k}_m" for k in ks for kind in ("top", "random")]
    rows = []
    for leak in matched_targets[matched_targets["detected"]].itertuples():
        ranked = rank_sensors(features, leak.detection_ts)
        dist = distances_to_link(G, links, leak.link_id)
        row = {"leak_id": leak.leak_id, "link_id": leak.link_id, "top_sensors": ",".join(ranked[:3]),
               "nearest_sensor": min(sensor_nodes, key=dist.get),
               "nearest_sensor_m": min(dist[n] for n in sensor_nodes)}
        for k in ks:
            row[f"top{k}_m"] = top_k_distance(ranked, dist, k)
            row[f"random{k}_m"] = random_k_distance(sensor_nodes, dist, k)
        rows.append(row)
    return pd.DataFrame(rows, columns=columns)
