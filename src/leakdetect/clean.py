"""Workstream B: Loading, data quality (Veracity) and resampling.

Owner: Luca

Data is handled as WIDE frames: a DatetimeIndex 'ts' and one column per sensor
(element ID, e.g. 'n1'). Three ways to get one:
  * load_wide_from_db   - pull raw 5-min readings from PostgreSQL, pivot in pandas
  * resample_sql        - let PostgreSQL aggregate to N-minute bins first (date_bin)
  * load_wide_from_csv  - read the raw CSVs directly (fast, no DB; used in sweeps)

Handling policy (documented in docs/ml-notes.md): gaps of up to 30 minutes are
linearly interpolated, longer gaps stay NaN. The BattLeDIM files turned out to have
no gaps at all, but the pipeline does not assume that.

Usage:
    python -m leakdetect.clean          # writes results/data_quality.csv
"""

import pandas as pd
from sqlalchemy import Engine, text

from leakdetect.config import BASE_FREQ_MINUTES, RESULTS_DIR, YEARS

# A sensor whose value does not change for a whole day is "flat" (stuck sensor).
FLAT_RUN_STEPS = 24 * 60 // BASE_FREQ_MINUTES


# --------------------------------------------------------------------------- loading

def _sensor_order(engine: Engine, sensor_type: str) -> list[str]:
    """Element IDs of one sensor type, in sensor_id order (the CSV column order)."""
    sql = text("SELECT element_id FROM sensors WHERE sensor_type = :t ORDER BY sensor_id")
    with engine.connect() as conn:
        return [row[0] for row in conn.execute(sql, {"t": sensor_type})]


def load_wide_from_db(engine: Engine, sensor_type: str, start: str, end: str) -> pd.DataFrame:
    """Raw readings of one sensor type in [start, end), pivoted to a wide frame."""
    sql = text("""
        SELECT r.ts, s.element_id, r.value
        FROM readings r
        JOIN sensors s USING (sensor_id)
        WHERE s.sensor_type = :t AND r.ts >= :start AND r.ts < :end
    """)
    long = pd.read_sql(sql, engine, params={"t": sensor_type, "start": start, "end": end})
    wide = long.pivot(index="ts", columns="element_id", values="value")
    return wide[_sensor_order(engine, sensor_type)].astype("float64")


def resample_sql(engine: Engine, sensor_type: str, start: str, end: str, freq_minutes: int) -> pd.DataFrame:
    """Same as load_wide_from_db + resample, but PostgreSQL does the averaging.

    date_bin (PostgreSQL 14+) maps each timestamp to the start of its N-minute
    bin, so only one row per bin and sensor is sent to Python instead of N/5.
    """
    sql = text("""
        SELECT date_bin(make_interval(mins => :m), r.ts, TIMESTAMP '2018-01-01') AS ts,
               s.element_id,
               AVG(r.value) AS value
        FROM readings r
        JOIN sensors s USING (sensor_id)
        WHERE s.sensor_type = :t AND r.ts >= :start AND r.ts < :end
        GROUP BY 1, 2
    """)
    params = {"m": freq_minutes, "t": sensor_type, "start": start, "end": end}
    long = pd.read_sql(sql, engine, params=params)
    wide = long.pivot(index="ts", columns="element_id", values="value").sort_index()
    return wide[_sensor_order(engine, sensor_type)].astype("float64")


def load_wide_from_csv(sensor_type: str, years=YEARS) -> pd.DataFrame:
    """Raw readings straight from the CSV files (no database needed)."""
    from leakdetect.ingest import read_scada  # local import: ingest pulls in wntr
    return pd.concat([read_scada(year, sensor_type) for year in years])


# --------------------------------------------------------------------------- quality

def quality_report(df: pd.DataFrame, freq_minutes: int = BASE_FREQ_MINUTES) -> pd.DataFrame:
    """One row per sensor: missing values, duplicate/missing timestamps, flat runs, ranges."""
    expected = pd.date_range(df.index.min(), df.index.max(), freq=f"{freq_minutes}min")
    missing_ts = len(expected.difference(df.index))
    duplicate_ts = int(df.index.duplicated().sum())

    rows = []
    for col in df.columns:
        s = df[col]
        # Length of each run of identical consecutive values; a run >= one day is flat.
        run_id = (s != s.shift()).cumsum()
        run_lengths = s.groupby(run_id).size()
        rows.append({
            "sensor": col,
            "rows": len(s),
            "missing_values": int(s.isna().sum()),
            "missing_timestamps": missing_ts,
            "duplicate_timestamps": duplicate_ts,
            "flat_runs_ge_1day": int((run_lengths >= FLAT_RUN_STEPS).sum()),
            "longest_flat_run_steps": int(run_lengths.max()),
            "zeros": int((s == 0).sum()),
            "negatives": int((s < 0).sum()),
            "min": s.min(),
            "mean": s.mean(),
            "max": s.max(),
        })
    return pd.DataFrame(rows)


def fill_short_gaps(df: pd.DataFrame, max_gap_minutes: int = 30) -> pd.DataFrame:
    """Put the frame on a regular grid; interpolate gaps up to max_gap_minutes only."""
    df = df[~df.index.duplicated(keep="first")]
    freq = pd.infer_freq(df.index[:100]) or f"{BASE_FREQ_MINUTES}min"
    df = df.asfreq(freq)
    step_minutes = pd.Timedelta(freq).total_seconds() / 60
    limit = int(max_gap_minutes // step_minutes)
    return df.interpolate(method="time", limit=limit, limit_area="inside")


# --------------------------------------------------------------------------- resampling

def resample(df: pd.DataFrame, freq_minutes: int) -> pd.DataFrame:
    """Change the measurement frequency.

    Coarser than 5 min: average each bin (labelled by its start).
    Finer than 5 min: SYNTHETIC upsampling by linear interpolation in time. This only
    creates more (smooth) rows to test scalability; it adds no new information.
    """
    if freq_minutes >= BASE_FREQ_MINUTES:
        return df.resample(f"{freq_minutes}min").mean()
    return df.resample(f"{freq_minutes}min").asfreq().interpolate(method="time")


def main() -> None:
    from leakdetect.config import SENSOR_FILES
    reports = []
    for sensor_type in SENSOR_FILES:
        for year in YEARS:
            report = quality_report(load_wide_from_csv(sensor_type, years=[year]))
            report.insert(0, "year", year)
            report.insert(1, "sensor_type", sensor_type)
            reports.append(report)
    out = pd.concat(reports, ignore_index=True)
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / "data_quality.csv"
    out.to_csv(path, index=False)
    summary = out.groupby(["sensor_type", "year"])[
        ["missing_values", "missing_timestamps", "duplicate_timestamps", "flat_runs_ge_1day", "zeros", "negatives"]
    ].sum()
    print(summary.to_string())
    print(f"\nPer-sensor report written to {path}")


if __name__ == "__main__":
    main()
