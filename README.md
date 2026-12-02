# Water Distribution Network Leakage Detection using Sensor Data Analytics

SENG 550 (Scalable Data Analytics), Fall 2026, Final Group Project #27.

We build a time-series pipeline for the **BattLeDIM 2020 L-Town** benchmark (SCADA pressure, flow, tank level and AMR demand at 5-minute intervals, with labelled leak events for 2018–2019). It loads the data into **PostgreSQL**, detects leaks with a baseline, statistical methods and machine-learning methods, and evaluates detection quality, false-alarm rate, latency and scalability.

Team: Jessica, Luca, Youssef, CJ (Group 24).

For the in-person demo, follow [`docs/demo-walkthrough.md`](docs/demo-walkthrough.md).
The requirements breakdown is in [`docs/project-plan.md`](docs/project-plan.md).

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
scripts/                 dataset download; plot_results.py + results_charts/ (results figures and tables)
src/leakdetect/          the pipeline package
  config.py              shared paths and settings
  db.py                  connection + schema init/reset
  ingest.py              raw CSV + network -> PostgreSQL (bulk COPY)
  clean.py               loading, data-quality report, resampling
  features.py            rolling-reference residual features
  labels.py              leak events -> evaluation targets
  detectors/             threshold baseline, CUSUM, Isolation Forest
  localize.py            rank sensors at an alarm, pipe distance to leak
  evaluate.py            event-level metrics, chance level, run storage
  export.py              GeoJSON/CSV exports for visualization
  perf.py                runtime + memory measurement
experiments/
  detection_benchmark.py calibrate on 2018, test on 2019, all detectors
  scalability.py         sensors / frequency / volume / latency sweeps
  db_experiments.py      COPY vs to_sql, indexes, long vs wide, SQL vs pandas
notebooks/               exploration only; anything reused goes into src/
data/raw, data/processed downloaded / generated data (gitignored)
results/                 experiment outputs (gitignored), see docs/data-outputs.md
diagrams/                architecture + DB schema figures (scripts/ draws them into diagrams/docs/figures/)
visualizations/          network map and alarm timeline figures (see visualizations/README.md)
tests/                   tests for the results charts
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

Pipeline outputs land in `results/` (diagrams in `diagrams/docs/figures/`, results charts in `docs/figures/`; the rest described in [`docs/data-outputs.md`](docs/data-outputs.md)).
Add `--quick` to the last two for a fast smoke test, or `--only <name>` to run one part.
`python -m leakdetect.db --reset` drops and recreates all project tables.

## Data

* SCADA data: BattLeDIM dataset, Zenodo, CC BY 4.0, [doi:10.5281/zenodo.4017659](https://doi.org/10.5281/zenodo.4017659)
* Leak ground truth: [KIOS-Research/BattLeDIM](https://github.com/KIOS-Research/BattLeDIM) (EUPL 1.2)
* S. G. Vrachimis et al., "Battle of the Leakage Detection and Isolation Methods," *J. Water Resour. Plann. Manage.*, 2022, doi:10.1061/(ASCE)WR.1943-5452.0001601

Main libraries: pandas, NumPy, scikit-learn (Isolation Forest), WNTR (reads the EPANET network), NetworkX (pipe distances), SQLAlchemy + psycopg (PostgreSQL), psutil.

## Course concepts covered

Concepts from the course this project covers (for the slides and report): ETL pipeline,
SQL schema design, indexing and query optimization, statistical / ML analytics, and
performance and scalability evaluation.

## Submission and demo

**Demo ZIP (due Tue Dec 1, 11:59 PM, one per group on D2L).** The committed code
plus the `results/` outputs from the full run (so the saved results can be shown
without re-running the long experiments). `.venv`, `.env` and raw data stay out:

```bash
git archive --format=zip -o 24_SENG550_WaterLeakageDetection_Demo.zip HEAD
python -c "import zipfile,pathlib; z=zipfile.ZipFile('24_SENG550_WaterLeakageDetection_Demo.zip','a',zipfile.ZIP_DEFLATED); [z.write(p) for p in pathlib.Path('results').iterdir() if p.is_file() and p.name!='.gitkeep']"
```

**In-person demo (Wed Dec 2, ENA 305).** Run order, commands and talking points for
each part are in [`docs/demo-walkthrough.md`](docs/demo-walkthrough.md).

## AI use and external resources

Claude (Anthropic), through the Claude desktop app, was used in aid of project and code
creation, but the processes and methodologies were of the students' own design, and all
code was validated for both understanding and correctness.

It helped write and debug code across the pipeline (ingestion, cleaning and features,
the detectors, evaluation and localization, the scalability and database experiments),
the figure and diagram scripts, and the documentation. We checked its output by running
every step on the real data, comparing results with the raw files and by hand, and with
the test suites in `tests/` and `visualizations/tests/`. Each member's specific AI use
is described in their individual contribution statement in the report appendix.

External data and libraries are listed under [Data](#data).
