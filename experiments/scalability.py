"""Workstream E: Scalability experiments.

Owner: TBD

Sweep (record runtime, throughput, peak memory via psutil, query latency):
  * sensor count: e.g. 5, 10, 20, 33 pressure sensors (+ demand sensors for more)
  * measurement frequency: 60, 30, 15, 5 min (and synthetic upsampling, e.g. 1 min,
    to go beyond the dataset)
  * data volume: 1 month, 6 months, 1 year, 2 years
Stages to time: ingest (COPY vs to_sql), feature queries (indexed vs. not),
detector fit/score. Save CSVs to results/ and plots for the report.
"""

if __name__ == "__main__":
    raise NotImplementedError
