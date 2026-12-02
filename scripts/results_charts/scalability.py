"""Scalability figures, from results/scalability_{sensors,frequency,volume,latency}.csv.

The three sweeps (sensors, frequency, volume) run the same pipeline (features, then fit,
then score the test year) for CUSUM and Isolation Forest while changing one thing at a
time. The night-flow baseline is not part of these experiments.

pipeline_s is feature building + fit + scoring. Threshold calibration is NOT in it. Both
detectors share the same feature step, which dominates the time, so their lines are close.
Each configuration was run once, so there are no error bars.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import NullLocator

from .common import (DETECTOR_COLORS, DETECTOR_NAMES, REFERENCE_COLOR, ResultsError, apply_style,
                     check_unique, load_csv, require_values, save_figure, to_numeric)

# Columns every sweep file needs.
SWEEP_COLUMNS = ["detector", "n_sensors", "rows", "readings", "pipeline_s",
                 "throughput_readings_per_s", "peak_mem_mb"]
SWEEP_NUMBERS = SWEEP_COLUMNS[1:]

# Points measured on different data (interpolated 1-minute data, or pressure + AMR meters)
# are drawn hollow and are not joined to the line.
SPECIAL_LABEL = "Synthetic 1-min or +AMR sensors"

# The dataset has one reading every 5 minutes; used as the time budget in the latency chart.
SAMPLING_INTERVAL_MS = 5 * 60 * 1000


# --------------------------------------------------------------------------- loading

def load_sweep(name: str, extra: list[str], results_dir: Path) -> pd.DataFrame:
    """Load one sweep file with numeric timing columns and no blanks in them."""
    df = load_csv(name, results_dir, SWEEP_COLUMNS + extra)
    df = to_numeric(df, SWEEP_NUMBERS, name)
    require_values(df, SWEEP_NUMBERS, name)
    return df


def load_sensor_sweep(results_dir: Path) -> pd.DataFrame:
    """Rows get: x (position on the axis), xlabel (tick text), special (measured on different data)."""
    file = "scalability_sensors.csv"
    df = load_sweep(file, ["sensor_set"], results_dir)
    check_unique(df, ["detector", "n_sensors", "sensor_set"], file)
    df["special"] = df["sensor_set"] != "pressure"          # 115 sensors = pressure + AMR demand meters
    df["x"] = df["n_sensors"]
    df["xlabel"] = df["n_sensors"].astype(int).astype(str)
    return df


def load_frequency_sweep(results_dir: Path) -> pd.DataFrame:
    file = "scalability_frequency.csv"
    df = load_sweep(file, ["freq_minutes", "synthetic"], results_dir)
    check_unique(df, ["detector", "freq_minutes"], file)
    if df["n_sensors"].nunique() != 1:                      # the axis assumes one sensor count
        raise ResultsError(f"{file} mixes different sensor counts.")
    df["special"] = df["synthetic"].astype(str).str.lower().eq("true")
    df = df.sort_values("rows", kind="stable").reset_index(drop=True)    # coarse sampling first
    df["x"] = df.groupby("detector").cumcount()
    df["xlabel"] = df["freq_minutes"].astype(int).astype(str) + " min"
    return df


def load_volume_sweep(results_dir: Path) -> pd.DataFrame:
    file = "scalability_volume.csv"
    df = load_sweep(file, ["volume"], results_dir)
    check_unique(df, ["detector", "volume"], file)
    if df["n_sensors"].nunique() != 1:
        raise ResultsError(f"{file} mixes different sensor counts.")
    df["special"] = False
    df = df.sort_values("rows", kind="stable").reset_index(drop=True)    # smallest data first
    df["x"] = df.groupby("detector").cumcount()
    df["xlabel"] = df["volume"]
    return df


# --------------------------------------------------------------------------- drawing helpers

def draw_series(ax, df: pd.DataFrame, ycol: str, yscale: float = 1.0) -> None:
    """One line per detector. Rows flagged 'special' are drawn as hollow points on their own."""
    special_in_legend = False
    for det, group in df.groupby("detector", sort=False):      # one sub-table per detector
        colour = DETECTOR_COLORS.get(det, "#666666")
        main = group[~group["special"]].sort_values("x")
        ax.plot(main["x"], main[ycol] * yscale, marker="o", color=colour, markersize=6, zorder=3,
                label=DETECTOR_NAMES.get(det, det), linestyle="-" if det == "cusum" else "--")
        special = group[group["special"]]
        if len(special):
            ax.plot(special["x"], special[ycol] * yscale, marker="o", markerfacecolor="white",
                    markeredgecolor=colour, markersize=8, linestyle="none", zorder=4,
                    label=None if special_in_legend else SPECIAL_LABEL)
            special_in_legend = True


def detectors_first_legend(ax, **kwargs) -> None:
    """Legend with the detector lines first and the hollow 'different data' entry last."""
    handles, labels = ax.get_legend_handles_labels()
    order = sorted(range(len(labels)), key=lambda i: labels[i] == SPECIAL_LABEL)
    ax.legend([handles[i] for i in order], [labels[i] for i in order], **kwargs)


def set_category_ticks(ax, df: pd.DataFrame) -> None:
    """Evenly spaced ticks labelled with the setting (for frequency and volume)."""
    ticks = df.drop_duplicates("x").sort_values("x")
    ax.set_xticks(ticks["x"])
    ax.set_xticklabels(ticks["xlabel"])


def set_sensor_ticks(ax, df: pd.DataFrame) -> None:
    """Log-scaled x axis with a tick at each sensor count that was measured."""
    ax.set_xscale("log")
    ticks = sorted(df["x"].unique())
    ax.set_xticks(ticks)
    ax.set_xticklabels([str(int(t)) for t in ticks])
    ax.xaxis.set_minor_locator(NullLocator())


# --------------------------------------------------------------------------- figures

def plot_sensors(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """Runtime and throughput against the number of sensors.

    Throughput is sensor readings processed per second (higher is better). The hollow
    point at 115 adds the 82 AMR demand meters to the 33 pressure sensors.
    """
    df = load_sensor_sweep(results_dir)
    apply_style()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 4.0))
    draw_series(ax1, df, "pipeline_s")
    ax1.set_yscale("log")
    ax1.set_ylabel("Pipeline runtime (s, log scale)")
    ax1.set_title("(a) Runtime")
    draw_series(ax2, df, "throughput_readings_per_s", 1e-6)
    ax2.set_ylabel("Throughput (million readings / s)")
    ax2.set_ylim(bottom=0)
    ax2.set_title("(b) Throughput")
    for ax in (ax1, ax2):
        set_sensor_ticks(ax, df)
        ax.set_xlabel("Number of sensors (log scale)")
    detectors_first_legend(ax1, loc="upper left", fontsize=9)
    fig.suptitle("Scalability with the number of sensors (60-min data, 2 years)", y=1.02)
    fig.tight_layout()
    return save_figure(fig, out_dir, "scalability_sensors", formats)


def plot_frequency_and_volume(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """Runtime against sampling frequency (a) and against the amount of data (b).

    Both panels share the y axis (33 pressure sensors). In (a) the data always spans 2 years;
    the hollow 1-minute point is interpolated from 5-minute data, so it adds rows but no new
    information. In (b) sampling is 5 minutes and the time span grows. 5 minutes over
    2 years is the same data in both panels.
    """
    freq = load_frequency_sweep(results_dir)
    volume = load_volume_sweep(results_dir)
    apply_style()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 4.0), sharey=True)
    draw_series(ax1, freq, "pipeline_s")
    set_category_ticks(ax1, freq)
    ax1.set_xlabel("Sampling interval (finer to the right)")
    ax1.set_title("(a) Sampling frequency (2 years)")
    draw_series(ax2, volume, "pipeline_s")
    set_category_ticks(ax2, volume)
    ax2.set_xlabel("Time span of data (5-min sampling)")
    ax2.set_title("(b) Data volume")
    ax1.set_yscale("log")
    ax1.set_ylabel("Pipeline runtime (s, log scale)")
    detectors_first_legend(ax1, loc="upper left", fontsize=9)
    fig.suptitle("Scalability with sampling frequency and data volume (33 pressure sensors)", y=1.02)
    fig.tight_layout()
    return save_figure(fig, out_dir, "scalability_frequency_volume", formats)


def plot_memory(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """Peak memory in the three sweeps.

    peak_mem_mb is the extra process memory (RSS, in MB) seen while a stage ran, the highest
    of the feature, fit and score stages. Feature building dominates, so the two detectors
    often have identical values and their lines overlap. Values of a few MB are noisy
    because memory is sampled every 20 ms.
    """
    sensors = load_sensor_sweep(results_dir)
    freq = load_frequency_sweep(results_dir)
    volume = load_volume_sweep(results_dir)
    apply_style()
    fig, axes = plt.subplots(1, 3, figsize=(12.0, 4.0), sharey=True)
    panels = [(sensors, "(a) Sensors (60-min data)", "Number of sensors (log scale)"),
              (freq, "(b) Sampling frequency", "Sampling interval (finer to the right)"),
              (volume, "(c) Data volume (5-min data)", "Time span of data")]
    for ax, (df, title, xlabel) in zip(axes, panels):
        draw_series(ax, df, "peak_mem_mb")
        ax.set_title(title)
        ax.set_xlabel(xlabel)
    set_sensor_ticks(axes[0], sensors)
    set_category_ticks(axes[1], freq)
    set_category_ticks(axes[2], volume)
    axes[0].set_yscale("log")
    axes[0].set_ylabel("Peak extra memory (MB, log scale)")
    detectors_first_legend(axes[0], loc="upper left", fontsize=9)
    fig.suptitle("Peak memory in the scalability experiments (overlapping lines = identical values)", y=1.02)
    fig.tight_layout()
    fig.text(0.5, -0.04, "Single run per point. Values of a few MB are noisy (memory sampled every 20 ms): "
             "read trends, not single points.", ha="center", fontsize=9)
    return save_figure(fig, out_dir, "scalability_memory", formats)


LATENCY_STAGES = {
    "features_only": "Features only",
    "cusum": "Features + CUSUM",
    "isolation_forest": "Features + Isolation Forest",
}


# A stage is coloured like its detector; the feature step alone is grey.
STAGE_COLORS = {"features_only": "#999999", "cusum": DETECTOR_COLORS["cusum"],
                "isolation_forest": DETECTOR_COLORS["isolation_forest"]}


def load_latency(results_dir: Path) -> pd.DataFrame:
    file = "scalability_latency.csv"
    cols = ["stage", "n_sensors", "per_reading_ms", "max_readings_per_s", "daily_refit_ms"]
    df = to_numeric(load_csv(file, results_dir, cols), cols[1:], file)
    require_values(df, cols[1:], file)
    check_unique(df, ["stage"], file)
    if df["n_sensors"].nunique() != 1 or df["daily_refit_ms"].nunique() != 1:
        raise ResultsError(f"{file}: n_sensors and daily_refit_ms should be the same on every row.")
    rank = {s: i for i, s in enumerate(LATENCY_STAGES)}
    return df.assign(_rank=df["stage"].map(rank).fillna(len(rank))).sort_values("_rank").drop(columns="_rank")


def plot_latency(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """Time to process one new reading of all sensors in a streaming setting (lower is better).

    Each bar is the full cost of that stage for one reading, features included, so the bars
    are not parts of one total. The dashed line is the time between readings in the data
    (5 minutes): any bar far to its left leaves plenty of headroom for real-time use.
    The model is refitted once a day; that cost is given separately in the note.
    """
    df = load_latency(results_dir)
    n_sensors = int(df["n_sensors"].iloc[0])
    refit_ms = float(df["daily_refit_ms"].iloc[0])

    apply_style()
    fig, ax = plt.subplots(figsize=(8.0, 3.6))
    for i, row in enumerate(df.itertuples()):
        y = len(df) - 1 - i                                    # first stage at the top
        ax.barh(y, row.per_reading_ms, height=0.55, zorder=2,
                color=STAGE_COLORS.get(row.stage, "#666666"))
        ax.text(row.per_reading_ms * 1.4, y, f"{row.per_reading_ms:.3g} ms  (up to {row.max_readings_per_s:,.0f} readings/s)",
                va="center", fontsize=9)
    ax.axvline(SAMPLING_INTERVAL_MS, color=REFERENCE_COLOR, linestyle="--", linewidth=1.5, zorder=3)
    ax.text(SAMPLING_INTERVAL_MS / 1.5, (len(df) - 1) / 2, "A new reading arrives\nevery 5 minutes",
            ha="right", va="center", fontsize=9)                  # labels the dashed line directly
    ax.set_yticks(range(len(df)))
    ax.set_yticklabels([LATENCY_STAGES.get(s, s) for s in reversed(list(df["stage"]))])
    ax.set_xscale("log")
    ax.set_xlim(df["per_reading_ms"].min() / 3, SAMPLING_INTERVAL_MS * 4)
    ax.set_xlabel(f"Processing time per new reading of all {n_sensors} sensors (ms, log scale)")
    ax.set_title("Streaming latency")
    ax.grid(axis="y", visible=False)
    ax.text(0.0, -0.32, f"Model refit, once a day: {refit_ms:.1f} ms", transform=ax.transAxes, fontsize=9)
    return save_figure(fig, out_dir, "scalability_latency", formats)


CHARTS = [plot_sensors, plot_frequency_and_volume, plot_memory, plot_latency]
