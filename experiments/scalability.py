"""Workstream E: Scalability of the detection pipeline (computation only, no DB).

Owner: Luca

Each sweep runs the same pipeline as detection_benchmark.py (features -> fit ->
calibrate on 2018 -> score 2019) while changing ONE thing, and records runtime,
throughput (sensor readings processed per second), peak memory (psutil, see
leakdetect.perf) and, where it is meaningful, detection quality.

  sensors    5 / 10 / 20 / 33 pressure sensors (random subsets, fixed seed), plus
             33 pressure + 82 AMR demand meters = 115 (runtime only: AMR demand is
             not a pressure signal, so quality is not comparable)
  frequency  60 / 30 / 15 / 5 min, plus 1 min by SYNTHETIC upsampling (linear
             interpolation, adds rows but no information; runtime only)
  volume     1 month / 6 months / 1 year / 2 years of 5-min data (runtime only)
  latency    per-new-reading cost in a streaming setting: given today's fitted
             model, how long to turn ONE new 5-min reading of all sensors into
             alarm decisions

Usage:
    python experiments/scalability.py                       # all sweeps (full; ~15-30 min)
    python experiments/scalability.py --only sensors latency
    python experiments/scalability.py --quick               # smaller grids (VM / smoke test)
Output: results/scalability_<sweep>.csv
"""

import argparse
import time

import numpy as np
import pandas as pd

from leakdetect import clean, features, labels
from leakdetect.config import RESULTS_DIR
from leakdetect.detectors import calibrate_threshold
from leakdetect.detectors.ml import IsolationForestDetector
from leakdetect.detectors.statistical import CusumDetector
from leakdetect.evaluate import evaluate_alarms
from leakdetect.perf import measure

TEST_START, TEST_END = "2019-01-01", "2020-01-01"


def load_raw():
    print("Loading CSVs...", flush=True)
    return {
        "pressure": clean.load_wide_from_csv("pressure"),
        "flow": clean.load_wide_from_csv("flow"),
        "level": clean.load_wide_from_csv("level"),
        "demand": clean.load_wide_from_csv("demand"),
        "leaks": labels.leak_events_from_file(),
        "tank_area": features.tank_area_m2(),
    }


def run_pipeline(signals: pd.DataFrame, raw: dict, calibrate: bool = True) -> list[dict]:
    """Features + CUSUM + Isolation Forest on `signals` (wide, any frequency).

    Returns one record per detector with timings, memory and (if calibrate) metrics.
    Without calibration the thresholds stay at +inf: only the cost is measured.
    """
    print(f"    building features ({signals.shape[1]} sensors x {len(signals):,} rows)...", flush=True)
    X, t_feat, mem_feat = measure(features.build_features, signals, raw["flow"], raw["level"], raw["tank_area"])
    n_readings = signals.size
    train, test = X[X.index < TEST_START], X[X.index >= TEST_START]
    if len(test) == 0:                       # volume sweep with < 1 year: score everything
        train, test = X, X
    leaks = raw["leaks"]
    train_targets = labels.target_leaks(leaks, train.index[0], TEST_START)
    test_targets = labels.target_leaks(leaks, TEST_START, TEST_END)

    records = []
    for det in (CusumDetector(), IsolationForestDetector()):
        _, t_fit, mem_fit = measure(det.fit, train)
        t_cal = 0.0
        if calibrate:
            _, t_cal, _ = measure(calibrate_threshold, det, train, train_targets, train.index[0], TEST_START)
        is_alarm, t_score, mem_score = measure(det.predict, test)
        rec = {
            "detector": det.name, "n_sensors": signals.shape[1], "rows": len(signals),
            "readings": n_readings, "features_s": t_feat, "fit_s": t_fit, "calibrate_s": t_cal,
            "score_s": t_score, "score_us_per_step": 1e6 * t_score / len(test),
            "pipeline_s": t_feat + t_fit + t_score,
            "throughput_readings_per_s": n_readings / (t_feat + t_fit + t_score),
            "peak_mem_mb": max(mem_feat, mem_fit, mem_score),
        }
        if calibrate:
            m, _, _ = evaluate_alarms(is_alarm, test_targets, TEST_START, TEST_END)
            rec.update(leaks_detected=m["leaks_detected"], leaks_total=m["leaks_total"],
                       false_alarms_per_week=m["false_alarms_per_week"], median_delay_h=m["median_delay_h"])
        records.append(rec)
        print(f"    {det.name:<17} features {t_feat:6.1f}s  fit {t_fit:5.1f}s  score {t_score:6.1f}s  "
              f"mem {rec['peak_mem_mb']:6.0f} MB" +
              (f"  detected {rec['leaks_detected']}/{rec['leaks_total']}" if calibrate else ""), flush=True)
    return records


def sweep_sensors(raw: dict, quick: bool, save) -> pd.DataFrame:
    freq = 60
    pressure = clean.resample(raw["pressure"], freq)
    rng = np.random.default_rng(0)
    rows = []
    for n in ([5, 33] if quick else [5, 10, 20, 33]):
        cols = sorted(rng.choice(pressure.columns, n, replace=False)) if n < pressure.shape[1] else list(pressure.columns)
        print(f"  sensors={n}", flush=True)
        rows += [dict(r, sensor_set="pressure") for r in run_pipeline(pressure[cols], raw)]
        save(rows)
    # 115 sensors: pressure + AMR demand meters (renamed so IDs don't collide).
    demand = clean.resample(raw["demand"], freq).add_prefix("amr_")
    print("  sensors=115 (pressure + AMR, runtime only)", flush=True)
    rows += [dict(r, sensor_set="pressure+amr") for r in run_pipeline(pd.concat([pressure, demand], axis=1), raw, calibrate=False)]
    save(rows)
    return pd.DataFrame(rows)


