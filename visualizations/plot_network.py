"""Plot the network GeoJSON exported by the L-Town pipeline."""

import argparse
import json
import math
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.collections import LineCollection
from matplotlib.figure import Figure
from matplotlib.lines import Line2D


HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "tests" / "fixtures"
SCHEMAS = {
    "network_nodes.geojson": ("Point", "node_id node_type elevation_m"),
    "network_pipes.geojson": (
        "LineString", "link_id link_type start_node end_node length_m diameter_m leak_ids"
    ),
    "sensors.geojson": ("Point", "sensor_id sensor_type element_id node_id link_id unit"),
    "leaks.geojson": (
        "LineString", "leak_id link_id start_ts end_ts peak_ts leak_diameter_m leak_type"
    ),
}
NEW_COLOR = "#0072B2"
CARRYOVER_COLOR = "#D55E00"


def valid_point(point):
    return isinstance(point, list) and len(point) == 2 and all(
        type(value) in (int, float) and math.isfinite(value) for value in point
    )


def parse_timestamp(value, location, field):
    try:
        if not isinstance(value, str) or len(value) < 19:
            raise ValueError
        timestamp = datetime.fromisoformat(value)
        if timestamp.tzinfo is not None:
            raise ValueError
        return timestamp
    except ValueError:
        raise ValueError(f"{location}: {field} must be an ISO local timestamp, got {value!r}") from None


