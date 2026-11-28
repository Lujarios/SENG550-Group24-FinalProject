"""Draws the pipeline architecture diagram (docs/figures/pipeline_architecture.png).

Owner: Youssef
"""

from __future__ import annotations

import argparse
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg") 
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

DIAGRAMS_DIR = Path(__file__).resolve().parents[1] 
REPO_ROOT = DIAGRAMS_DIR.parent

STAGES = [
    ("1  Data sources", "BattLeDIM 2020 (L-Town)", "#6B7280", [
        "SCADA CSVs, 2018 and 2019, one reading every 5 min",
        "119 sensors: 33 pressure, 3 flow, 1 tank level, 82 demand",
        "EPANET network file: 785 nodes, 909 links",
        "Ground truth: 33 labelled leaks",
    ]),
    ("2  Ingest (ETL)", "ingest.py", "#3B6FA0", [
        "Wide CSV to long rows (sensor, time, value)",
        "Bulk COPY in 500k-row chunks",
        "Indexes dropped before the load, rebuilt after",
    ]),
    ("3  Storage", "PostgreSQL, db/schema.sql", "#3B6FA0", [
        "9 tables, 25.0M readings",
        "Primary key (sensor_id, ts) and a BRIN index on ts",
        "Network, sensors, leaks and detection runs in one database",
    ]),
    ("4  Clean and features", "clean.py, features.py", "#1F8A70", [
        "Data-quality report, resampling to 60 min",
        "Pressure residual z-scores: each sensor predicted from the other 32 (ridge, rolling 14-day reference)",
        "Night-flow z-score from net inflow",
    ]),
    ("5  Detectors", "detectors/", "#7A4FA3", [
        "Night-flow threshold (baseline)",
        "CUSUM (statistical)",
        "Isolation Forest (machine learning)",
        "Thresholds calibrated on 2018 only, at 0.25 false alarms per week or fewer",
    ]),
    ("6  Evaluate and localize", "evaluate.py, localize.py", "#B7791F", [
        "Tested on the 19 leaks that start in 2019",
        "Detected = alarm within 7 days of onset, compared with chance",
        "Sensors ranked by pressure drop, pipe distance to the leak",
        "export.py writes CSV and GeoJSON to results/",
    ]),
]

EXPERIMENTS = [
    ("Database experiments", "experiments/db_experiments.py",
     "COPY vs to_sql, indexes on vs off, long vs wide storage, SQL vs pandas", 1, 2),
    ("Scalability experiments", "experiments/scalability.py",
     "Runtime, throughput and memory against sensor count, sampling frequency and data volume; per-reading latency", 3, 5),
]

BOX_W = 3.0
GAP = 0.55
PAD = 0.16
WRAP = 28         
LINE_H = 0.235    
TITLE_H = 0.78    


def wrap_points(points: list[str]) -> list[str]:
    """Wrap every bullet point and return the lines with a hanging indent."""
    lines: list[str] = []
    for point in points:
        wrapped = textwrap.wrap(point, WRAP - 2)
        lines += ["• " + wrapped[0]] + ["   " + w for w in wrapped[1:]]
        lines.append("") 
    return lines[:-1]


def stage_x(i: int) -> float:
    return i * (BOX_W + GAP)


