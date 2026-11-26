# Water Distribution Network Leakage Detection using Sensor Data Analytics

SENG 550 (Scalable Data Analytics), Fall 2026, Final Group Project #27.

We build a time-series pipeline for the **BattLeDIM 2020 L-Town** benchmark (SCADA pressure, flow, tank level and AMR demand at 5-minute intervals, with labelled leak events for 2018–2019). It loads the data into **PostgreSQL**, detects leaks with a baseline, statistical methods and machine-learning methods, and evaluates detection quality, false-alarm rate, latency and scalability.

See [`docs/project-plan.md`](docs/project-plan.md) for the requirements breakdown, workstreams and deadlines.

## Repository layout

```
db/schema.sql            PostgreSQL schema (sensors, readings, leak_events, detection_runs, alarms)
scripts/                 one-off utilities (dataset download)
src/leakdetect/          the pipeline package
  config.py              shared paths and settings
  db.py                  connection + schema init
  ingest.py              raw CSV -> PostgreSQL            (Workstream A)
  clean.py, features.py  data quality, resampling, features (Workstream B)
  labels.py              ground-truth labels from leak_events
  detectors/             baseline, statistical, ML detectors (C, D)
  evaluate.py            detection metrics                 (E)
experiments/             detection benchmark + scalability sweeps (E)
notebooks/               exploration only; anything reused goes into src/
data/raw, data/processed downloaded / generated data (gitignored)
results/                 experiment outputs (gitignored)
docs/                    course requirements, plan, notes on the original setup
```

## Setup

Requires Python 3.11+ and a local PostgreSQL server.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
pip install -e .                  # makes `leakdetect` importable everywhere

copy .env.example .env            # then edit with your DB credentials (cp on macOS/Linux)
createdb water_leakage            # or create it in pgAdmin
python -m leakdetect.db --init    # test the connection + create tables

python scripts/download_battledim.py   # ~180 MB into data/raw/battledim/
```

## Data

* SCADA data: BattLeDIM dataset, Zenodo, CC BY 4.0, [doi:10.5281/zenodo.4017659](https://doi.org/10.5281/zenodo.4017659)
* Leak ground truth: [KIOS-Research/BattLeDIM](https://github.com/KIOS-Research/BattLeDIM) (EUPL 1.2)
* S. G. Vrachimis et al., "Battle of the Leakage Detection and Isolation Methods," *J. Water Resour. Plann. Manage.*, 2022, doi:10.1061/(ASCE)WR.1943-5452.0001601

## Team workflow

* Work on a branch per feature (`feat/ingest-copy`, `feat/cusum`), open a PR into `main`, and get one teammate to review.
* Each module lists an **Owner**. You demo and explain the code you own on Dec 2, so write it yourself and understand it.
* Disclose AI assistance in the commit or PR description as you go. It feeds the AI-use statement in each person's contribution appendix.
