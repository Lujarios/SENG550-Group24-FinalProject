"""Shared paths and settings. Import from here instead of hard-coding paths."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
RESULTS_DIR = REPO_ROOT / "results"
SCHEMA_FILE = REPO_ROOT / "db" / "schema.sql"

# Downloaded by scripts/download_battledim.py
BATTLEDIM_DIR = RAW_DIR / "battledim"
NETWORK_FILE = BATTLEDIM_DIR / "L-TOWN.inp"
# Leaks of both years + sensor lists, in proper YAML (one row per leak; leaks that
# carry over from 2018 into 2019 appear once, with their 2019 end time).
DATASET_CONFIG_FILE = BATTLEDIM_DIR / "dataset_configuration.yaml"

# BattLeDIM SCADA data is sampled every 5 minutes.
BASE_FREQ_MINUTES = 5

# Train/calibrate on 2018 (historical year), evaluate on 2019.
TRAIN_YEAR = 2018
TEST_YEAR = 2019
YEARS = (TRAIN_YEAR, TEST_YEAR)

# The only leak-free stretch of data: before the first leak (p257) starts.
LEAK_FREE_START = "2018-01-01 00:00"
LEAK_FREE_END = "2018-01-08 13:25"

# SCADA file name part and unit per sensor type (units from the dataset README.txt).
SENSOR_FILES = {
    "pressure": ("Pressures", "m"),
    "flow": ("Flows", "m3/h"),
    "level": ("Levels", "m"),
    "demand": ("Demands", "L/h"),
}