def draw(out_path: Path) -> None:
    bodies = [wrap_points(points) for *_, points in STAGES]
    body_h = max(sum(LINE_H if ln else LINE_H / 2 for ln in b) for b in bodies) + 2 * PAD
    box_h = TITLE_H + body_h
    total_w = stage_x(len(STAGES) - 1) + BOX_W

    exp_top = -box_h - 1.05      
    exp_h = 1.25
    feedback_y = 0.55       

    fig, ax = plt.subplots(figsize=(total_w * 0.80, (box_h + exp_h + 2.3) * 0.80))

    for i, (title, module, color, _) in enumerate(STAGES):
        x = stage_x(i)
        ax.add_patch(FancyBboxPatch((x, -box_h), BOX_W, box_h, boxstyle="round,pad=0,rounding_size=0.08",
                                    facecolor="white", edgecolor=color, linewidth=1.4, zorder=2))
        ax.add_patch(FancyBboxPatch((x, -TITLE_H), BOX_W, TITLE_H, boxstyle="round,pad=0,rounding_size=0.08",
                                    facecolor=color, edgecolor=color, linewidth=1.4, zorder=3))
        ax.text(x + PAD, -0.27, title, color="white", fontsize=10, fontweight="bold",
                ha="left", va="center", zorder=4)
        ax.text(x + PAD, -0.57, module, color="white", fontsize=7.6, family="monospace",
                ha="left", va="center", zorder=4)

        y = -TITLE_H - PAD
        for line in bodies[i]:
            step = LINE_H if line else LINE_H / 2
            ax.text(x + PAD, y - step / 2, line, fontsize=7.9, color="#111827",
                    ha="left", va="center", zorder=4)
            y -= step

        if i < len(STAGES) - 1: 
            ax.annotate("", xy=(x + BOX_W + GAP - 0.04, -box_h / 2), xytext=(x + BOX_W + 0.04, -box_h / 2),
                        arrowprops=dict(arrowstyle="-|>", color="#374151", linewidth=1.6, mutation_scale=14))

    x_from = stage_x(5) + BOX_W / 2
    x_to = stage_x(2) + BOX_W / 2
    ax.plot([x_from, x_from, x_to], [0, feedback_y, feedback_y], color="#B7791F", linewidth=1.3, zorder=1)
    ax.annotate("", xy=(x_to, 0.02), xytext=(x_to, feedback_y),
                arrowprops=dict(arrowstyle="-|>", color="#B7791F", linewidth=1.3, mutation_scale=12))
    ax.text((x_from + x_to) / 2, feedback_y + 0.16,
            "every run stored back: detection_runs, alarms, alarm_episodes",
            fontsize=8, color="#8A5A12", ha="center", va="center")

    for title, script, text, first, last in EXPERIMENTS:
        x0, x1 = stage_x(first), stage_x(last) + BOX_W
        ax.plot([x0 + 0.2, x0 + 0.2, x1 - 0.2, x1 - 0.2],
                [-box_h - 0.18, -box_h - 0.45, -box_h - 0.45, -box_h - 0.18],
                color="#9CA3AF", linewidth=1.1, zorder=1)
        ax.plot([(x0 + x1) / 2] * 2, [-box_h - 0.45, exp_top], color="#9CA3AF", linewidth=1.1, zorder=1)
        ax.add_patch(FancyBboxPatch((x0, exp_top - exp_h), x1 - x0, exp_h,
                                    boxstyle="round,pad=0,rounding_size=0.08", facecolor="#F3F4F6",
                                    edgecolor="#9CA3AF", linewidth=1.1, linestyle=(0, (4, 2)), zorder=2))
        cx = (x0 + x1) / 2
        ax.text(cx, exp_top - 0.27, title, fontsize=9.5, fontweight="bold", color="#111827",
                ha="center", va="center", zorder=4)
        ax.text(cx, exp_top - 0.53, script, fontsize=7.6, family="monospace", color="#4B5563",
                ha="center", va="center", zorder=4)
        wrapped = "\n".join(textwrap.wrap(text, int((x1 - x0) * 11.5)))
        ax.text(cx, exp_top - 0.92, wrapped, fontsize=7.9, color="#111827",
                ha="center", va="center", linespacing=1.35, zorder=4)

    ax.set_xlim(-0.3, total_w + 0.3)
    ax.set_ylim(exp_top - exp_h - 0.2, feedback_y + 0.45)
    ax.set_aspect("equal")
    ax.axis("off")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw the diagram")
    parser.add_argument("--out", type=Path, default=DIAGRAMS_DIR / "docs" / "figures" / "pipeline_architecture.png")
    args = parser.parse_args()
    draw(args.out)
    print(f"Saved {args.out} ({len(STAGES)} stages, {len(EXPERIMENTS)} experiment groups)")

if __name__ == "__main__":
    main()
