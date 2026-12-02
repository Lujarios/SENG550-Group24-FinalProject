# Water Distribution Network Leakage Detection using Sensor Data Analytics

SENG 550 (Scalable Data Analytics), Fall 2026, Final Group Project #27.

We build a time-series pipeline for the **BattLeDIM 2020 L-Town** benchmark (SCADA pressure, flow, tank level and AMR demand at 5-minute intervals, with labelled leak events for 2018–2019). It loads the data into **PostgreSQL**, detects leaks with a baseline, statistical methods and machine-learning methods, and evaluates detection quality, false-alarm rate, latency and scalability.

See [`docs/project-plan.md`](docs/project-plan.md) for the requirements breakdown, workstreams and deadlines.

## Project status (Nov 27)

**Code: complete.** Ingest, cleaning, features, the three detectors, evaluation,
localization, scalability sweeps and database experiments all run end to end, and
`results/` holds a full run (detection on Nov 26, scalability + DB on Nov 27).

**Still to do (teammates):** figures, diagrams and slides from the outputs below
(see [Team handoff](#team-handoff)). **Then:** freeze `main`, build the demo ZIP and
submit by **Tue Dec 1, 11:59 PM** (see [Submission and demo](#submission-and-demo)).

## How the pipeline works

```
BattLeDIM CSVs + L-TOWN.inp
   │  ingest.py        bulk COPY, long format (sensor_id, ts, value)
   ▼
PostgreSQL  (db/schema.sql: network, sensors, readings, leak_events, detection runs)
   │  clean.py         quality report, resample 5 min → 1 h
   ▼
features.py            each pressure sensor predicted from the other 32 (ridge, rolling
   │                   14-day reference) → residual z-scores; night-flow z-score
   ▼
detectors/             threshold baseline (night flow) · CUSUM · Isolation Forest
   │                   threshold calibrated on 2018 to ≤ 0.25 false alarms/week
   ▼
evaluate.py            alarms → episodes → matched to 2019 leak onsets (7-day window),
localize.py            chance level, delay; top sensors → pipe distance to the leak
   ▼
results/ (CSV, GeoJSON) + detection_runs / alarms / alarm_episodes tables
```

Three ideas carry the whole design (details and evidence in `docs/findings.md`):

1. **Score leak onsets, not "is a leak active".** Most leaks are never repaired, so
   95% of 2019 lies inside some leak; a leak counts as detected only if an alarm
   starts within 7 days of its onset, and every result is compared with chance.
2. **"Normal" is always the last 14 days**, so a new leak shows up as a step change
   and then becomes the new normal, as it would for a real utility.
3. **Train on 2018, test on 2019, never mix them.** The only tuned value per
   detector is its alarm threshold, chosen on 2018 alone.

## Results so far (2019 test year, 19 leaks)

From `results/detection_metrics.csv`:

| Detector | Leaks detected | Chance | False alarms / week | Precision | Recall | F1 | Median delay | Abrupt / incipient | Top sensor → leak (median) | Random sensor |
|---|---|---|---|---|---|---|---|---|---|---|
| Threshold baseline (night flow) | 9 | 7.0 | 0.27 | 0.39 | 0.47 | 0.43 | 14.6 h | 6/9 · 3/10 | 537 m | 1,379 m |
| CUSUM | **14** | 11.5 | 0.65 | 0.29 | **0.74** | 0.42 | **5.3 h** | **9/9** · 5/10 | **448 m** | 1,398 m |
| Isolation Forest | 13 | 9.1 | 0.40 | 0.38 | 0.68 | **0.49** | 26.3 h | 6/9 · **7/10** | 573 m | 1,477 m |

- CUSUM catches every abrupt leak and alarms fastest; Isolation Forest is best on
  slow (incipient) leaks and has the best F1. All three beat chance, but not by a
  wide margin: a typical leak moves pressure ~10× less than normal daily swings
  (`findings.md` #11).
- Database (`results/db_*.csv`): an index turns a one-sensor, one-week query from
  ~990 ms into ~1 ms; COPY loads several times faster than `to_sql`; the long
  layout (25M rows) takes ~2.1 GB vs ~120 MB for one-row-per-timestamp wide.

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
[`docs/data-outputs.md`](docs/data-outputs.md) (every output file and table),
[`docs/results-charts.md`](docs/results-charts.md) (results figures and how to read them).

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
python scripts/plot_results.py               # results charts + tables -> docs/figures, docs/tables (~20 s)
```

All outputs land in `results/` (figures in `diagrams/docs/figures/`; the rest described in [`docs/data-outputs.md`](docs/data-outputs.md)).
Add `--quick` to the last two for a fast smoke test, or `--only <name>` to run one part.
`python -m leakdetect.db --reset` drops and recreates all project tables.

## Data

* SCADA data: BattLeDIM dataset, Zenodo, CC BY 4.0, [doi:10.5281/zenodo.4017659](https://doi.org/10.5281/zenodo.4017659)
* Leak ground truth: [KIOS-Research/BattLeDIM](https://github.com/KIOS-Research/BattLeDIM) (EUPL 1.2)
* S. G. Vrachimis et al., "Battle of the Leakage Detection and Isolation Methods," *J. Water Resour. Plann. Manage.*, 2022, doi:10.1061/(ASCE)WR.1943-5452.0001601

Main libraries: pandas, NumPy, scikit-learn (Isolation Forest), WNTR (reads the EPANET network), NetworkX (pipe distances), SQLAlchemy + psycopg (PostgreSQL), psutil.

## Team handoff

`results/` is **not in git**. Get the zipped folder from Luca (or run the pipeline).
Every file and column is described in [`docs/data-outputs.md`](docs/data-outputs.md);
read its "Read this first" box before plotting (coordinates are network units, not
lat/long; use the files without `_quick`). Put finished figures in `docs/figures/`
on your own branch and open a PR into `main`.

| Who | Deliverable | Inputs |
|---|---|---|
| Jessica | Network map: pipes, sensors, 2019 leak pipes. Alarm timeline: each detector's alarm episodes against the true leak periods. | `network_pipes.geojson`, `network_nodes.geojson`, `sensors.geojson`, `leaks.geojson`; `alarm_episodes.csv`, `leak_events.csv` (2019 rows) |
| CJ | Detector comparison chart (with `chance_detected` as a reference mark) and table. Scalability plots: runtime / memory vs sensor count, frequency and data size. Database charts: COPY vs `to_sql`, indexes on/off, long vs wide. | `detection_metrics.csv`; `scalability_sensors.csv`, `scalability_frequency.csv`, `scalability_volume.csv`, `scalability_latency.csv`; `db_ingest.csv`, `db_queries.csv`, `db_storage.csv`, `db_sql_vs_pandas.csv` |
| Youssef | Pipeline / architecture diagram (see [How the pipeline works](#how-the-pipeline-works)), DB schema diagram, first slide outline. | `db/schema.sql`; this README; `docs/findings.md` (lessons learned = talking points); `docs/ml-notes.md` (methods) |

Concepts from the course this project covers (for the slides and report): ETL pipeline,
SQL schema design, indexing and query optimization, statistical / ML analytics, and
performance and scalability evaluation.

## Submission and demo

**Demo ZIP (due Tue Dec 1, 11:59 PM, one per group on D2L).** Build it from the
committed code so `.venv`, `.env`, raw data and `results/` stay out:

```bash
git checkout main && git pull
git archive --format=zip -o 24_SENG550_WaterLeakageDetection_Demo.zip HEAD
```

**In-person demo (Wed Dec 2, ENA 305).** Each person runs and explains the code they
own. Luca's run order with PostgreSQL already loaded (skip ingest, it takes minutes):

```bash
python -m leakdetect.clean                          # data quality
python experiments/detection_benchmark.py           # 2018 → 2019, prints the comparison
python experiments/scalability.py --quick           # smaller sweep grids
python experiments/db_experiments.py --quick        # COPY vs to_sql, indexes, long vs wide
```

The report (IEEE PDF), slides (PPTX) and recorded video are due Fri Dec 4. Each
person's contribution statement includes their AI use; Luca's log is at the end of
`docs/ml-notes.md`.

## Team workflow

* Work on a branch per feature (`feature/network-map`, `feature/results-charts`), open a PR into `main`, and get one teammate to review.
* Each module lists an **Owner**. You demo and explain the code you own on Dec 2, so write it yourself and understand it.
* Disclose AI assistance in the commit or PR description as you go. It feeds the AI-use statement in each person's contribution appendix.
