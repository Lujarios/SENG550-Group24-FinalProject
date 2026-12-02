"""Make the results figures and tables from the experiment CSVs in results/.

Reads the CSV files the experiments write to results/ (nothing is recomputed), checks them,
and writes figures to docs/figures/ and tables to docs/tables/. A chart whose input file is
missing or malformed is skipped with a message; the rest are still made.

Usage:
    python scripts/plot_results.py                       # all figures and tables
    python scripts/plot_results.py --only detection      # one group: detection, scalability, database, tables
    python scripts/plot_results.py --format png pdf      # also write vector PDFs for the report
    python scripts/plot_results.py --quick               # use the *_quick.csv files (small test runs)
    python scripts/plot_results.py --results-dir D:\\copy\\of\\results

Exit code is 0 if everything was made, 1 if anything was skipped.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from results_charts import common, database, detection, scalability, tables

GROUPS = {
    "detection": detection.CHARTS,
    "scalability": scalability.CHARTS,
    "database": database.CHARTS,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="+", choices=[*GROUPS, "tables"], default=[*GROUPS, "tables"])
    parser.add_argument("--results-dir", type=Path, default=common.RESULTS_DIR)
    parser.add_argument("--figures-dir", type=Path, default=common.FIGURES_DIR)
    parser.add_argument("--tables-dir", type=Path, default=common.TABLES_DIR)
    parser.add_argument("--format", nargs="+", default=["png"], choices=["png", "pdf", "svg"], dest="formats")
    parser.add_argument("--quick", action="store_true", help="read the *_quick.csv experiment files")
    args = parser.parse_args(argv)

    common.set_quick(args.quick)
    skipped = 0

    def run(label, make):
        nonlocal skipped
        try:
            paths = make()
            print(f"OK    {label}: {', '.join(str(p) for p in paths)}")
        except common.ResultsError as err:               # skip this one, keep going
            skipped += 1
            print(f"SKIP  {label}: {err}", file=sys.stderr)

    for group in args.only:
        if group == "tables":
            for name, build in tables.TABLES.items():
                run(f"table {name}",
                    lambda build=build, name=name: tables.write_table(build(args.results_dir), name, args.tables_dir))
        else:
            for chart in GROUPS[group]:
                run(chart.__name__,
                    lambda chart=chart: chart(args.results_dir, args.figures_dir, args.formats))
    return 1 if skipped else 0


if __name__ == "__main__":
    raise SystemExit(main())
