"""Timing and memory measurement for the scalability experiments.

measure(fn) runs fn once and returns (result, seconds, peak_mb). Peak memory is the
process RSS (psutil) sampled every 20 ms in a background thread, minus what was in
use before. Very short spikes can be missed, which is fine for stages that take seconds.
"""

import threading
import time

import psutil


def measure(fn, *args, **kwargs):
    proc = psutil.Process()
    baseline = proc.memory_info().rss
    peak = baseline
    done = threading.Event()

    def sample():
        nonlocal peak
        while not done.is_set():
            peak = max(peak, proc.memory_info().rss)
            time.sleep(0.02)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    t0 = time.perf_counter()
    try:
        result = fn(*args, **kwargs)
    finally:
        seconds = time.perf_counter() - t0
        done.set()
        sampler.join()
    peak = max(peak, proc.memory_info().rss)
    return result, seconds, (peak - baseline) / 1e6
