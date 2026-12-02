# Demo Walkthrough

**SENG 550 Final Project #27: Water Distribution Network Leakage Detection using Sensor Data Analytics**
Group 24: Jessica, Luca, Youssef, CJ

The parts follow the pipeline in order, and each one uses the output of the one before.

| Part | Presenter | Area |
|---|---|---|
| 0 | Group | Project overview, flowchart, disclosure |
| 1 | Jessica | Ingestion and database (ETL), network map |
| 2 | Luca | Cleaning and features |
| 3 | Youssef | Detectors and benchmark, architecture and schema diagrams |
| 4 | CJ | Evaluation, scalability and database performance, results charts |

---

## Setup

All commands run from the repository root, with PostgreSQL running and the data already loaded.

Activate the virtual environment (Windows):
```
.venv\Scripts\activate
```

Check the database connection. It should print `Connected to 'water_leakage' (PostgreSQL ...)`:
```
python -m leakdetect.db
```

**Long-running steps.** The full ingest takes about 5 minutes, and the full scalability and database experiments take 15 to 30 minutes each. With the TA's permission, we run the `--quick` versions live. They run the same code on fewer settings and write to separate `_quick` files. The results of the full runs are saved in `results/`, and the charts made from them are in `docs/figures/`.

---

## Part 0: Project overview 
### Chosen topic: \#27: Water distribution network leak detection

- **Goal:** a time-series pipeline that loads water-network sensor data into PostgreSQL, detects leaks with a baseline, a statistical method and a machine-learning method, and measures detection quality, false alarms, latency and scalability.
- **Data:** BattLeDIM 2020 (L-Town). Two years of 5-minute SCADA data (33 pressure sensors, 3 flow sensors, 1 tank level, 82 AMR demand meters), about 25M readings, with labelled leaks. We train on 2018 and test on 2019.
- **Flowchart:** `diagrams/docs/figures/pipeline_architecture.png`. The four parts below follow its blocks from left to right.
- **Contributions:** each member states their approximate percentage.
- **External resources:** BattLeDIM dataset (Zenodo, CC BY 4.0) and leak ground truth (KIOS-Research, EUPL 1.2). Libraries: pandas, NumPy, scikit-learn, WNTR, NetworkX, SQLAlchemy, psycopg, psutil, matplotlib.
- **AI use:** Claude was used to help write and debug code. We verified the code by running every step on the real data and with the test suites. See "AI use and external resources" in the README.

---

## Part 1: Ingestion and database (Jessica)

**Files:** `scripts/download_battledim.py`, `src/leakdetect/config.py`, `src/leakdetect/db.py`, `db/schema.sql`, `src/leakdetect/ingest.py`, `src/leakdetect/export.py`, `visualizations/plot_network.py`

### Run

Create the tables. This is safe to re-run:
```
python -m leakdetect.db --init
```

Export the network, sensors and leaks to GeoJSON and CSV in `results/` (about 10 s):
```
python -m leakdetect.export
```

Draw the network map:
```
python visualizations/plot_network.py --input-dir results --year 2019 --overwrite
```

### Check the database (psql or pgAdmin)

Total readings (about 25 million):
```
SELECT count(*) FROM readings;
```

Sensors by type:
```
SELECT sensor_type, count(*) FROM sensors GROUP BY 1;
```

First leak events:
```
SELECT leak_id, link_id, start_ts, end_ts FROM leak_events ORDER BY start_ts LIMIT 5;
```

### How it works

- **Long-format readings table** `(sensor_id, ts, value)`: one row per sensor per timestamp. The raw CSVs are wide (one column per sensor). Long format doesn't change shape when sensors are added. `ingest.wide_to_long()` does the conversion.
- **Compact types:** `sensor_id` is SMALLINT and `value` is REAL, which keeps 25M rows smaller (the data has 2 decimals).
- **Surrogate `sensor_id`:** node `n1` has both a pressure sensor and an AMR meter, so the node name alone isn't unique. The schema uses `UNIQUE (sensor_type, element_id)`.
- **COPY bulk loading** (`copy_dataframe`): streams 500k-row chunks through one COPY statement instead of row-by-row INSERTs.
- **Drop indexes, load, rebuild** (`drop_readings_indexes`, `build_readings_indexes`): building an index once over sorted data is cheaper than updating it on every insert.
- **Primary key (sensor_id, ts) plus a BRIN index on ts:** the primary key serves per-sensor time-range queries. BRIN is very small and suits time-series data that arrives in time order.
- **Full reload:** tables are truncated first, so re-running gives the same database.
- **Export:** GeoJSON for the map. Coordinates are EPANET local x/y units, not lat/long, so the map uses an equal aspect ratio.

