# Results figures and tables

`scripts/plot_results.py` turns the experiment CSVs in `results/` into the figures in
`docs/figures/` and the tables in `docs/tables/`. It only reads the CSVs; nothing is
recomputed, and no number is typed into the code.

## Run it

```bash
python scripts/plot_results.py                    # all figures and tables
python scripts/plot_results.py --only detection   # detection | scalability | database | tables
python scripts/plot_results.py --format png pdf   # also write PDF copies (vector, for the report)
python scripts/plot_results.py --quick            # read the *_quick.csv files (small test runs)
python -m pytest tests -q                         # tests (needs pytest)
```

Needs only pandas and matplotlib. A chart whose input file is missing or malformed is
skipped with a message that names the file and the problem; the others still run.
`--quick` figures and tables get a `_quick` name and a "QUICK RUN" mark so they cannot be
mistaken for the full results.

## Code layout

| File | Contents |
|---|---|
| `scripts/plot_results.py` | command line; runs the three chart groups and the tables |
| `scripts/results_charts/common.py` | CSV loading and checks, colours, saving, number formatting |
| `scripts/results_charts/detection.py` | detector comparison, false alarms, detection delay |
| `scripts/results_charts/scalability.py` | sensors, frequency and volume sweeps, memory, streaming latency |
| `scripts/results_charts/database.py` | ingest, indexes on/off, long vs wide, SQL vs pandas |
| `scripts/results_charts/tables.py` | the seven report tables (CSV + Markdown) |
| `tests/` | one test file per module, plus checks against the real `results/` when present |

## Figures

| Figure | Source CSV | What it shows |
|---|---|---|
| `detector_comparison` | `detection_metrics.csv` | Leaks detected (of 19, within 7 days of start) per detector, with the chance level as a tick |
| `false_alarms` | `detection_metrics.csv` | False-alarm episodes per week in 2019, against the 2018 calibration budget |
| `detection_delay` | `detection_metrics.csv` | Median (bar) and mean (diamond) hours from leak start to detection, detected leaks only |
| `scalability_sensors` | `scalability_sensors.csv` | Pipeline runtime and throughput against sensor count |
| `scalability_frequency_volume` | `scalability_frequency.csv`, `scalability_volume.csv` | Runtime against sampling interval and against data span |
| `scalability_memory` | the three sweep files | Peak extra memory in all three sweeps |
| `scalability_latency` | `scalability_latency.csv` | Time to process one new reading, against the 5-minute interval between readings |
| `db_ingest` | `db_ingest.csv` | Rows per second for COPY and the two `to_sql` variants |
| `db_query_indexes` | `db_queries.csv` | Median query time with indexes on and with index scans switched off |
| `db_long_vs_wide` | `db_storage.csv` | Size on disk and one-week read time for the two table layouts |
| `db_sql_vs_pandas` | `db_sql_vs_pandas.csv` | The same task computed inside PostgreSQL and in pandas |

## Tables (`docs/tables/*.csv` and `*.md`)

`detector_comparison`, `scalability_sweeps`, `scalability_latency`, `db_ingest`,
`db_queries`, `db_storage`, `db_sql_vs_pandas`. They hold text with a fixed number of
decimals; halves round up (26.25 is shown as 26.3).

## Reading the results correctly

- **Detection** counts leaks and alarm episodes, not sensor readings. The chance level is
  how many leaks the same number of random alarm episodes would catch, so each detector has
  its own. It is one run per detector on 19 leaks, so a difference of one leak is small.
- **Delay** exists only for detected leaks, so each detector is summarised over a different number of leaks.
- **Scalability** was run once per configuration. The same setting (33 sensors, 5-minute
  data, 2 years) appears in both the frequency and the volume sweep, and its runtime
  differs by about 30% between them, which is a measure of run-to-run noise.
- `pipeline_s` is features + fit + scoring and does not include threshold calibration.
  Both detectors share the feature step, which dominates, so their runtimes and memory
  are close or identical.
- Hollow points (1-minute data interpolated from 5-minute data, and 115 sensors that add
  AMR demand meters) were measured on different data and are not joined to the trend.
- Memory below a few MB is noisy (it is sampled every 20 ms).
- Detection memory (`tracemalloc`) and scalability memory (process RSS) are different
  measurements and are never shown together.
- **Database** timings are from one machine. "Indexes off" switches index, bitmap and
  index-only scans off; the indexes still exist. It shows what they buy for reads, not
  what they cost on writes. Ingest ran into an empty table without indexes.
- The SQL vs pandas pandas time includes loading the raw rows; the load was measured once
  per time span and reused for both tasks.