def load_features(path, geometry_type, required_properties):
    """Return coordinate/property pairs, reporting invalid features by file and row."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"Missing input file: {path}") from None
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"{path}: invalid GeoJSON: {error}") from None

    if (not isinstance(document, dict) or document.get("type") != "FeatureCollection"
            or not isinstance(document.get("features"), list)):
        raise ValueError(f"{path}: expected a GeoJSON FeatureCollection with a features list")

    features = []
    for index, feature in enumerate(document["features"], start=1):
        location = f"{path} feature {index}"
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise ValueError(f"{location}: expected a GeoJSON Feature")
        properties = feature.get("properties")
        if not isinstance(properties, dict):
            raise ValueError(f"{location}: expected a properties object")
        missing = set(required_properties.split()) - properties.keys()
        if missing:
            raise ValueError(f"{location}: missing required properties: {', '.join(sorted(missing))}")

        geometry = feature.get("geometry")
        if not isinstance(geometry, dict) or geometry.get("type") != geometry_type:
            raise ValueError(f"{location}: expected {geometry_type} geometry")
        coordinates = geometry.get("coordinates")
        if geometry_type == "Point":
            valid = valid_point(coordinates)
        else:
            valid = (isinstance(coordinates, list) and len(coordinates) == 2
                     and all(valid_point(point) for point in coordinates))
        if not valid:
            raise ValueError(f"{location}: invalid {geometry_type} coordinates; expected finite x/y pairs")

        if path.name == "leaks.geojson":
            properties["start_ts"] = parse_timestamp(properties["start_ts"], location, "start_ts")
            properties["end_ts"] = parse_timestamp(properties["end_ts"], location, "end_ts")
            if properties["end_ts"] < properties["start_ts"]:
                raise ValueError(f"{location}: end_ts precedes start_ts")
            if properties["peak_ts"] is not None:
                properties["peak_ts"] = parse_timestamp(properties["peak_ts"], location, "peak_ts")
        features.append((coordinates, properties))
    return features


def load_network(input_dir):
    """Load the four files produced by the network export."""
    return {name: load_features(input_dir / name, *schema) for name, schema in SCHEMAS.items()}


def pressure_sensors(sensors):
    return [point for point, props in sensors if props["sensor_type"] == "pressure"]


def classify_leaks(leaks, year):
    """Deduplicate each category by link, retaining links that belong to both."""
    start, stop = datetime(year, 1, 1), datetime(year + 1, 1, 1)
    new, carryover = {}, {}
    for line, props in leaks:
        onset = props["start_ts"]
        if onset < stop and props["end_ts"] > start:
            category = new if onset >= start else carryover
            category[props["link_id"]] = line
    return new, carryover


def draw_network(network, year, synthetic=False):
    """Build a standalone Matplotlib figure from validated export data."""
    figure = Figure(figsize=(7.1, 5.2), layout="constrained")
    figure.get_layout_engine().set(h_pad=0.15)
    FigureCanvasAgg(figure)
    ax = figure.subplots()
    links = [line for line, _ in network["network_pipes.geojson"]]
    ax.add_collection(LineCollection(links, colors="#A0A7AD", linewidths=0.65, zorder=1))
    handles = [Line2D([], [], color="#A0A7AD", label="Network link")]

    junctions = [point for point, props in network["network_nodes.geojson"]
                 if props["node_type"] == "junction"]
    for points, label, marker, color, size, layer in (
        (junctions, "Junction", ".", "#707A83", 8, 4.5),
        (pressure_sensors(network["sensors.geojson"]), "Pressure sensor", "o", "#008361", 27, 5),
    ):
        if points:
            x, y = zip(*points)
            handles.append(ax.scatter(x, y, label=label, marker=marker, s=size,
                                      c=color, edgecolors="none", zorder=layer))

    new, carryover = classify_leaks(network["leaks.geojson"], year)
    for lines, label, color, width, style, layer in (
        (new, f"Leak started in {year}", NEW_COLOR, 3.5, "solid", 3),
        (carryover, f"Leak carried into {year}", CARRYOVER_COLOR, 1.9, (0, (3, 2)), 4),
    ):
        if lines:
            ax.add_collection(LineCollection(list(lines.values()), colors=color,
                                            linewidths=width, linestyles=style, zorder=layer))
            handles.append(Line2D([], [], label=label, color=color, linewidth=width, linestyle=style))

    for kind, marker in (("reservoir", "^"), ("tank", "s")):
        facilities = [(point, props["node_id"]) for point, props in network["network_nodes.geojson"]
                      if props["node_type"] == kind]
        if facilities:
            x, y = zip(*(point for point, _ in facilities))
            handles.append(ax.scatter(x, y, label=kind.capitalize(), marker=marker, s=48,
                                      c="#282C34", edgecolors="white", linewidths=0.7, zorder=6))
            for point, node_id in facilities:
                ax.annotate(node_id, point, xytext=(5, 5), textcoords="offset points",
                            fontsize=8, fontweight="bold", zorder=7)

    ax.autoscale_view()
    ax.margins(0.09)
    ax.set_aspect("equal", adjustable="box")
    ax.set(xlabel="Local x (EPANET units)", ylabel="Local y (EPANET units)")
    ax.tick_params(labelsize=8)
    ax.spines[["top", "right"]].set_visible(False)
    figure.legend(handles=handles, loc="outside lower center", ncols=3,
                  fontsize=8, frameon=False)
    title = f"Water distribution network | {year}"
    figure.suptitle(f"{title}\nSYNTHETIC TEST DATA" if synthetic else f"L-Town {title}",
                    fontsize=13, fontweight="bold")
    return figure


def save_map(figure, output_dir, year, synthetic, overwrite=False):
    """Save to separate paths, replacing existing files only on request."""
    if synthetic:
        output_dir = output_dir / "synthetic"
    stem = f"{'synthetic_' if synthetic else ''}network_map_{year}"
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = [output_dir / f"{stem}.{extension}" for extension in ("png", "pdf")]
    for path in paths:
        if path.is_symlink():
            raise ValueError(f"Output path is a symbolic link: {path}")
        if path.exists():
            if not path.is_file():
                raise ValueError(f"Output path is not a file: {path}")
            if not overwrite:
                raise ValueError(f"Output already exists: {path}. Use --overwrite to regenerate.")

    staged = []
    try:
        for path in paths:
            # A sibling file inherits the destination directory's ACL on Windows.
            target = path.with_name(f".{path.name}.{uuid4().hex}.tmp") if overwrite else path
            with target.open("xb") as stream:
                if overwrite:
                    staged.append((target, path))
                figure.savefig(stream, format=path.suffix[1:], dpi=300)
        for source, destination in staged:
            source.replace(destination)
    finally:
        for source, _ in staged:
            source.unlink(missing_ok=True)
    return paths


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=HERE.parent / "results")
    parser.add_argument("--output-dir", type=Path, default=HERE / "figures")
    parser.add_argument("--year", type=int, default=2019)
    parser.add_argument("--synthetic", action="store_true", help="Label and isolate synthetic outputs")
    parser.add_argument("--overwrite", action="store_true", help="Regenerate existing output figures")
    args = parser.parse_args(argv)
    if not 1 <= args.year <= 9998:
        parser.error("--year must be between 1 and 9998")
    if args.input_dir.resolve() == FIXTURES.resolve() and not args.synthetic:
        parser.error("The repository's synthetic fixtures require --synthetic")
    try:
        network = load_network(args.input_dir)
        figure = draw_network(network, args.year, args.synthetic)
        paths = save_map(figure, args.output_dir, args.year, args.synthetic, args.overwrite)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    for path in paths:
        print(path.resolve())


if __name__ == "__main__":
    main()
