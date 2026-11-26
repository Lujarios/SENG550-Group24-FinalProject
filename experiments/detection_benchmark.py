"""Workstream E: Compare all detectors, calibrated on 2018 and tested on 2019.

Owner: Luca

Steps:
  1. Load pressure / flow / tank level data (from PostgreSQL by default).
  2. Build features (features.build_features).
  3. For each detector: fit on 2018, calibrate the alarm threshold on 2018 (best
     2018 event F1), score 2019, evaluate (7-day window + chance level + whole-
     lifetime window), localize every detected leak.
  4. Store each run in detection_runs / alarms / alarm_episodes and write CSVs
     to results/ for the visualization teammates (see docs/data-outputs.md).

Usage:
    python experiments/detection_benchmark.py                  # data from PostgreSQL
    python experiments/detection_benchmark.py --source csv     # straight from the CSVs
    python experiments/detection_benchmark.py --no-db          # don't write runs to the DB
"""

import argparse
import time
import tracemalloc

import pandas as pd

from leakdetect import clean, features, labels
from leakdetect.config import RESULTS_DIR, TEST_YEAR
from leakdetect.db import get_engine, init_schema
from leakdetect.detectors import calibrate_threshold
from leakdetect.detectors.baseline import ThresholdBaseline
from leakdetect.detectors.ml import IsolationForestDetector
from leakdetect.detectors.statistical import CusumDetector
from leakdetect.evaluate import chance_detections, evaluate_alarms, save_run
from leakdetect.localize import localize_detections, pipe_graph

TEST_START, TEST_END = f"{TEST_YEAR}-01-01", f"{TEST_YEAR + 1}-01-01"


def load_inputs(source: str, freq_minutes: int, engine=None):
    """Returns (pressures at freq, flows at 5 min, levels at 5 min, nodes, links, leaks)."""
    if source == "db":
        start, end = "2018-01-01", TEST_END
        pressures = clean.resample_sql(engine, "pressure", start, end, freq_minutes)
        flows = clean.load_wide_from_db(engine, "flow", start, end)
        levels = clean.load_wide_from_db(engine, "level", start, end)
        nodes = pd.read_sql("SELECT * FROM network_nodes", engine)
        links = pd.read_sql("SELECT * FROM network_links", engine)
        leaks = labels.leak_events_from_db(engine)
    else:
        import wntr
        from leakdetect.config import NETWORK_FILE
        from leakdetect.ingest import network_tables
        pressures = clean.resample(clean.load_wide_from_csv("pressure"), freq_minutes)
        flows = clean.load_wide_from_csv("flow")
        levels = clean.load_wide_from_csv("level")
        nodes, links = network_tables(wntr.network.WaterNetworkModel(str(NETWORK_FILE)))
        leaks = labels.leak_events_from_file()
    return pressures, flows, levels, nodes, links, leaks


