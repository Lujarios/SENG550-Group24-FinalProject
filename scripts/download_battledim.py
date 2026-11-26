"""Download the BattLeDIM 2020 (L-Town) dataset into data/raw/.

Sources (cite both in the report):
  * SCADA data, Zenodo, CC BY 4.0, DOI 10.5281/zenodo.4017659
  * Leak ground truth, KIOS-Research/BattLeDIM on GitHub (EUPL 1.2)
  S. G. Vrachimis et al., "Battle of the Leakage Detection and Isolation Methods,"
  J. Water Resour. Plann. Manage., 2022, doi:10.1061/(ASCE)WR.1943-5452.0001601

Skips the .xlsx copies and L-TOWN_Real.inp (~180 MB) since the CSVs hold the same data.
Re-running skips files that already exist.

Usage:  python scripts/download_battledim.py
"""

import sys
from pathlib import Path

import requests

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "battledim"

ZENODO = "https://zenodo.org/records/4017659/files/{name}?download=1"
ZENODO_FILES = [
    "README.txt",
    "dataset_configuration.yaml",
    "L-TOWN.inp",
    "2018_Fixed_Leakages_Report.txt",
    *[f"{year}_{kind}.csv" for year in (2018, 2019)
      for kind in ("SCADA_Pressures", "SCADA_Flows", "SCADA_Levels", "SCADA_Demands", "Leakages")],
]

GITHUB = "https://raw.githubusercontent.com/KIOS-Research/BattLeDIM/master/{path}"
GITHUB_FILES = {
    # 14 leaks active during 2018 (historical / training year)
    "leaks_2018.yaml": "Dataset%20Generator/dataset_configuration_historical.yalm",
    # 23 leaks active during 2019 (evaluation year; 4 carry over from 2018)
    "leaks_2019.yaml": "Scoring%20Algorithm/competition_data/leakages_info.yalm",
}


def fetch(url: str, dest: Path) -> None:
    if dest.exists():
        print(f"  skip  {dest.name} (exists)")
        return
    print(f"  get   {dest.name}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
    tmp.replace(dest)


def main() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    failures = []
    jobs = [(ZENODO.format(name=n), RAW_DIR / n) for n in ZENODO_FILES]
    jobs += [(GITHUB.format(path=p), RAW_DIR / n) for n, p in GITHUB_FILES.items()]
    for url, dest in jobs:
        try:
            fetch(url, dest)
        except requests.RequestException as err:
            failures.append(dest.name)
            print(f"  FAIL  {dest.name}: {err}")
    print(f"\nDone. Files in {RAW_DIR}")
    if failures:
        print(f"{len(failures)} file(s) failed: {', '.join(failures)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
