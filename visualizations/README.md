# L-Town leakage visualizations

## Overview

These scripts turn BattLeDIM L-Town pipeline exports into two report figures. The network map shows where known leaks occurred relative to pipes and pressure sensors. The alarm timeline shows when the known leaks were active and when the three evaluated detectors raised alarms. Both scripts read existing files and generate figures independently of the database, ETL pipeline, and detection algorithms.

## Directory structure

```text
visualizations/
├── .gitignore
├── README.md
├── plot_network.py
├── plot_alarm_timeline.py
├── tests/
│   ├── test_network.py
│   ├── test_alarm_timeline.py
│   └── fixtures/            # Synthetic GeoJSON and CSV inputs
└── figures/                 # Generated report outputs, ignored by Git
    └── synthetic/           # Generated synthetic previews
```

## Prerequisites

The project requires Python 3.10 or newer. The visualization suite was verified on Windows with Python 3.12. It uses Matplotlib 3.9 or newer and pandas 2.2 or newer, both declared in [requirements.txt](../requirements.txt). No database connection is required when the exports are available.

Use the existing repository `.venv` if available. For a fresh setup, run these commands from the repository root in PowerShell using a compatible `python` on PATH.

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install 'matplotlib>=3.9' 'pandas>=2.2'
```

## Input data

Use Luca’s full exports in `results/`. See [the pipeline output specification](../docs/data-outputs.md) for column definitions and export conventions. GeoJSON inputs are FeatureCollections. The map uses local Cartesian EPANET x/y coordinates with equal axis scaling. Exported timestamps are local network time without a time-zone offset. The CSVs use a space between date and time, and the GeoJSON export uses `T`.

| File | Geometry or row type | Expected properties or columns |
|---|---|---|
| `network_nodes.geojson` | Point per junction, reservoir, or tank | `node_id`, `node_type`, `elevation_m` |
| `network_pipes.geojson` | Two-endpoint LineString per pipe, pump, or valve | `link_id`, `link_type`, `start_node`, `end_node`, `length_m`, `diameter_m`, `leak_ids` |
| `sensors.geojson` | Point per sensor | `sensor_id`, `sensor_type`, `element_id`, `node_id`, `link_id`, `unit` |
| `leaks.geojson` | Two-endpoint LineString per leak event | `leak_id`, `link_id`, `start_ts`, `end_ts`, `peak_ts`, `leak_diameter_m`, `leak_type` |
| `leak_events.csv` | One row per ground-truth leak | Same seven fields as `leaks.geojson` |
| `alarm_episodes.csv` | One row per evaluated episode | `episode_id`, `start_ts`, `end_ts`, `n_alarm_steps`, `leak_id`, `outcome`, `top_sensors`, `detector`, `run_id` |

## Network map

[`plot_network.py`](plot_network.py) loads and validates GeoJSON in `load_network` and `load_features`. `pressure_sensors` selects pressure sensors, `classify_leaks` selects active leaks and groups their links by onset category, and `draw_network` renders the layers.

Gray lines show network links, and small gray dots show junctions. Green circles mark pressure sensors. Triangles mark reservoirs and squares mark tanks, both labeled by node ID. Solid blue shows links with a leak that started in the selected year. Dashed orange shows links with a leak that started earlier and was still active in that year. Multiple events on a link are drawn once per category, and a link in both categories shows both strokes.

Run these commands from the repository root.

```powershell
& .\.venv\Scripts\python.exe -B visualizations/plot_network.py --input-dir results --year 2019
& .\.venv\Scripts\python.exe -B visualizations/plot_network.py --input-dir visualizations/tests/fixtures --synthetic
```

Actual outputs are `figures/network_map_2019.png` and `figures/network_map_2019.pdf`. Synthetic outputs are `figures/synthetic/synthetic_network_map_2019.png` and `figures/synthetic/synthetic_network_map_2019.pdf`. Output paths in this README are relative to `visualizations/`.

## Leakage alarm timeline

[`plot_alarm_timeline.py`](plot_alarm_timeline.py) validates the CSVs in `load_data`, clips visible intervals to the selected year in `clip_intervals`, and assigns overlapping leaks to separate sub-lanes in `stack_leaks`. `draw_timeline` aligns all panels on one month axis.

The top panel shows ground-truth leak lifetimes. Solid blue marks onsets in the selected year, and dashed orange marks carryovers. The detector panels show Night-flow Baseline (`threshold_baseline`), CUSUM (`cusum`), and Isolation Forest (`isolation_forest`). Green circles mark the start of detection episodes, and purple crosses mark the start of false alarm episodes. The line and end tick show the displayed episode span. A single-timestamp episode appears as a marker alone.

The figure uses the pipeline’s exported outcome labels. An episode counts as a detection when the evaluator matches its start to an eligible, previously unmatched target within the evaluation window. Overlap with an active leak is insufficient. An episode’s plotted span may also contain gaps between individual alarm steps. See [the evaluator](../src/leakdetect/evaluate.py) for the matching and grouping rules.

Run these commands from the repository root.

```powershell
& .\.venv\Scripts\python.exe -B visualizations/plot_alarm_timeline.py --input-dir results --year 2019
& .\.venv\Scripts\python.exe -B visualizations/plot_alarm_timeline.py --input-dir visualizations/tests/fixtures --synthetic
```

Actual outputs are `figures/alarm_timeline_2019.png` and `figures/alarm_timeline_2019.pdf`. Synthetic outputs are `figures/synthetic/synthetic_alarm_timeline_2019.png` and `figures/synthetic/synthetic_alarm_timeline_2019.pdf`.

## Command-line arguments

Both scripts accept these options. Default directories are resolved from the script location. Explicit relative paths are resolved from the current working directory.

| Argument | Default | Behavior |
|---|---|---|
| `--input-dir` | Repository `results/` | Directory containing the required exports. Missing files produce an error. |
| `--output-dir` | `visualizations/figures/` | Base directory for the PNG and PDF. |
| `--year` | `2019` | Selects the display year and changes the output filename. It does not change the exported detector run. |
| `--synthetic` | Off | Adds the **SYNTHETIC TEST DATA** label and writes `synthetic_`-prefixed files in the `synthetic/` output subdirectory. The repository’s fixture directory requires this flag. |
| `--overwrite` | Off | Enables intentional regeneration of an existing output pair in the selected mode. |

## Automated testing

Run the map suite, the timeline suite, or all 28 tests from the repository root.

```powershell
& .\.venv\Scripts\python.exe -B -m unittest discover -s visualizations/tests -p test_network.py -v
& .\.venv\Scripts\python.exe -B -m unittest discover -s visualizations/tests -p test_alarm_timeline.py -v
& .\.venv\Scripts\python.exe -B -m unittest discover -s visualizations/tests -v
```

The 13 map tests and 15 timeline tests use deterministic fixtures with the export schemas and temporary directories for generated outputs. They cover missing and malformed inputs, geometry and timestamp validation, leak filtering and clipping, overlapping intervals, single-timestamp alarms, empty alarm exports, figure layout, PNG and PDF generation, and protection of existing outputs. Overwrite regression tests verify that staging files are created directly beside the destination and existing outputs survive a render failure.

## Actual data validation

The counts below were verified against Luca’s supplied BattLeDIM experimental run. They describe those exports. The scripts derive counts and plot layers from their inputs.

The map inputs contain **785 nodes**, **909 links**, and **119 sensors**, of which **33 are pressure sensors**. In 2019, **19 leaks started** and **four earlier leaks carried over**, for 23 active leakage events.

| Detector | Detections | False alarms | Total episodes |
|---|---:|---:|---:|
| Night-flow Baseline | 9 | 14 | 23 |
| CUSUM | 14 | 34 | 48 |
| Isolation Forest | 13 | 21 | 34 |
| **Total** | **36** | **69** | **105** |

## Generated figures

Each script writes a 300 DPI PNG for raster use and a vector PDF for scalable report placement. Use the timeline at full width across both columns in the IEEE report so the month labels and tightly spaced alarms remain readable.

`figures/` is ignored by Git because the outputs can be regenerated from the scripts and exports. The directory keeps actual report files at its root and labeled synthetic previews under `synthetic/`. Existing figures are protected by default. With `--overwrite`, both new figures are rendered to staging files beside their destinations before either existing file is replaced. This lets the staging files inherit the destination directory’s Windows permissions.

## Known limitations

- The scripts depend on the documented CSV and GeoJSON schemas. Export changes may require input validation or parser updates.
- Closely spaced alarm episodes can be difficult to distinguish at annual scale.
- The map uses local EPANET coordinates. A geographic basemap would require a separate coordinate reference.
- The scripts visualize supplied leak records and episode outcomes. They do not detect leaks or independently recalculate detection outcomes.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Missing input file | Check `--input-dir` and the filenames in the input table. Use the full exports. For a fixture run, supply both the fixture directory and `--synthetic`. |
| Invalid input schema | Check the file, feature, or data row named in the error. Confirm the expected columns, geometry, detector identifiers, outcomes, and local timestamp format against the export specification. |
| Missing Python dependency | Run the script with the repository’s `.venv\Scripts\python.exe`. For a fresh environment, follow the prerequisite setup. |
| Output already exists | Choose a different `--output-dir` to keep both versions, or add `--overwrite` to replace the matching PNG and PDF. |
| Windows application cannot open a figure | Check that your account has read access to the figure and its output directory and that the file is available locally. Regenerate with the current script in an output directory your account can read. If replacement fails while the figure is open, close the viewer and retry. |
