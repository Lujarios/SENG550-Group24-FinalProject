"""Detector comparison figures, from results/detection_metrics.csv.

The three detectors (night-flow baseline, CUSUM, Isolation Forest) were calibrated on
2018 and tested on the 19 leaks that start in 2019. A leak counts as detected if an
alarm episode starts within 7 days of the leak's start. Everything here is counted per
leak or per alarm episode, never per sensor reading.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.ticker import MaxNLocator

from .common import (DETECTOR_COLORS, DETECTOR_LABELS, REFERENCE_COLOR, ResultsError, apply_style,
                     load_csv, order_detectors, require_values, round_half_up, save_figure, to_numeric)

# Detectors were calibrated to this many false alarms per week on 2018 (the constant
# FA_BUDGET_PER_WEEK in src/leakdetect/detectors/__init__.py). Only used for a reference
# line; keep it in step with that constant.
CALIBRATION_BUDGET_PER_WEEK = 0.25


def load_metrics(results_dir: Path, numeric: list[str], text: list[str] = ()) -> pd.DataFrame:
    """Load detection_metrics.csv: a 'detector' column, the numeric columns a chart needs,
    and any text columns (kept as they are, e.g. '9/9')."""
    file = "detection_metrics.csv"
    df = load_csv(file, results_dir, ["detector", *numeric, *text])
    if df["detector"].duplicated().any():
        raise ResultsError(f"{file} lists the same detector more than once.")
    return order_detectors(to_numeric(df, numeric, file))


def bar_colors(detectors) -> list[str]:
    return [DETECTOR_COLORS.get(d, "#666666") for d in detectors]


# --------------------------------------------------------------------------- leaks detected

def plot_detector_comparison(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """Leaks detected per detector, with the chance level as a tick on each bar.

    A bar is the number of 2019 leaks detected within 7 days of their start (out of
    leaks_total). The black tick is chance_detected: how many leaks the same number of
    randomly placed alarm episodes would catch under the same rule. A bar clearly above
    its tick means the detector does better than luck.
    """
    cols = ["leaks_total", "leaks_detected", "chance_detected"]
    df = load_metrics(results_dir, cols)
    require_values(df, cols, "detection_metrics.csv")
    if df["leaks_total"].nunique() != 1:                 # all detectors must be scored on the same leaks
        raise ResultsError(f"detectors were scored on different numbers of leaks: "
                           f"{df.set_index('detector')['leaks_total'].to_dict()}")
    if (df["leaks_detected"] > df["leaks_total"]).any():
        raise ResultsError("leaks_detected is larger than leaks_total in detection_metrics.csv.")
    total = int(df["leaks_total"].iloc[0])

    apply_style()
    fig, ax = plt.subplots(figsize=(6.0, 4.2))
    x = range(len(df))
    bars = ax.bar(x, df["leaks_detected"], color=bar_colors(df["detector"]), width=0.6, zorder=2)
    ax.hlines(df["chance_detected"], [i - 0.38 for i in x], [i + 0.38 for i in x],
              colors=REFERENCE_COLOR, linewidth=2.5, zorder=3,
              label="Chance (same number of random alarms)")
    for bar, detected, chance in zip(bars, df["leaks_detected"], df["chance_detected"]):
        centre = bar.get_x() + bar.get_width() / 2
        ax.text(centre, detected / 2, f"{int(detected)} / {total}",
                ha="center", va="center", color="white", fontweight="bold")
        ax.text(centre, chance + 0.3, f"chance {chance:.1f}", ha="center", va="bottom", fontsize=9,
                bbox=dict(facecolor="white", edgecolor="none", pad=1.5, alpha=0.85))
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))     # counts are whole numbers
    ax.set_xticks(list(x))
    ax.set_xticklabels([DETECTOR_LABELS.get(d, d) for d in df["detector"]])
    ax.set_ylabel(f"Leaks detected within 7 days (of {total})")
    ax.set_ylim(0, total)
    ax.set_title("Detection performance on the 2019 test year")
    ax.legend(loc="upper left")
    return save_figure(fig, out_dir, "detector_comparison", formats)


# --------------------------------------------------------------------------- false alarms

def plot_false_alarms(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """False alarms per week in 2019, per detector.

    A false alarm is an alarm episode (alarms less than 24 h apart are merged) that does not
    detect a new leak within its window. The rate is episodes per week, a count and not a
    percentage of readings. The dashed line is the budget each detector was tuned to on
    2018; 2019 can exceed it because more leaks are active at the same time.
    """
    cols = ["false_alarms", "false_alarms_per_week"]
    df = load_metrics(results_dir, cols)
    require_values(df, cols, "detection_metrics.csv")

    apply_style()
    fig, ax = plt.subplots(figsize=(6.0, 4.2))
    bars = ax.bar(range(len(df)), df["false_alarms_per_week"], width=0.6, zorder=2,
                  color=bar_colors(df["detector"]))
    ax.axhline(CALIBRATION_BUDGET_PER_WEEK, color=REFERENCE_COLOR, linestyle="--", linewidth=1.5, zorder=3,
               label=f"2018 calibration budget ({CALIBRATION_BUDGET_PER_WEEK} / week)")
    for bar, rate, count in zip(bars, df["false_alarms_per_week"], df["false_alarms"]):
        ax.text(bar.get_x() + bar.get_width() / 2, rate + 0.01, f"{rate:.2f}\n({int(count)} episodes)",
                ha="center", va="bottom", fontsize=9)
    ax.set_xticks(range(len(df)))
    ax.set_xticklabels([DETECTOR_LABELS.get(d, d) for d in df["detector"]])
    ax.set_ylabel("False alarms per week (episodes)")
    ax.set_ylim(0, df["false_alarms_per_week"].max() * 1.3)
    ax.set_title("False-alarm rate on the 2019 test year")
    ax.legend(loc="upper left")
    return save_figure(fig, out_dir, "false_alarms", formats)


# --------------------------------------------------------------------------- detection delay

def plot_detection_delay(results_dir: Path, out_dir: Path, formats: list[str]) -> list[Path]:
    """Hours from a leak's start to the alarm that detected it.

    Delay only exists for leaks that were detected, so every detector is summarised over a
    different number of leaks (the n under each label). Bars show the median, which is not
    thrown off by a few late detections; the diamond is the mean. A detector with no
    detections gets no bar.
    """
    df = load_metrics(results_dir, ["leaks_detected", "median_delay_h", "mean_delay_h"])
    top = df[["median_delay_h", "mean_delay_h"]].max().max()

    apply_style()
    fig, ax = plt.subplots(figsize=(6.0, 4.2))
    tick_labels, mean_in_legend = [], False
    for i, row in df.iterrows():
        name = DETECTOR_LABELS.get(row["detector"], row["detector"])
        tick_labels.append(f"{name}\n(n = {int(row['leaks_detected'])} leaks)")
        if pd.isna(row["median_delay_h"]):                   # nothing detected, nothing to show
            ax.text(i, 0, "no detections", ha="center", va="bottom", fontsize=9)
            continue
        ax.bar(i, row["median_delay_h"], width=0.6, zorder=2, color=bar_colors([row["detector"]])[0])
        ax.text(i, row["median_delay_h"] + top * 0.02, f"{round_half_up(row['median_delay_h'], 1):.1f} h",
                ha="center", va="bottom", fontsize=9, fontweight="bold")
        ax.plot(i, row["mean_delay_h"], marker="D", color=REFERENCE_COLOR, markersize=7, zorder=3,
                linestyle="none", label=None if mean_in_legend else "Mean (bars show the median)")
        mean_in_legend = True
        ax.text(i + 0.1, row["mean_delay_h"], f"{round_half_up(row['mean_delay_h'], 1):.1f} h",
                ha="left", va="center", fontsize=9)
    ax.set_xticks(range(len(df)))
    ax.set_xticklabels(tick_labels)
    ax.set_ylabel("Delay from leak start to detection (hours)")
    ax.set_ylim(0, top * 1.3)
    ax.set_title("Detection delay (detected leaks only, 7-day window)")
    if mean_in_legend:
        ax.legend(loc="upper left")
    return save_figure(fig, out_dir, "detection_delay", formats)


CHARTS = [plot_detector_comparison, plot_false_alarms, plot_detection_delay]
