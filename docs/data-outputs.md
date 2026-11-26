# Data outputs for visualization

Owner: Luca. Everything here is produced by the pipeline (see README "Run everything").
You can build plots from **either** the CSV/GeoJSON files in `results/` **or** the
PostgreSQL tables; both hold the same data.

> **`results/` is not in git** (it's gitignored). Get it by running the pipeline, or
> ask Luca for a zipped copy of the folder.

## Read this first

- **Coordinates are local network units** from the EPANET model `L-TOWN.inp`, **not
  longitude/latitude**. Plot `x`/`y` as plain Cartesian coordinates with an equal
  aspect ratio (e.g. matplotlib `ax.set_aspect("equal")`). Don't put them on a web
  map. x ranges ~135–2835, y ~77–1618.
- **Timestamps** are local network time without a time zone, format `YYYY-MM-DD HH:MM:SS`
  (ISO `T` separator in GeoJSON). Data covers 2018-01-01 → 2019-12-31.
- **Train/test:** detectors are calibrated on 2018 and tested on **2019**. All
  detection outputs (`scores_2019`, `alarm_episodes`, `leak_detection`) are 2019 only.
- **Detectors** (`detector` column): `threshold_baseline` (night-flow threshold,
  the comparison point), `cusum` (statistical), `isolation_forest` (ML).
- **Leak IDs:** `leak_id` 1–33 is the same everywhere (sorted by start time).
- **Units:** pressure m, flow m³/h, tank level m, AMR demand L/h, leak outflow m³/h,
  distances m (along the pipes), delays hours.

## Network and sensors (GeoJSON, FeatureCollections)

| File | Geometry | Properties |
|---|---|---|
| `network_nodes.geojson` | Point, 785 | `node_id` (e.g. `n1`, `R1`, `T1`), `node_type` (junction / reservoir / tank), `elevation_m` (reservoirs: fixed head) |
| `network_pipes.geojson` | LineString start→end node, 909 | `link_id` (e.g. `p257`), `link_type` (pipe / pump / valve), `start_node`, `end_node`, `length_m` (null for pump/valves), `diameter_m`, `leak_ids` (comma-separated leak ids on this pipe, null if none) |
| `sensors.geojson` | Point, 119 | `sensor_id` (1–119), `sensor_type` (pressure / flow / level / demand), `element_id` (node or link the sensor is on; **not unique**: e.g. `n1` has a pressure sensor and a demand meter), `node_id` / `link_id`, `unit`. Flow sensors are placed at the midpoint of their pipe. |
| `leaks.geojson` | LineString of the leaking pipe, 33 | `leak_id`, `link_id`, `start_ts`, `end_ts`, `peak_ts`, `leak_diameter_m`, `leak_type` (abrupt / incipient) |

## Ground truth

| File | One row per | Columns |
|---|---|---|
| `leak_events.csv` | leak (33) | `leak_id, link_id, start_ts, end_ts, peak_ts, leak_diameter_m, leak_type`. `end_ts` 2019-12-31 23:55 = never repaired. 14 start in 2018, 19 in 2019 (the 2019 test targets). |
| `leak_flows_hourly.csv` | leaking pipe × hour | `link_id, ts, flow_m3h`: hourly mean leak outflow, only hours with a non-zero leak (no row = no leak). Shows abrupt leaks as steps and incipient leaks as ramps. |

## Detection results (2019)

| File | One row per | Columns |
|---|---|---|
| `detection_metrics.csv` | detector (3) | **The comparison table.** `leaks_detected` / `leaks_total` (within 7 days of onset), `chance_detected` (expected by the same number of random alarms), `false_alarms`, `false_alarms_per_week`, `precision`, `recall`, `f1`, `mean_delay_h`, `median_delay_h`, `detected_abrupt`, `detected_incipient` (e.g. `9/9`), `leaks_detected_full_window` (competition rule, for reference only; see `findings.md` #1), localization medians `loc_top1_median_m`, `loc_top3_median_m` and the random baselines `loc_random1_median_m`, `loc_random3_median_m`, timings `fit_s`, `calibrate_s`, `score_s`, `score_ms_per_step`, `peak_memory_mb`, `threshold`, `run_id` (row in `detection_runs`). |
| `scores_2019.csv` | detector × hour | `ts, detector, score, threshold, is_alarm`. Plot `score` over time with a horizontal line at `threshold`; alarms are `score > threshold`. |
| `alarm_episodes.csv` | alarm episode | `detector, episode_id, start_ts, end_ts, n_alarm_steps, outcome` (`detection` / `false_alarm`), `leak_id` (if detection), `top_sensors` (3 pressure sensors with the largest drop at the alarm, e.g. `n726,n752,n288`), `run_id`. |
| `leak_detection.csv` | detector × 2019 target leak (3 × 19) | leak columns + `window_end` (start + 7 days, or repair if sooner), `detected`, `detection_ts`, `delay_h`, `top_sensors`, `top1_m` / `top3_m` (pipe distance from the best of the top-1/top-3 sensors to the leak), `random1_m` / `random3_m` (same for random sensors), `nearest_sensor`, `nearest_sensor_m` (best possible). Localization columns are empty for missed leaks. |
| `features_2019.csv` | hour | `ts`, `z_<node>` for the 33 pressure sensors (negative = pressure below what the other sensors predict; 6 h smoothed), `mnf_z` (night-flow z-score). Good for a sensor × time heat map. |
| `calibration_<detector>.csv` | candidate threshold | 2018 metrics for each threshold tried; `chosen` = the one used (≤ 0.25 false alarms/week on 2018). Plot `false_alarms_per_week` vs `leaks_detected` for a trade-off curve. |

**Plot ideas:** alarm timeline (`alarm_episodes` start/end as bars per detector, with
`leak_events` 2019 windows behind them); score curves (`scores_2019`); network map
(pipes + sensors + leak pipes, and for one episode its `top_sensors` highlighted);
comparison bar chart from `detection_metrics` with `chance_detected` as a reference mark.

## Data quality and scalability

| File | Columns |
|---|---|
| `data_quality.csv` | per sensor and year: `rows, missing_values, missing_timestamps, duplicate_timestamps, flat_runs_ge_1day, longest_flat_run_steps, zeros, negatives, min, mean, max` |
| `ingest_timings.csv` | per year × sensor type: `rows, read_s, melt_s, copy_s, copy_rows_per_s`; rows whose `sensor_type` starts with `index:` are the index rebuild times (seconds in `copy_s`) |
| `scalability_sensors.csv` | per detector × sensor count: `n_sensors, sensor_set` (pressure / pressure+amr), `features_s, fit_s, calibrate_s, score_s, pipeline_s, throughput_readings_per_s, peak_mem_mb`, quality `leaks_detected, false_alarms_per_week, median_delay_h` (empty for pressure+amr) |
| `scalability_frequency.csv` | same columns + `freq_minutes`, `synthetic` (True for 1 min: interpolated, runtime only) |
| `scalability_volume.csv` | same timing columns + `volume` (1 month … 2 years of 5-min data) |
| `scalability_latency.csv` | `stage` (features_only / cusum / isolation_forest), `per_reading_ms`, `max_readings_per_s`, `daily_refit_ms` |
| `db_ingest.csv` | `method` (COPY / to_sql variants), `rows, seconds, rows_per_s` |
| `db_queries.csv` | `query, indexes` (on / off), `median_ms, scan_types` |
| `db_storage.csv` | `table, layout` (long / wide), `rows, table_mb, indexes_mb, total_mb, one_sensor_one_week_ms, all_sensors_one_week_ms` |
| `db_sql_vs_pandas.csv` | `task, span, sql_s, pandas_load_s, pandas_compute_s, pandas_total_s` |

Files ending in `_quick.csv` come from small smoke-test runs; use the ones without `_quick`.

## Same data in PostgreSQL

| Table | Contents |
|---|---|
| `network_nodes`, `network_links` | the network (same fields as the GeoJSON) |
| `sensors` | 119 sensors with `x, y` |
| `readings` | all 25M raw readings: `sensor_id, ts, value` (join `sensors` for names) |
| `leak_events`, `leak_flows` | ground truth (5-min leak outflow, non-zero only) |
| `detection_runs` | one row per detector run: `run_id, method, params` (JSON), `n_sensors, freq_minutes, runtime_s, peak_memory_mb, created_at` |
| `alarms` | `run_id, ts, score, is_alarm` (hourly, 2019) |
| `alarm_episodes` | `run_id, episode_id, start_ts, end_ts, outcome, leak_id, top_sensors` |

Example: hourly pressure at one sensor in March 2019
```sql
SELECT date_bin('1 hour', r.ts, TIMESTAMP '2018-01-01') AS hour, AVG(r.value) AS pressure_m
FROM readings r JOIN sensors s USING (sensor_id)
WHERE s.sensor_type = 'pressure' AND s.element_id = 'n726'
  AND r.ts >= '2019-03-01' AND r.ts < '2019-04-01'
GROUP BY 1 ORDER BY 1;
```
Latest run per detector: `SELECT DISTINCT ON (method) * FROM detection_runs ORDER BY method, run_id DESC;`