### Design decisions

- **Long vs wide:** wide is smaller (120 MB vs 2.1 GB) and fast for one sensor, but adding a sensor means altering the table. Part 4 measures both.
- **PostgreSQL:** the data is regular and relational (sensors, network, leaks), and we needed SQL time-binning and indexes.

---

## Part 2: Cleaning and features (Luca)

**Files:** `src/leakdetect/clean.py`, `src/leakdetect/features.py`, `src/leakdetect/labels.py`

### Run

Data-quality report (about 10 s). It prints a summary and writes `results/data_quality.csv`:
```
python -m leakdetect.clean
```

### How it works

- **Data quality** (`quality_report`): missing values, gaps, duplicates and flat (stuck) sensors. BattLeDIM is simulated, so it's clean, except that `PUMP_1` reads 0 for 39% of 2018. That's the pump being off, not missing data, so zeros are not treated as missing.
- **Gap filling** (`fill_short_gaps`): gaps up to 30 minutes are interpolated. Longer gaps stay NaN.
- **Resampling, SQL vs pandas:** `resample_sql` bins inside PostgreSQL with `date_bin`. `load_wide_from_db` plus `resample` pulls raw rows and does it in pandas. Part 4 times both.
- **Rolling 14-day reference for "normal":** many leaks are never repaired, so normal keeps shifting. Each feature compares now with the previous 14 days. A new leak shows up as a step change, and once it's old it becomes the new normal.
- **Ridge residual z-scores** (`regression_residuals`): each pressure sensor is predicted from the other 32 with ridge regression (α = 10), refit daily. Daily demand moves all pressures together and cancels out. A leak drops nearby sensors more than the others predict. Smoothed over 6 hours.
- **Speed-up:** XᵀX is computed once per day and shared by all 33 sensors (6× faster on 5-minute data).
- **Night-flow z-score** (`mnf_feature`): network inflow from 02:00 to 04:00, when demand is lowest, compared with previous nights.
- **Leak targets** (`labels.target_leaks`): leaks that start in the test period. A per-timestamp "leak active" label is almost always 1 here, so it isn't useful.

### Design decisions

- **Ridge instead of plain least squares:** the pressure sensors are highly correlated, and plain least squares gave huge, unstable weights.
- **Rolling 14 days:** it covers two full weeks (weekdays and weekends) and adapts after a leak. A model fitted once on the leak-free first week would call all of 2019 abnormal, because leaks pile up.
- **Predicting from other sensors instead of a daily profile:** a sensor's own daily curve still contains the shared demand swing. Predicting from the other sensors removes it.

---

## Part 3: Detectors and benchmark (Youssef)

**Files:** `src/leakdetect/detectors/` (`__init__.py`, `baseline.py`, `statistical.py`, `ml.py`), `src/leakdetect/localize.py`, `experiments/detection_benchmark.py`, `diagrams/scripts/`

### Run

Calibrate every detector on 2018 and test it on 2019 (about 1 minute). It prints leaks detected, false alarms and delay for each detector:
```
python experiments/detection_benchmark.py
```

Redraw the database schema diagram from `db/schema.sql`:
```
python diagrams/scripts/make_schema_diagram.py
```

Output: `diagrams/docs/figures/db_schema.png`

### How it works

- **Shared interface** (`Detector`): `fit`, `score` (higher = more leak-like) and `predict`. The benchmark and evaluation treat every detector the same way.
- **Threshold baseline** (`ThresholdBaseline`): alarms when the night-flow z-score passes a threshold. It's the standard check at water utilities, but it updates once a day and can't say where the leak is.
- **CUSUM** (`CusumDetector`): adds up small pressure drops over time for each sensor, `S = max(0, S + deficit - k)`, and alarms when the maximum over sensors passes h. Good for slow leaks where no single reading looks unusual.
- **Isolation Forest** (`IsolationForestDetector`): unsupervised. The inputs are one-sided (pressure drops and extra night flow only), because leaks only push the signals one way.
- **Calibration** (`calibrate_threshold`): the threshold is the only tuned value. It picks the most sensitive threshold that keeps 2018 at or below 0.25 false alarms per week (about one wasted crew call-out a month). 2019 is never used for tuning.
- **Localization** (`localize.py`): at an alarm, rank the sensors by pressure drop. The score is the distance along the pipes (Dijkstra in NetworkX) from the top sensors to the real leak, compared with random sensors.

