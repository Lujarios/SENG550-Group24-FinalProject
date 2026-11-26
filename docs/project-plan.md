# Project Plan: #27 Water Distribution Network Leakage Detection

Source: `docs/SENG_550-Final_Project_Requirements-Fall_2026.pdf`. This covers the **code side only**. The presentation and report are tracked separately.

## Deadlines

| What | When |
|---|---|
| Technical demo code (one ZIP per group, D2L) | **Tue Dec 1, 11:59 PM** |
| In-person technical demo (ENA 305) | Wed Dec 2, 8:00–9:50 AM |
| IEEE report (PDF), slides (PPTX) and recorded video | Fri Dec 4, 11:59 PM |

File naming: `GroupNumber_SENG550_ProjectTitle_Demo` (likewise for `Presentation` and `ProjectReport`).

## What the topic requires

1. **Time-series data pipeline** using simulated or public water distribution measurements: pressure, flow rate, consumption.
2. **Statistical anomaly detection or ML classification** to find leak events and abnormal network behaviour.
3. **Evaluation** of detection performance, **false-alarm rate**, **processing latency**, and **scalability across more sensors and higher measurement frequencies**.

## Course-wide minimums that apply to the code

- Use at least 4–5 SENG 550 concepts. Ours: **ETL pipeline**, **SQL database design**, **query optimization/indexing**, **ML/statistical analytics**, **performance and scalability evaluation**.
- Code must be original, functional and **reproducible** (a clean clone plus the README steps should work).
- Include **quantitative baselines**: every detector is compared against a simple baseline.
- **Figures and tables**: architecture diagram, DB schema, performance plots, comparison tables.
- **Individual ownership**: each member runs and explains the code they wrote (what, why, how) during the demo.
- **AI disclosure**: each person lists the tools used, what they were used for, and how outputs were verified.
- **Cite** external datasets, libraries and adapted code (at least 5 references in the report).

## Dataset: BattLeDIM 2020 (L-Town)

- Two years (2018, 2019) at a 5-minute step, about 105k timestamps per sensor per year.
- 33 pressure sensors, 3 flow sensors, 1 tank level and 82 AMR demand meters (Area C).
- Leak ground truth: 14 leaks active in 2018 and 23 in 2019 (4 carry over), each with start, end, peak, diameter and type (**abrupt** or **incipient**).
- Natural split: **train/calibrate on 2018, evaluate on 2019**.
- Long-format volume across all sensors is roughly 25M rows (119 sensors × 2 years), enough for meaningful DB timing.

**Scalability plan.** The dataset has a fixed size, so we scale along the axes the topic names:
- **Sensor deployments**: subsets of 5, 10, 20 and 33 pressure sensors, plus the AMR meters for 100+.
- **Measurement frequency**: resample to 60, 30, 15 and 5 minutes, then upsample synthetically (e.g. to 1 minute) to go past the native rate.
- **Data volume**: 1 month, 6 months, 1 year and 2 years.

## Workstreams

The owners are placeholders. Assign them at the next meeting so each person owns a demoable piece.

| | Workstream | Files | Key outputs | Owner |
|---|---|---|---|---|
| A | Ingestion and storage | `ingest.py`, `db/schema.sql`, `scripts/` | Data in Postgres; COPY vs `to_sql` throughput; long vs wide layout | TBD |
| B | Cleaning and features | `clean.py`, `features.py`, `labels.py` | Data-quality report (5Vs: veracity); resampling; SQL vs pandas feature timing | TBD |
| C | Baseline and statistical detectors | `detectors/baseline.py`, `detectors/statistical.py` | Threshold baseline; CUSUM/EWMA/z-score | TBD |
| D | ML detectors | `detectors/ml.py` | Isolation Forest; supervised classifier | TBD |
| E | Evaluation and scalability | `evaluate.py`, `experiments/` | P/R/F1, false-alarm rate, detection delay; runtime/memory/latency sweeps and plots | TBD |

## Suggested schedule (today is Thu Nov 26)

| Day | Target |
|---|---|
| Thu 26 – Fri 27 | Everyone set up (venv, Postgres, download). A: data loaded. B: quality report. Agree on the detector interface (`fit` / `score`). |
| Sat 28 – Sun 29 | B: features. C and D: first working detectors on 2018→2019. E: metric functions plus the benchmark script running end to end. |
| Mon 30 | Scalability sweeps run. Figures generated. README reproduction steps tested on a clean clone. |
| Tue Dec 1 | Freeze code, then build the ZIP (no `.venv`, `.env` or raw data). **Submit by 11:59 PM.** |
| Wed Dec 2 | Demo: each person runs and explains their part. |

## Results to collect for the report

- Detector comparison table: precision, recall, F1, false-alarm rate, leaks detected, mean detection delay.
- Alarm timeline plot against the true leak intervals for 2019.
- Scalability plots: runtime, throughput and memory vs sensors, vs frequency and vs volume.
- DB experiments: ingest throughput (COPY vs `to_sql`), query latency with and without indexes, storage size for long vs wide layout.
