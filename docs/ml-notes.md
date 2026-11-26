# ML / method notes (Luca: workstreams A–E)

Running log of method choices and why. Feeds the report's Methods section.
Lessons and surprises (with evidence) are collected separately in `docs/findings.md`.

## Problem framing

BattLeDIM leaks are mostly **not repaired**: e.g. p257 is active from 2018-01-08 to the
end of 2019, and 4 of the 23 leaks active in 2019 started in 2018. Almost every
timestamp therefore has *some* active leak, so a per-timestamp "any leak active" label
is ~always 1 and carries no information.

We therefore treat detection as **change detection on leak onsets**, like the
BattLeDIM competition did.

## Decisions

| Decision | Choice | Why |
|---|---|---|
| Train / test split | Calibrate on 2018, evaluate on 2019, never shuffle across time | Natural split of the dataset; avoids look-ahead leakage. |
| Test targets | The **19 leaks that start in 2019** (the 4 carried over from 2018 are not targets). 2018 calibration targets: the 13 leaks starting after the 14-day warm-up (p257 starts on day 8). | A carried-over leak started before the test period, so there is no onset to detect. |
| Scoring (revised 2026-11-26) | **Event-level, 7-day window**: a leak is detected if an alarm *episode* starts within 7 days of its onset (cut at repair). One episode per leak; any other episode, including a repeat alarm for an already-detected leak, is a false alarm. Every table also reports the **chance level** (same number of random alarms) and the whole-lifetime count (competition rule) as a secondary column. | First choice was the competition's whole-lifetime window, but 95% of 2019 lies inside some leak's lifetime and random alarms scored ~16/19 under it (`findings.md` #1). |
| Alarm episodes | Alarm timesteps less than 24 h apart are merged into one episode. | One leak should count as one alarm, not hundreds of timesteps. |
| Normal-behaviour reference | **Rolling**: every feature compares the present with the previous 14 days. | A model fitted once on the leak-free week would see 2019 as abnormal all year (leaks accumulate). A rolling reference turns a new leak into a step change and then adapts to it as the "new normal", as a real utility would after flagging it. |
| Detectors | Threshold baseline on night flow (required comparison), CUSUM on pressure residuals, Isolation Forest on residual features | All unsupervised → no leak labels needed in training (only 13 usable leaks in 2018). CUSUM accumulates small persistent shifts → suited to incipient leaks. Isolation Forest is a standard multivariate anomaly detector. A supervised classifier was not used: it would mostly memorize 13 events. |
| Threshold calibration (revised 2026-11-26) | Each detector's alarm threshold is chosen on **2018 only**: lower it step by step from the top while 2018 stays within a **false-alarm budget of 0.25/week** (≈ one false crew call-out a month). | The only tuned hyperparameter per detector; 2019 is untouched until the final test. First rule was "best 2018 F1", which was unstable with 13 leaks (`findings.md` #9). |

## Features (`features.py`, hourly by default)

1. **Pressure residual z-scores (33 columns).** For each day *d* and sensor *j*:
   center all sensors on the previous 14 days, fit a **ridge regression** predicting
   *j* from the other 32 sensors (α = 10), apply it to day *d*, and divide the
   residual by the reference-fit residual std. Then a **6-hour trailing mean**.
   - Predicting from other sensors cancels the day-to-day demand swings that move
     all pressures together (`findings.md` #3).
   - Ridge instead of plain least squares because the predictors are highly
     correlated; α chosen from a 0/1/10/100 sweep (`findings.md` #4).
   - 6 h smoothing because leaks are persistent and noise is spiky (`findings.md` #6).
2. **Night-flow z-score (`mnf_z`).** Net inflow = reservoir inflow (p227 + p235)
   minus tank storage change (Δlevel × tank area 201 m²); PUMP_1 cancels out. Mean
   02:00–04:00 per night, z-scored robustly (median / 1.4826·MAD) against the
   previous 14 nights. Day *d*'s value is only used from 04:00 on day *d* (no look-ahead).

## Detectors (`detectors/`)

| Detector | Input | Score | Notes |
|---|---|---|---|
| `ThresholdBaseline` | `mnf_z` | `mnf_z` | Water-utility standard check. Daily, network-wide, so it can't localize. |
| `CusumDetector(k=2)` | `max(0, −z_j)` per sensor | `max_j S_j`, `S_j ← max(0, S_j + deficit − k)`, all S reset after an alarm | One-sided: leaks only lower pressure, so repairs (pressure rises) are ignored. Threshold candidates are a fixed log grid (2–2000) because the score depends on the reset. |
| `IsolationForestDetector` | `max(0, −z_j)` + `max(0, mnf_z)` | `−score_samples` | 200 trees, `random_state=0`, fitted on 2018. One-sided inputs for the same reason. |

## Localization (`localize.py`)

At each detecting alarm, rank the 33 pressure sensors by their deficit `max(0, −z)`
at the alarm timestep (only data up to the alarm is used). Distance = shortest
path along the pipes (Dijkstra, edges weighted by pipe length) from the best of
the top-k sensors to the nearer end of the true leak pipe. Baseline: the same
distance for k random sensors (2,000 draws).

## Data notes (inspected 2026-11-26)

**Raw SCADA CSVs.** `;` delimiter, `,` decimal separator, `YYYY-MM-DD HH:MM:SS`
timestamps, CRLF line endings, first column `Timestamp` then one column per sensor
(named by its node/link ID in `L-TOWN.inp`). Units (dataset README): pressure m,
flow m³/h, tank level m, AMR demand L/h, leak outflow m³/h.

**Quality.** Every file has 105,120 rows per year (exactly 5-min steps), no missing
values, no duplicate timestamps, no negative values, and no sensor flat for a whole
day. That fits a simulated dataset. `clean.quality_report` still runs every check, so
the claim is reproducible. `PUMP_1` is 0 about 39% of the time in 2018 (22% in 2019):
the pump switches off, mostly during the day, so these zeros are real, not sensor
faults. Mean reservoir inflow (`p227` + `p235`) rises from ~202 m³/h in 2018 to
~251 m³/h in 2019 as unrepaired leaks accumulate.

**Leak ground truth.** `dataset_configuration.yaml` (Zenodo) lists all 33 distinct
leaks once each, in proper YAML, with 2019 end times for the carried-over leaks, plus
the sensor lists. It is the source for `leak_events`. 14 leaks start in 2018, 19 start in 2019.
The two GitHub files (`leaks_2018.yaml`, `leaks_2019.yaml`) hold the same leaks; note
`leaks_2019.yaml` is not valid YAML (plain comma-separated lines).

**Sensor IDs.** AMR demand meters and pressure sensors share node IDs (e.g. `n1`
has both), so `sensors` uses a SMALLINT surrogate key with `UNIQUE(sensor_type, element_id)`.

## Storage / ingest choices

| Choice | Why |
|---|---|
| Long `readings(sensor_id SMALLINT, ts, value REAL)` | Shape doesn't change when sensors are added; 2 + 8 + 4 bytes per value. REAL is enough for 2-decimal data. |
| Bulk load with `COPY ... FROM STDIN (FORMAT csv)`, 500k-row chunks | One streamed statement instead of row-by-row INSERTs; chunking bounds memory. |
| Drop PK + BRIN before COPY, rebuild after | Building an index once over sorted data is cheaper than updating it for every inserted row. |
| Every ingest is a full reload (`TRUNCATE network_nodes CASCADE`) | Simple and idempotent: re-running gives the same database. |
| Small tables (network, sensors, leaks) via `to_sql` | < 1,000 rows each; speed is irrelevant there. |

Full load of 25,018,560 readings:
- **Luca's Windows machine** (final numbers): 326 s total; COPY 80k–150k rows/s; PK rebuild 25.9 s.
- VM (2 CPUs, ~3 GB RAM, Postgres 16 via `pgserver`): 140 s; COPY 160k–300k rows/s;
  peak Python memory 0.9 GB; readings = 1.2 GB heap, 2.0 GB with indexes.

## AI-use log

Tool: Claude (Anthropic), used through the Claude app connected to the repo.
Every item below was reviewed and run by Luca; results were checked against the data.

| File / function | What the AI did |
|---|---|
| `docs/ml-notes.md`, `docs/findings.md` | Drafted from options Luca chose and from experiment output. |
| `pyproject.toml`, `requirements.txt` | Lowered Python to 3.10; added `wntr`, `networkx`. |
| `db/schema.sql` | Added network tables, `leak_flows`, `alarm_episodes`, sensor location columns; SMALLINT/REAL types. |
| `src/leakdetect/config.py` | Added dataset paths, leak-free window, sensor file/unit map. |
| `src/leakdetect/db.py` | Added `DATABASE_URL` override and `reset_schema` / `--reset`. |
| `src/leakdetect/ingest.py` | Wrote the whole module (readers, leak parser, network/sensor tables, COPY and to_sql loaders, index rebuild, CLI). |
| `src/leakdetect/clean.py` | Wrote the whole module (DB/CSV loaders, SQL `date_bin` resampling, quality report, gap filling, resampling). |
| `src/leakdetect/features.py` | Wrote the whole module (net inflow, MNF z-score, ridge residual z-scores, profile residuals, SQL/pandas rolling mean). |
| `src/leakdetect/labels.py` | Wrote the whole module. |
| `src/leakdetect/evaluate.py` | Wrote the whole module (episodes, matching, metrics, chance level, `save_run`). |
| `src/leakdetect/detectors/*` | Wrote the interface, calibration and all three detectors. |
| `src/leakdetect/localize.py` | Wrote the whole module. |
| `experiments/detection_benchmark.py` | Wrote the whole script. |
| `experiments/scalability.py`, `experiments/db_experiments.py` | Wrote both scripts. |
| `src/leakdetect/perf.py`, `src/leakdetect/export.py` | Wrote both modules. |
| `docs/data-outputs.md`, README run steps | Drafted. |
