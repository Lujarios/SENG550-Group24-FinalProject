"""Plot exported leak lifetimes and detector alarm episodes on a shared time axis."""

import argparse
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.dates import DateFormatter
from matplotlib.figure import Figure
from matplotlib.lines import Line2D


HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "tests" / "fixtures"
LEAK_COLUMNS = "leak_id link_id start_ts end_ts peak_ts leak_diameter_m leak_type".split()
ALARM_COLUMNS = "episode_id start_ts end_ts n_alarm_steps leak_id outcome top_sensors detector run_id".split()
DETECTORS = {
    "threshold_baseline": "Night-flow Baseline",
    "cusum": "CUSUM",
    "isolation_forest": "Isolation Forest",
}
LEAK_STYLES = {
    "new": ("#0072B2", "solid"),
    "carryover": ("#D55E00", "dashed"),
}
ALARM_STYLES = {
    "detection": ("#007A59", "o", 0.72),
    "false_alarm": ("#963B72", "x", 0.28),
}


def load_intervals(path, columns):
    """Read a CSV export and validate the local timestamps with row-level errors."""
    try:
        frame = pd.read_csv(path, dtype="string")
    except FileNotFoundError:
        raise ValueError(f"Missing input file: {path}") from None
    except (UnicodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as error:
        raise ValueError(f"{path}: invalid CSV: {error}") from None

    missing = sorted(set(columns) - set(frame.columns))
    if missing:
        raise ValueError(f"{path}: missing required columns: {', '.join(missing)}")

    for column in ("start_ts", "end_ts", "peak_ts"):
        if column not in columns:
            continue
        raw = frame[column]
        local = raw.str.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d+)?", na=False)
        parsed = pd.to_datetime(raw.where(local), format="ISO8601", errors="coerce")
        invalid = parsed.isna()
        if column == "peak_ts":
            invalid &= raw.notna()
        if invalid.any():
            row = invalid.idxmax()
            raise ValueError(f"{path}: data row {row + 1}: invalid local timestamp in {column}: {raw[row]!r}")
        frame[column] = parsed

    reversed_interval = frame["end_ts"] < frame["start_ts"]
    if reversed_interval.any():
        raise ValueError(f"{path}: data row {reversed_interval.idxmax() + 1}: end_ts precedes start_ts")
    return frame


def load_data(input_dir):
    leaks = load_intervals(input_dir / "leak_events.csv", LEAK_COLUMNS)
    alarm_path = input_dir / "alarm_episodes.csv"
    alarms = load_intervals(alarm_path, ALARM_COLUMNS)
    for column, values in (("detector", DETECTORS), ("outcome", ALARM_STYLES)):
        invalid = ~alarms[column].isin(values)
        if invalid.any():
            row = invalid.idxmax()
            raise ValueError(f"{alarm_path}: data row {row + 1}: unsupported {column}: {alarms.at[row, column]!r}")
    return leaks, alarms


def clip_intervals(frame, year, include_points=False):
    """Select intervals overlapping the year and clip their displayed endpoints."""
    start, stop = datetime(year, 1, 1), datetime(year + 1, 1, 1)
    onset, end = frame["start_ts"], frame["end_ts"]
    active = (onset < stop) & (end > start)
    if include_points:
        active |= (onset == end) & (onset == start)
    visible = frame.loc[active].copy()
    visible["plot_start"] = visible["start_ts"].clip(lower=start)
    visible["plot_end"] = visible["end_ts"].clip(upper=stop)
    return visible


def stack_leaks(leaks, year):
    """Assign the first available sub-lane to each leak, in displayed onset order."""
    visible = clip_intervals(leaks, year).sort_values(["plot_start", "plot_end"])
    visible["category"] = "new"
    visible.loc[visible["start_ts"] < datetime(year, 1, 1), "category"] = "carryover"
    lane_ends, lanes = [], []
    for event in visible.itertuples():
        lane = next((i for i, end in enumerate(lane_ends) if end <= event.plot_start), len(lane_ends))
        if lane == len(lane_ends):
            lane_ends.append(event.plot_end)
        else:
            lane_ends[lane] = event.plot_end
        lanes.append(lane)
    return visible.assign(lane=lanes), len(lane_ends)


