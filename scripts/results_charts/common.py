"""Shared helpers: reading and checking the result CSVs, one look for every figure, saving.

Every chart and table gets its numbers from a CSV column. If a file or column is
missing, the loader raises ResultsError with a message that says what to do, and the
runner skips that chart and carries on with the others.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import matplotlib

matplotlib.use("Agg")                      # draw straight to files, no window needed
import matplotlib.pyplot as plt
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_DIR = REPO_ROOT / "results"        # experiment output (not in git)
FIGURES_DIR = REPO_ROOT / "docs" / "figures"
TABLES_DIR = REPO_ROOT / "docs" / "tables"

# Quick mode reads the *_quick.csv files written by `--quick` experiment runs. Those
# runs use small grids, so every figure made in this mode is watermarked and saved
# under a different name and can never overwrite a figure from the full results.
QUICK = False


def set_quick(flag: bool) -> None:
    global QUICK
    QUICK = flag


# Detector names, in the order they always appear, with a short label and a fixed colour
# (Okabe-Ito palette, readable for colour-blind viewers).
DETECTOR_ORDER = ["threshold_baseline", "cusum", "isolation_forest"]
DETECTOR_NAMES = {
    "threshold_baseline": "Night-flow baseline",
    "cusum": "CUSUM",
    "isolation_forest": "Isolation Forest",
}
# Same names split over two lines, for the x-axis of bar charts.
DETECTOR_LABELS = {
    "threshold_baseline": "Night-flow\nbaseline",
    "cusum": "CUSUM",
    "isolation_forest": "Isolation\nForest",
}
DETECTOR_COLORS = {
    "threshold_baseline": "#999999",
    "cusum": "#0072B2",
    "isolation_forest": "#D55E00",
}
REFERENCE_COLOR = "#000000"                # chance level, budgets, mean markers


class ResultsError(Exception):
    """A results file is missing, empty, or does not have what a chart needs."""


# --------------------------------------------------------------------------- reading

def load_csv(name: str, results_dir: Path = RESULTS_DIR, required: list[str] | None = None) -> pd.DataFrame:
    """Read results/<name> and make sure it is usable.

    `required` lists the columns the caller needs. Raises ResultsError if the file is
    missing, has a header but no rows, or lacks one of those columns. In quick mode the
    scalability and database files are read from their *_quick.csv versions.
    """
    if QUICK and name.startswith(("scalability_", "db_")):
        name = name.replace(".csv", "_quick.csv")
    path = Path(results_dir) / name
    if not path.exists():
        raise ResultsError(
            f"{path} not found. Get the results/ folder from the person who ran the "
            f"experiments, or run the experiment scripts (see the README, 'Run everything')."
        )
    df = pd.read_csv(path)
    if df.empty:
        raise ResultsError(f"{name} has a header but no rows.")
    missing = [c for c in (required or []) if c not in df.columns]
    if missing:
        raise ResultsError(f"{name} is missing columns {missing}. It has: {list(df.columns)}")
    return df


def to_numeric(df: pd.DataFrame, columns: list[str], file: str) -> pd.DataFrame:
    """Convert columns to numbers. Blank cells become NaN; text that is not a number is an error."""
    df = df.copy()
    for col in columns:
        converted = pd.to_numeric(df[col], errors="coerce")
        if (converted.isna() & df[col].notna()).any():
            raise ResultsError(f"{file}: column '{col}' has non-numeric values.")
        df[col] = converted
    return df


def require_values(df: pd.DataFrame, columns: list[str], file: str) -> None:
    """Fail if any of the columns has a blank cell (used where a blank would mean a lost measurement)."""
    if df[columns].isna().any().any():
        raise ResultsError(f"{file}: blank values in {columns}.")


def check_unique(df: pd.DataFrame, keys: list[str], file: str) -> None:
    """Each combination of `keys` must appear once; a repeat would draw two runs as one line."""
    repeated = df[df.duplicated(keys, keep=False)]
    if len(repeated):
        raise ResultsError(f"{file}: the same configuration appears more than once for {keys}: "
                           f"{repeated[keys].drop_duplicates().to_dict('records')}")


def round_half_up(value: float, decimals: int) -> float:
    """Round a value, with exact halves going up (26.25 -> 26.3).

    Python's own formatting rounds exact halves to the even digit (26.25 -> 26.2), which
    would disagree with how the same number is usually written in a report.
    """
    step = Decimal(1).scaleb(-decimals)
    return float(Decimal(repr(float(value))).quantize(step, rounding=ROUND_HALF_UP))


def fixed(series: pd.Series, decimals: int) -> pd.Series:
    """Format numbers with a fixed number of decimals (0.4 -> '0.40'); blanks stay blank."""
    return series.map(lambda v: pd.NA if pd.isna(v) else f"{round_half_up(v, decimals):.{decimals}f}")


def order_detectors(df: pd.DataFrame) -> pd.DataFrame:
    """Put rows in DETECTOR_ORDER; detectors that are not in the list go last, in file order."""
    rank = {d: i for i, d in enumerate(DETECTOR_ORDER)}
    return (df.assign(_rank=df["detector"].map(rank).fillna(len(rank)))
              .sort_values("_rank", kind="stable").drop(columns="_rank").reset_index(drop=True))


# --------------------------------------------------------------------------- drawing

def apply_style() -> None:
    """One style for all figures: readable at slide size and when shrunk into a report column."""
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.size": 11,
        "axes.titlesize": 12,
        "axes.labelsize": 11,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.alpha": 0.3,
        "legend.frameon": False,
        "savefig.dpi": 300,
    })


def save_figure(fig: plt.Figure, out_dir: Path, stem: str, formats: list[str]) -> list[Path]:
    """Write fig as <stem>.<format> for each format and return the paths."""
    if QUICK:
        stem += "_quick"
        fig.text(0.99, 0.01, "QUICK RUN: reduced experiment sizes", ha="right", va="bottom",
                 fontsize=8, color="#B00020")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for fmt in formats:
        path = out_dir / f"{stem}.{fmt}"
        fig.savefig(path, bbox_inches="tight", facecolor="white")
        paths.append(path)
    plt.close(fig)
    return paths
