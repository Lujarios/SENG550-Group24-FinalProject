# Demo walkthrough (Wed Dec 2, ENA 305, 15 min max)

The TA wants: the project and its goal, each member's contribution %, then each person
runs and explains their part (**what** it does, **why** we chose it, **how** it works),
plus AI and external-resource disclosure. No slides.

Parts run in pipeline order because each one uses the output of the one before.

| Part | Presenter | Area | Time |
|---|---|---|---|
| 0 | Anyone | Intro, flowchart, contributions, disclosure | ~1.5 min |
| 1 | Jessica | Ingestion + database (ETL), network map | ~3 min |
| 2 | Luca | Cleaning + features | ~3 min |
| 3 | Youssef | Detectors + benchmark, architecture/schema diagrams | ~3 min |
| 4 | CJ | Evaluation + scalability + DB performance, results charts | ~3 min |
| | | Buffer for questions | ~1.5 min |

---

## Before the TA arrives (Luca's laptop)

1. Start PostgreSQL. The data is already loaded, so we don't re-run the ingest.
2. Open a terminal in the repo root and activate the venv:
   ```powershell
   .venv\Scripts\activate
   python -m leakdetect.db          # should print: Connected to 'water_leakage' (PostgreSQL ...)
   ```
3. Open `docs/figures/` and `diagrams/docs/figures/` in a file browser, plus `results/`.
4. Have `psql` (or pgAdmin) open on the `water_leakage` database for Part 1.

**Ask the TA at the start** (required by the course): the full ingest (~5 min) and the
full scalability / database sweeps (~15-30 min each) are too long to run live. We'll
run the `--quick` versions and show the previously generated full results in `results/`
and `docs/figures/`.

---

## Part 0: Intro (anyone)

- **Project #27: Water Distribution Network Leakage Detection using Sensor Data Analytics.**
- **Goal:** a time-series pipeline that loads water-network sensor data into PostgreSQL,
  detects leaks with a baseline, a statistical method and an ML method, and measures
  detection quality, false alarms, latency and scalability.
- **Data:** BattLeDIM 2020 (L-Town). Two years of 5-minute SCADA data (33 pressure
  sensors, flows, tank level, 82 AMR demand meters), about 25M readings, with labelled
  leaks. We train on 2018 and test on 2019.
- **Flowchart:** show `diagrams/docs/figures/pipeline_architecture.png`. The four parts
  below follow its blocks from left to right.
- **Contributions:** each member states their approximate % (adds up to 100%).
- **Disclosure:** dataset from Zenodo / KIOS-Research (CC BY 4.0 / EUPL); libraries
  pandas, scikit-learn, WNTR, NetworkX, SQLAlchemy/psycopg. Claude was used to help
  write and debug code; we verified it by running everything on the real data and
  with tests. Details are in the README's "AI use" section and each person's statement.

---

## Part 1: Ingestion + database (Jessica)

**Files:** `scripts/download_battledim.py`, `src/leakdetect/config.py`,
`src/leakdetect/db.py`, `db/schema.sql`, `src/leakdetect/ingest.py`,
`src/leakdetect/export.py`, `visualizations/plot_network.py`

**Run:**
```powershell
python -m leakdetect.db --init        # connect + create tables (safe to re-run)
python -m leakdetect.export           # ~10 s, writes GeoJSON + CSV to results/
python visualizations/plot_network.py --input-dir results --year 2019 --overwrite
```
Then in psql, show the data is there:
```sql
SELECT count(*) FROM readings;                          -- ~25 million
SELECT sensor_type, count(*) FROM sensors GROUP BY 1;   -- pressure / flow / level / demand
SELECT leak_id, link_id, start_ts, end_ts FROM leak_events ORDER BY start_ts LIMIT 5;
```

**Talking points:**
- **Long format readings table** `(sensor_id, ts, value)`: one row per sensor per
  timestamp. The CSVs are wide (one column per sensor), but long format doesn't change
  shape when sensors are added. `ingest.wide_to_long()` does the conversion.
- **Small types:** `sensor_id` is SMALLINT and `value` is REAL, which keeps 25M rows
  smaller (the data only has 2 decimals).
- **Surrogate `sensor_id`:** node `n1` has both a pressure sensor and an AMR meter,
  so the node name alone isn't unique. The schema uses `UNIQUE (sensor_type, element_id)`.