### Results (2019, 19 leaks)

| Detector | Leaks detected | Chance level | False alarms / week | Median delay |
|---|---|---|---|---|
| Night-flow baseline | 9 | 7.0 | 0.27 | 14.6 h |
| CUSUM | 14 | 11.5 | 0.65 | 5.3 h |
| Isolation Forest | 13 | 9.1 | 0.40 | 26.3 h |

CUSUM catches every abrupt leak and is the fastest. Isolation Forest is best on slow (incipient) leaks.

### Design decisions

- **No supervised model:** 2018 has only 13 to 14 leaks, so a classifier would mostly memorize them.
- **False-alarm budget instead of best F1:** "best F1 on 2018" was unstable with so few leaks. False alarms are far more numerous, so a rate fixed on them is a steadier target.
- **More false alarms in 2019 than the budget:** 2019 has more overlapping leaks, so there's more change overall. A budget set on one year isn't a guarantee for the next.
- **CUSUM allowance k = 2:** pressure drops smaller than k per step count as noise.

---

## Part 4: Evaluation, scalability and database performance (CJ)

**Files:** `src/leakdetect/evaluate.py`, `src/leakdetect/perf.py`, `experiments/scalability.py`, `experiments/db_experiments.py`, `scripts/plot_results.py`, `scripts/results_charts/`

### Run

Scalability sweeps, quick version. Writes `results/scalability_*_quick.csv`:
```
python experiments/scalability.py --quick
```

Database experiments, quick version. Writes `results/db_*_quick.csv`:
```
python experiments/db_experiments.py --quick
```

Rebuild all results charts and tables from the full-run CSVs (about 20 s):
```
python scripts/plot_results.py
```

Run the chart tests:
```
python -m pytest tests -q
```

Charts to open in `docs/figures/`: `detector_comparison.png`, `scalability_sensors.png`, `db_query_indexes.png`, `db_ingest.png`

### What `--quick` reduces

| Experiment | Full run | `--quick` |
|---|---|---|
| Sensor count | 5, 10, 20, 33 (+115) | 5, 33 (+115) |
| Measurement frequency | 60, 30, 15, 5, 1 min | 60, 15 min |
| Data volume | 1 mo, 6 mo, 1 yr, 2 yr | 1 mo, 1 yr |
| Streaming latency | unchanged | unchanged |
| COPY vs `to_sql` | 10k, 100k, 1M rows | 10k, 100k rows |
| Indexes on/off | median of 5 runs | median of 3 runs |
| Long vs wide table | both years | 2018 only |
| SQL vs pandas | several time spans | 1 month |

### How it works

- **Alarm episodes** (`alarm_episodes`): alarm time steps less than 24 h apart form one episode, which is one crew call-out.
- **7-day detection window:** a leak counts as detected if an episode starts within 7 days of its start. Any other episode is a false alarm.
- **Random-alarm baseline** (`chance_detections`): places the same number of episodes at random times and scores them the same way. With the whole-leak-lifetime window, random alarms score about 16/19, which is why it isn't the main metric.
- **Measurement** (`perf.measure`): runtime plus peak memory (process RSS sampled every 20 ms in a background thread).
- **Sweeps:** sensor count (5 to 33, plus 115 with the AMR meters), frequency (60 to 5 min, plus 1 min by interpolation), data volume (1 month to 2 years), and streaming latency.
- **Charts** (`plot_results.py`): they only read the CSVs and never recompute anything. A missing input file is skipped with a message.

### Results

| Measurement | Result |
|---|---|
| Streaming latency, one new reading | CUSUM 0.02 ms, Isolation Forest 7.6 ms (a reading arrives every 5 min) |
| Ingest at 1M rows | COPY about 470k rows/s vs `to_sql` about 20k to 70k rows/s |
| One sensor, one week | 1 ms with index vs 990 ms with a forced sequential scan |
| Long vs wide storage | 2.1 GB vs 120 MB for the same values |

### Design decisions

- **Indexes off:** index scans are switched off for the session, and the indexes themselves are not dropped.
- **Long layout despite its size:** it doesn't change shape when sensors are added.
- **Runtime grows faster than linearly with sensor count:** each sensor is predicted from all the others, so the regression grows with the square of the sensor count.
- **Timing reliability:** one run per setting on one machine. The same setting appears in two sweeps and its runtimes differ by about 30%, which shows the run-to-run noise.

---

## Saved outputs

If a live run fails, every output from the full run is already in `results/` (CSV and GeoJSON) and `docs/figures/`.