def run_detector(det, train, test, train_targets, test_targets):
    """Fit + calibrate on train, predict test. Returns timing/memory info too."""
    tracemalloc.start()
    t0 = time.perf_counter()
    det.fit(train)
    t_fit = time.perf_counter() - t0
    calibration = calibrate_threshold(det, train, train_targets, train.index[0], TEST_START)
    t_cal = time.perf_counter() - t0 - t_fit
    t1 = time.perf_counter()
    scores = det.score(test)
    is_alarm = det.predict(test, scores)
    t_score = time.perf_counter() - t1
    peak_mb = tracemalloc.get_traced_memory()[1] / 1e6
    tracemalloc.stop()
    timing = {"fit_s": t_fit, "calibrate_s": t_cal, "score_s": t_score,
              "score_ms_per_step": 1000 * t_score / len(test), "peak_memory_mb": peak_mb}
    return scores, is_alarm, calibration, timing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", choices=["db", "csv"], default="db")
    parser.add_argument("--freq", type=int, default=60, help="measurement frequency in minutes")
    parser.add_argument("--no-db", action="store_true", help="don't store runs in PostgreSQL")
    args = parser.parse_args()

    engine = get_engine() if (args.source == "db" or not args.no_db) else None
    if engine is not None:
        init_schema(engine)   # idempotent: creates tables added since the DB was set up
    t0 = time.perf_counter()
    pressures, flows, levels, nodes, links, leaks = load_inputs(args.source, args.freq, engine)
    t_load = time.perf_counter() - t0
    X = features.build_features(pressures, flows, levels, features.tank_area_m2())
    t_feat = time.perf_counter() - t0 - t_load
    print(f"Loaded data in {t_load:.1f}s ({args.source}), built features {X.shape} in {t_feat:.1f}s")

    train, test = X[X.index < TEST_START], X[X.index >= TEST_START]
    train_targets = labels.target_leaks(leaks, train.index[0], TEST_START)
    test_targets = labels.target_leaks(leaks, TEST_START, TEST_END)
    G = pipe_graph(nodes, links)
    print(f"Targets: {len(train_targets)} leaks in 2018 (calibration), {len(test_targets)} in 2019 (test)\n")

    detectors = [ThresholdBaseline(), CusumDetector(), IsolationForestDetector()]
    metric_rows, leak_rows, episode_rows, score_rows = [], [], [], []
    RESULTS_DIR.mkdir(exist_ok=True)

    for det in detectors:
        scores, is_alarm, calibration, timing = run_detector(det, train, test, train_targets, test_targets)
        calibration.to_csv(RESULTS_DIR / f"calibration_{det.name}.csv", index=False)

        metrics, episodes, matched = evaluate_alarms(is_alarm, test_targets, TEST_START, TEST_END)
        full, _, _ = evaluate_alarms(is_alarm, test_targets, TEST_START, TEST_END, window_days=None)
        chance = chance_detections(metrics["episodes"], test_targets, test.index)
        loc = localize_detections(test, matched, G, links)

        # Top-ranked sensors for every episode (also false alarms), for the map.
        episodes["top_sensors"] = [
            ",".join(c.removeprefix("z_") for c in (-test.loc[ts, features.pressure_columns(test)])
                     .sort_values(ascending=False).index[:3])
            for ts in episodes["start_ts"]
        ]
        run_id = None
        if engine is not None and not args.no_db:
            run_id = save_run(engine, det.name, det.params(), len(features.pressure_columns(X)), args.freq,
                              "2018", str(TEST_YEAR), sum(timing[k] for k in ("fit_s", "calibrate_s", "score_s")),
                              timing["peak_memory_mb"], scores, is_alarm, episodes)

        metric_rows.append({
            "run_id": run_id, "detector": det.name, "threshold": det.threshold, "freq_minutes": args.freq,
            **metrics,
            "chance_detected": chance,
            "leaks_detected_full_window": full["leaks_detected"],
            "loc_top1_median_m": loc["top1_m"].median() if len(loc) else None,
            "loc_top3_median_m": loc["top3_m"].median() if len(loc) else None,
            "loc_random1_median_m": loc["random1_m"].median() if len(loc) else None,
            "loc_random3_median_m": loc["random3_m"].median() if len(loc) else None,
            **timing,
        })
        leak_rows.append(matched.merge(loc, on=["leak_id", "link_id"], how="left").assign(detector=det.name))
        episode_rows.append(episodes.assign(detector=det.name, run_id=run_id))
        score_rows.append(pd.DataFrame({"ts": scores.index, "detector": det.name, "score": scores.to_numpy(),
                                        "threshold": det.threshold, "is_alarm": is_alarm.to_numpy()}))
        print(f"{det.name:<20} detected {metrics['leaks_detected']:>2}/{metrics['leaks_total']} "
              f"(chance {chance:4.1f}) | false alarms/week {metrics['false_alarms_per_week']:.2f} | "
              f"median delay {metrics['median_delay_h']:.0f} h | "
              f"localization top-1 median {metric_rows[-1]['loc_top1_median_m'] or float('nan'):.0f} m "
              f"(random {metric_rows[-1]['loc_random1_median_m'] or float('nan'):.0f} m)")

    pd.DataFrame(metric_rows).to_csv(RESULTS_DIR / "detection_metrics.csv", index=False)
    pd.concat(leak_rows).to_csv(RESULTS_DIR / "leak_detection.csv", index=False)
    pd.concat(episode_rows).to_csv(RESULTS_DIR / "alarm_episodes.csv", index=False)
    pd.concat(score_rows).to_csv(RESULTS_DIR / "scores_2019.csv", index=False)
    test.to_csv(RESULTS_DIR / "features_2019.csv")
    print(f"\nResults written to {RESULTS_DIR}")


if __name__ == "__main__":
    main()