- **COPY bulk loading** (`copy_dataframe`): streams 500k-row chunks through one COPY
  statement instead of row-by-row INSERTs.
- **Drop indexes, load, rebuild** (`drop_readings_indexes` / `build_readings_indexes`):
  building an index once over sorted data is cheaper than updating it on every insert.
- **Primary key (sensor_id, ts) + BRIN index on ts:** the PK serves per-sensor time
  range queries; BRIN is tiny and works well because time-series data is appended in order.
- **Full reload each run:** tables are truncated first, so re-running gives the same database.
- **Export:** GeoJSON for the map. Coordinates are EPANET local x/y, not lat/long,
  so the map uses an equal aspect ratio.

**Likely questions:**
- *Why not wide tables?* Wide is smaller (120 MB vs 2.1 GB) and fast for one sensor,
  but adding a sensor means altering the table. Part 4 measures both.
- *Why PostgreSQL and not MongoDB?* The data is regular and relational (sensors,
  network, leaks), and we needed SQL time-binning and indexes.

---

## Part 2: Cleaning + features (Luca)

**Files:** `src/leakdetect/clean.py`, `src/leakdetect/features.py`, `src/leakdetect/labels.py`

**Run:**
```powershell
python -m leakdetect.clean            # ~10 s, prints the summary, writes results/data_quality.csv
```

**Talking points:**
- **Data quality** (`quality_report`): missing values, gaps, duplicates, flat (stuck)
  sensors. BattLeDIM is simulated, so it's clean, except that `PUMP_1` reads 0 for 39%
  of 2018. That's the pump being off, not missing data, so we don't treat zeros as missing.
- **Gap filling** (`fill_short_gaps`): gaps up to 30 min are interpolated, longer stay NaN.
- **Resampling, SQL vs pandas:** `resample_sql` bins inside PostgreSQL with `date_bin`;
  `load_wide_from_db` + `resample` pulls raw rows and does it in pandas. Part 4 times both.
- **Rolling 14-day reference for "normal":** many leaks are never repaired, so
  normal keeps shifting. Each feature compares now with the previous 14 days. A new leak is
  a step change, and once it's old it becomes the new normal.
- **Ridge residual z-scores** (`regression_residuals`): each pressure sensor is
  predicted from the other 32 with ridge regression, refit daily. Daily demand moves all
  pressures together and cancels out; a leak drops nearby sensors more than the others
  predict. Ridge (α = 10) instead of plain least squares because the sensors are highly
  correlated and plain least squares gave huge, unstable weights. Smoothed over 6 hours.
- **Speed-up:** XᵀX is computed once per day and shared by all 33 sensors (6× faster on 5-min data).
- **Night-flow z-score** (`mnf_feature`): network inflow 02:00-04:00, when demand is
  lowest, compared with the previous nights.
- **Which leaks count** (`labels.target_leaks`): leaks that *start* in the test
  period. A per-timestamp "leak active" label is almost always 1 here, so it's useless.

**Likely questions:**
- *Why a rolling 14 days?* It covers two full weeks (weekdays and weekends) and adapts
  after a leak. A model fitted once on the leak-free first week would call all of 2019
  abnormal, because leaks pile up.
- *Why not a daily profile?* A sensor's own daily curve still contains the shared
  demand swing; predicting from the other sensors removes it.

---

## Part 3: Detectors + benchmark (Youssef)

**Files:** `src/leakdetect/detectors/` (`__init__.py`, `baseline.py`, `statistical.py`,
`ml.py`), `src/leakdetect/localize.py`, `experiments/detection_benchmark.py`,
`diagrams/scripts/`

**Run:**
```powershell
python experiments/detection_benchmark.py     # ~1 min, prints detected/19, false alarms, delay per detector
```
Show `diagrams/docs/figures/db_schema.png` (drawn from `db/schema.sql` by
`diagrams/scripts/make_schema_diagram.py`) if Part 1 didn't already.

**Talking points:**
- **Shared interface** (`Detector`): `fit`, `score` (higher = more leak-like),
  `predict`. The benchmark and evaluation treat every detector the same way.
- **Threshold baseline** (`ThresholdBaseline`): night-flow z-score over a threshold.
  The standard utility check, but it updates once a day and can't say where the leak is.
