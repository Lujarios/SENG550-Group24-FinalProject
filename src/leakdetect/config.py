"""Shared paths and settings. Import from here instead of hard-coding paths."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
RESULTS_DIR = REPO_ROOT / "results"
SCHEMA_FILE = REPO_ROOT / "db" / "schema.sql"

# BattLeDIM SCADA data is sampled every 5 minutes.
BASE_FREQ_MINUTES = 5

# Train on 2018 (historical year, leaks known), evaluate on 2019.
TRAIN_YEAR = 2018
TEST_YEAR = 2019
