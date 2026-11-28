# Water Distribution Network Leakage Detection using Sensor Data Analytics

SENG 550 (Scalable Data Analytics), Fall 2026, Final Group Project #27.

We build a time-series pipeline for the **BattLeDIM 2020 L-Town** benchmark (SCADA pressure, flow, tank level and AMR demand at 5-minute intervals, with labelled leak events for 2018–2019). It loads the data into **PostgreSQL**, detects leaks with a baseline, statistical methods and machine-learning methods, and evaluates detection quality, false-alarm rate, latency and scalability.

See [`docs/project-plan.md`](docs/project-plan.md) for the requirements breakdown, workstreams and deadlines.

## Repository layout

```
db/schema.sql            PostgreSQL schema (network, sensors, readings, leaks, detection runs/alarms)
scripts/                 one-off utilities (dataset download)
src/leakdetect/          the pipeline package
  config.py              shared paths and settings
  db.py                  connection + schema init/reset
  ingest.py              raw CSV + network -> PostgreSQL (bulk COPY)      (Workstream A)
  clean.py               loading, data-quality report, resampling          (B)
  features.py            rolling-reference residual features              (B)
  labels.py              leak events -> evaluation targets
  detectors/             threshold baseline, CUSUM, Isolation Forest       (C, D)
  localize.py            rank sensors at an alarm, pipe distance to leak   (D)
  evaluate.py            event-level metrics, chance level, run storage    (E)
  export.py              GeoJSON/CSV exports for visualization             (E)
  perf.py                runtime + memory measurement                      (E)
experiments/
  detection_benchmark.py calibrate on 2018, test on 2019, all detectors    (E)
  scalability.py         sensors / frequency / volume / latency sweeps     (E)
  db_experiments.py      COPY vs to_sql, indexes, long vs wide, SQL vs pandas (E)
notebooks/               exploration only; anything reused goes into src/
data/raw, data/processed downloaded / generated data (gitignored)
results/                 experiment outputs (gitignored), see docs/data-outputs.md
diagrams/                architecture + DB schema figures (scripts/ draws them into docs/figures/)
docs/                    requirements, plan, method notes, findings, output formats
```

Key docs: [`docs/ml-notes.md`](docs/ml-notes.md) (methods and why),
[`docs/findings.md`](docs/findings.md) (lessons learned, with evidence),
[`docs/data-outputs.md`](docs/data-outputs.md) (every output file and table).

## Setup

Requires Python 3.10+ and PostgreSQL 14+ (the SQL uses `date_bin`).

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
pip install -e .                  # installs this repo as the `leakdetect` package (editable)

copy .env.example .env            # then put your PostgreSQL password in it (cp on macOS/Linux / Git Bash)
createdb -U postgres water_leakage   # or create the database in pgAdmin
python -m leakdetect.db --init    # test the connection + create tables

python scripts/download_battledim.py   # ~180 MB into data/raw/battledim/
```

## Run everything

From the repo root with the venv active. Times are from a Windows laptop / a 2-CPU VM.

```bash
python -m leakdetect.ingest                 # load all data into PostgreSQL       (~2-6 min)
python -m leakdetect.clean                  # data-quality report                  (~10 s)
python experiments/detection_benchmark.py   # detectors 2018 -> 2019, stores runs  (~1 min)
python -m leakdetect.export                 # GeoJSON + CSV for visualization      (~10 s)
python experiments/scalability.py           # scalability sweeps                   (~15-30 min)
python experiments/db_experiments.py        # database experiments                 (~10-20 min)
python diagrams/scripts/make_pipeline_diagram.py   # architecture figure          (~5 s)
python diagrams/scripts/make_schema_diagram.py     # DB schema figure, reads db/schema.sql (~5 s)
```

All outputs land in `results/` (figures in `diagrams/docs/figures/`; the rest described in [`docs/data-outputs.md`](docs/data-outputs.md)).
Add `--quick` to the last two for a fast smoke test, or `--only <name>` to run one part.
`python -m leakdetect.db --reset` drops and recreates all project tables.

## Data

* SCADA data: BattLeDIM dataset, Zenodo, CC BY 4.0, [doi:10.5281/zenodo.4017659](https://doi.org/10.5281/zenodo.4017659)
* Leak ground truth: [KIOS-Research/BattLeDIM](https://github.com/KIOS-Research/BattLeDIM) (EUPL 1.2)
* S. G. Vrachimis et al., "Battle of the Leakage Detection and Isolation Methods," *J. Water Resour. Plann. Manage.*, 2022, doi:10.1061/(ASCE)WR.1943-5452.0001601

Main libraries: pandas, NumPy, scikit-learn (Isolation Forest), WNTR (reads the EPANET network), NetworkX (pipe distances), SQLAlchemy + psycopg (PostgreSQL), psutil.

## Team workflow

* Work on a branch per feature (`feat/ingest-copy`, `feat/cusum`), open a PR into `main`, and get one teammate to review.
* Each module lists an **Owner**. You demo and explain the code you own on Dec 2, so write it yourself and understand it.
* Disclose AI assistance in the commit or PR description as you go. It feeds the AI-use statement in each person's contribution appendix.