- **CUSUM** (`CusumDetector`): adds up small pressure drops over time per sensor,
  `S = max(0, S + deficit - k)`, and alarms when the max over sensors passes h. Good for
  slow leaks where no single reading looks odd.
- **Isolation Forest** (`IsolationForestDetector`): unsupervised. Inputs are one-sided
  (pressure drops and extra night flow only), because leaks only go one way.
- **Why no supervised model:** 2018 has only 13-14 leaks; a classifier would memorize them.
- **Calibration** (`calibrate_threshold`): the only tuned value. Pick the most
  sensitive threshold that keeps 2018 at ≤ 0.25 false alarms/week (about one wasted
  crew call-out a month). "Best F1 on 2018" was unstable with so few leaks. 2019 is
  never used for tuning.
- **Localization** (`localize.py`): at an alarm, rank sensors by pressure drop; score
  is the distance along the pipes (Dijkstra in NetworkX) from the top sensors to the real
  leak, compared with random sensors.
- **Results:** CUSUM 14/19, Isolation Forest 13/19, baseline 9/19 (all above chance).
  CUSUM catches every abrupt leak and is fastest; Isolation Forest is best on slow leaks.

**Likely questions:**
- *Why does 2019 have more false alarms than the 0.25 budget?* 2019 has more leaks
  overlapping, so more change overall; a budget set on one year isn't a guarantee.
- *What is k in CUSUM?* The allowance: drops smaller than k per step count as noise (k = 2).

---

## Part 4: Evaluation + scalability + DB performance (CJ)

**Files:** `src/leakdetect/evaluate.py`, `src/leakdetect/perf.py`,
`experiments/scalability.py`, `experiments/db_experiments.py`, `scripts/plot_results.py`,
`scripts/results_charts/`

**Run:**
```powershell
python experiments/scalability.py --quick         # smaller grids, writes results/scalability_*_quick.csv
python experiments/db_experiments.py --quick      # smaller sizes, writes results/db_*_quick.csv
python scripts/plot_results.py                    # ~20 s, rebuilds docs/figures + docs/tables from the full results
```
Then open `docs/figures/` (detector_comparison, scalability_sensors, db_query_indexes, db_ingest).

**Talking points:**
- **Alarm episodes** (`alarm_episodes`): alarm time steps less than 24 h apart are one
  episode, which is one crew call-out.
- **7-day detection window:** a leak counts as detected if an episode starts within 7
  days of its start. Any other episode is a false alarm.
- **Random-alarm baseline** (`chance_detections`): place the same number of episodes at
  random times and score them the same way. The whole-leak-lifetime window gives random
  alarms ~16/19, which is why we don't use it as the main metric.
- **Measurement** (`perf.measure`): runtime plus peak memory (process RSS sampled
  every 20 ms in a background thread).
- **Sweeps:** sensors (5 to 33, plus 115 with AMR meters), frequency (60 to 5 min, plus
  1 min by interpolation), data volume (1 month to 2 years), and streaming latency (one new
  reading takes ~0.02 ms for CUSUM vs ~7.6 ms for Isolation Forest, both far under the 5-min interval).
- **COPY vs to_sql:** COPY ~470k rows/s at 1M rows vs ~20k-70k rows/s for the `to_sql` variants.
- **Indexes on vs off:** one sensor, one week: ~1 ms with the index vs ~990 ms with a
  forced sequential scan. "Off" disables index scans without dropping the indexes.
- **Long vs wide:** long 2.1 GB vs wide 120 MB for the same values; long is still the
  better design because it doesn't change shape when sensors are added.
- **Charts:** `plot_results.py` only reads the CSVs and never recomputes anything;
  a missing file is skipped with a message. Run `python -m pytest tests -q` to show the tests.

**Likely questions:**
- *Why does runtime grow faster than linearly with sensors?* Each sensor is predicted
  from all the others, so the regression grows with the square of the sensor count.
- *How reliable are the timings?* One run per setting on one machine; the same setting in
  two sweeps differed by about 30%, which shows the run-to-run noise.

---

## If something breaks

Every output from the full run is already in `results/` (CSVs, GeoJSON) and
`docs/figures/`. Open those and explain instead of re-running.
