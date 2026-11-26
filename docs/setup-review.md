# How this repo relates to the original setup

The first project setup (shared as `water-leakage-detection.zip`) was reviewed when this repo was initialized. Its raw source files are kept unchanged in [`legacy-setup/`](legacy-setup/) for reference. The repo was then rebuilt from the course requirements rather than on top of that base. This note records where the two line up and what changed, and why.

## Where we kept the same direction

| Original setup | This repo |
|---|---|
| Python + **PostgreSQL** via SQLAlchemy and `psycopg` | Same stack |
| DB credentials in `.env` (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`) | Same variable names, so an existing `.env` still works |
| `database/connection.py` connection test | Same approach in `src/leakdetect/db.py`, now reusable (`get_engine()`) and able to create the schema (`--init`) |
| Tables for sensors and readings with time indexes | Kept the idea: `sensors` + `readings` with time indexing |
| Folders for data, experiments, notebooks, results and an ETL / anomaly-detection / scalability split | Same split, mapped to owned workstreams |
| `.gitignore` excluding `.venv`, `.env`, generated data and results | Kept, extended |

## What changed and why

| Area | Original | Now | Why |
|---|---|---|---|
| Data source | `generate_data.py`: 10 sensors, 1,000 rows, independent random 5% leak flags | **BattLeDIM 2020 L-Town** public benchmark | Real leak events that last over time (abrupt and incipient), a credible ground truth, two years of 5-minute data. Random per-row flags can't test detection delay or false alarms meaningfully. |
| Readings table | Wide row: pressure, flow, consumption per row, plus a `leak_label` column | **Long format** `(sensor_id, ts, value)`; labels moved to a separate `leak_events` table | BattLeDIM sensors measure one quantity each, and long format scales with sensor count. Leaks are events with start and end times, not per-reading flags. |
| Indexes | B-tree on `timestamp`, plus `(sensor_id, timestamp)` | PK `(sensor_id, ts)` + BRIN on `ts` | BRIN suits append-only time series; index choice becomes a benchmarked experiment. |
| Results tracking | (none) | `detection_runs` + `alarms` tables | Every reported number traces back to a run (reproducibility). |
| `requirements.txt` | Full `pip freeze` (~120 packages, UTF-16 encoded, Windows-only and Jupyter packages) | Short list of direct dependencies, UTF-8 | UTF-16 can break `pip install -r`; `pywinpty` fails on macOS/Linux; a short list is easier to maintain. |
| Layout | `src/*.py` scripts + `database/` | Installable package `src/leakdetect/` + `db/schema.sql` | Modules import each other cleanly; each module has a named owner for the demo. |
| `query.sql` | Duplicate of `schema.sql` | Removed | Duplicate. |
| `.venv/` inside the zip | Included (~230 MB) | Never committed | Environments are machine-specific; everyone runs `pip install -r requirements.txt`. |

## Not carried over

The empty placeholders (`README.md`, `.env.example`, `etl_pipeline.py`, `anomaly_detection.py`, `scalability_tests.py`), the generated `data/raw/sensor_data.csv` (reproducible from `legacy-setup/src/generate_data.py`) and the original `.env` (contains personal credentials).