def sweep_frequency(raw: dict, quick: bool, save) -> pd.DataFrame:
    rows = []
    for freq in ([60, 15] if quick else [60, 30, 15, 5, 1]):
        print(f"  freq={freq} min", flush=True)
        synthetic = freq < 5
        signals = clean.resample(raw["pressure"], freq)
        recs = run_pipeline(signals, raw, calibrate=not synthetic)
        rows += [dict(r, freq_minutes=freq, synthetic=synthetic) for r in recs]
        save(rows)
    return pd.DataFrame(rows)


def sweep_volume(raw: dict, quick: bool, save) -> pd.DataFrame:
    spans = {"1 month": "2018-02-01", "6 months": "2018-07-01", "1 year": "2019-01-01", "2 years": "2020-01-01"}
    if quick:
        spans = {k: spans[k] for k in ("1 month", "1 year")}
    rows = []
    for label, end in spans.items():
        print(f"  volume={label}", flush=True)
        signals = raw["pressure"][raw["pressure"].index < end]     # 5-min data
        recs = run_pipeline(signals, raw, calibrate=False)
        rows += [dict(r, volume=label) for r in recs]
        save(rows)
    return pd.DataFrame(rows)


def sweep_latency(raw: dict, quick: bool, save, n_steps: int = 2000) -> pd.DataFrame:
    """Streaming cost per new 5-min reading of all 33 pressure sensors.

    Once a day the ridge model is refitted (cost reported separately as
    daily_refit_ms). For every new reading we then need: predict each sensor from
    the others (one matrix-vector product), z-score, update the 6 h smoothing,
    and update the detector (CUSUM: one step; Isolation Forest: score one row).
    """
    P = raw["pressure"]
    ref = P["2019-06-01":"2019-06-14 23:55"].to_numpy()
    new = P["2019-06-15":].to_numpy()[:n_steps]
    window = features.SMOOTH_HOURS * 12                           # 6 h of 5-min steps

    t0 = time.perf_counter()
    mean = ref.mean(axis=0)
    B = features.ridge_coefficients(ref - mean, features.RIDGE_ALPHA)
    std = np.maximum(((ref - mean) - (ref - mean) @ B).std(axis=0), features.MIN_STD)
    refit_ms = 1000 * (time.perf_counter() - t0)

    # Isolation Forest fitted once on hourly 2018 features (as in the benchmark).
    X = features.build_features(clean.resample(P, 60), raw["flow"], raw["level"], raw["tank_area"])
    iforest = IsolationForestDetector().fit(X[X.index < TEST_START])
    cusum = CusumDetector()

    rows = []
    for name in ("features_only", "cusum", "isolation_forest"):
        recent = np.zeros((window, ref.shape[1]))
        S = np.zeros(ref.shape[1])
        t0 = time.perf_counter()
        for i, x in enumerate(new):
            z = ((x - mean) - (x - mean) @ B) / std                  # residual z-scores
            recent[i % window] = z                                    # ring buffer, 6 h
            z_smooth = recent.mean(axis=0)
            if name == "cusum":
                S = np.maximum(0.0, S + np.clip(-z_smooth, 0, None) - cusum.k)
            elif name == "isolation_forest":
                # Same one-sided inputs as detectors.ml.one_sided (night-flow part 0 here).
                row = np.append(np.clip(-z_smooth, 0, None), 0.0).reshape(1, -1)
                iforest.model.score_samples(row)
        per_step_ms = 1000 * (time.perf_counter() - t0) / len(new)
        rows.append({"stage": name, "n_sensors": ref.shape[1], "per_reading_ms": per_step_ms,
                     "max_readings_per_s": 1000 / per_step_ms, "daily_refit_ms": refit_ms})
        print(f"    {name:<17} {per_step_ms:7.3f} ms per new reading (refit once a day: {refit_ms:.1f} ms)", flush=True)
        save(rows)
    return pd.DataFrame(rows)


SWEEPS = {"sensors": sweep_sensors, "frequency": sweep_frequency, "volume": sweep_volume, "latency": sweep_latency}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="+", choices=list(SWEEPS), default=list(SWEEPS))
    parser.add_argument("--quick", action="store_true", help="smaller grids for a smoke test")
    args = parser.parse_args()

    raw = load_raw()
    RESULTS_DIR.mkdir(exist_ok=True)
    for name in args.only:
        print(f"\n== {name} ==", flush=True)
        out = RESULTS_DIR / f"scalability_{name}{'_quick' if args.quick else ''}.csv"
        # Results are written after EVERY configuration, so stopping the script
        # (Ctrl+C) keeps everything finished so far.
        save = lambda rows, out=out: pd.DataFrame(rows).to_csv(out, index=False)
        SWEEPS[name](raw, args.quick, save)
        print(f"  -> {out}")


if __name__ == "__main__":
    main()