def draw_timeline(leaks, alarms, year, synthetic=False):
    """Draw leak lifetimes and exported alarm outcomes on aligned panels."""
    ground, n_lanes = stack_leaks(leaks, year)
    episodes = clip_intervals(alarms, year, include_points=True)
    figure = Figure(figsize=(9.5, 6.4), layout="constrained")
    FigureCanvasAgg(figure)
    panel_weights = [max(2, n_lanes) * 0.39, 0.9, 0.9, 0.9]
    # Reserve space for the footer even when many leaks overlap.
    panel_heights = [0.82 * weight / sum(panel_weights) for weight in panel_weights]
    grid = figure.add_gridspec(5, 1, height_ratios=[*panel_heights, 0.18])
    ground_ax = figure.add_subplot(grid[0])
    detector_axes = [figure.add_subplot(grid[i], sharex=ground_ax) for i in range(1, 4)]
    footer = figure.add_subplot(grid[4])
    footer.set_axis_off()
    for category, (color, style) in LEAK_STYLES.items():
        group = ground[ground["category"] == category]
        if not group.empty:
            ground_ax.hlines(group["lane"], group["plot_start"], group["plot_end"],
                             color=color, linestyle=style, linewidth=3)
    ground_ax.set_ylim(max(1, n_lanes) - 0.4, -0.6)
    ground_ax.set_ylabel("Ground-truth\nleaks", rotation=0, ha="right", va="center")

    for ax, (detector, label) in zip(detector_axes, DETECTORS.items()):
        detector_episodes = episodes[episodes["detector"] == detector]
        for outcome, (color, marker, y) in ALARM_STYLES.items():
            group = detector_episodes[detector_episodes["outcome"] == outcome]
            spans = group[group["plot_start"] != group["plot_end"]]
            if not spans.empty:
                levels = [y] * len(spans)
                ax.hlines(levels, spans["plot_start"], spans["plot_end"], color=color, linewidth=1.8)
                ax.plot(spans["plot_end"], levels, linestyle="none", marker="|",
                        color=color, markersize=5, clip_on=False)
            if not group.empty:
                ax.plot(group["plot_start"], [y] * len(group), linestyle="none", marker=marker,
                        color=color, markersize=3.6, clip_on=False)
        ax.set_ylim(0, 1)
        ax.set_ylabel(label, rotation=0, ha="right", va="center")

    for ax in (ground_ax, *detector_axes):
        ax.set_yticks([])
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="#DCE1E4", linewidth=0.7)
        ax.spines[["top", "left", "right"]].set_visible(False)
        ax.spines["bottom"].set_color("#A0A7AD")
        ax.yaxis.label.set_fontsize(9)
        ax.tick_params(axis="x", labelsize=8, length=0)
    bottom = detector_axes[-1]
    for ax in (ground_ax, *detector_axes[:-1]):
        ax.tick_params(axis="x", labelbottom=False)
    bottom.set_xlim(datetime(year, 1, 1), datetime(year + 1, 1, 1))
    bottom.xaxis.set_major_formatter(DateFormatter("%b"))
    # The right boundary is the next January, so omit its duplicate month label.
    bottom.set_xticks([datetime(year, month, 1) for month in range(1, 13)])
    bottom.set_xlabel(f"Local network time ({year})")

    handles = [
        Line2D([], [], color=LEAK_STYLES["new"][0], linewidth=3, label=f"Leak started in {year}"),
        Line2D([], [], color=LEAK_STYLES["carryover"][0], linestyle="dashed",
               linewidth=3, label="Carryover leak"),
        *(Line2D([], [], color=color, marker=marker, markersize=4, label=label)
          for label, (color, marker, _) in zip(("Detection", "False alarm"), ALARM_STYLES.values())),
    ]
    footer.legend(handles=handles, loc="upper center", ncols=4, frameon=False, fontsize=8)
    footer.text(0.5, 0.08,
                "Markers show episode starts and ticks show ends. Grouped episodes may contain gaps.\n"
                "Outcomes follow the exported evaluation. Overlap alone does not count as a detection.",
                ha="center", va="bottom", transform=footer.transAxes, fontsize=8)
    title = f"Leakage and alarm timeline | {year}"
    figure.suptitle(f"{title}\nSYNTHETIC TEST DATA" if synthetic else f"L-Town {title}",
                    fontsize=14, fontweight="bold")
    return figure


def save_timeline(figure, output_dir, year, synthetic, overwrite=False):
    """Save report or synthetic outputs with the network map's sibling staging approach."""
    if synthetic:
        output_dir = output_dir / "synthetic"
    stem = f"{'synthetic_' if synthetic else ''}alarm_timeline_{year}"
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = [output_dir / f"{stem}.{extension}" for extension in ("png", "pdf")]
    for path in paths:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Output path must be a regular file: {path}")
        if path.exists() and not overwrite:
            raise ValueError(f"Output already exists: {path}. Use --overwrite to regenerate.")

    staged = []
    try:
        for path in paths:
            # Creating the file beside its destination preserves inherited Windows ACLs.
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
        leaks, alarms = load_data(args.input_dir)
        figure = draw_timeline(leaks, alarms, args.year, args.synthetic)
        paths = save_timeline(figure, args.output_dir, args.year, args.synthetic, args.overwrite)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    for path in paths:
        print(path.resolve())


if __name__ == "__main__":
    main()
