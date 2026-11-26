-- SENG 550 Project #27: Water Leakage Detection
-- PostgreSQL schema for the BattLeDIM (L-Town) dataset.
--
-- Design notes
--  * readings is stored in LONG format (one row per sensor per timestamp) so the
--    table shape does not change as sensors are added. The raw CSVs are WIDE
--    (one column per sensor); comparing the two layouts is a candidate experiment.
--  * Primary key (sensor_id, ts) supports per-sensor time-range scans; a BRIN
--    index on ts is cheap for append-only time-series data. Index choices are
--    meant to be benchmarked, not taken as final.
--  * Run:  psql -d water_leakage -f db/schema.sql

CREATE TABLE IF NOT EXISTS sensors (
    sensor_id    TEXT PRIMARY KEY,                 -- e.g. 'n1' (pressure node), 'PUMP_1' (flow)
    sensor_type  TEXT NOT NULL
                 CHECK (sensor_type IN ('pressure', 'flow', 'level', 'demand')),
    unit         TEXT
);

CREATE TABLE IF NOT EXISTS readings (
    sensor_id  TEXT NOT NULL REFERENCES sensors (sensor_id),
    ts         TIMESTAMP NOT NULL,
    value      DOUBLE PRECISION,
    PRIMARY KEY (sensor_id, ts)
);

CREATE INDEX IF NOT EXISTS readings_ts_brin ON readings USING BRIN (ts);

-- Ground-truth leak events (from the BattLeDIM leakage configuration files).
CREATE TABLE IF NOT EXISTS leak_events (
    leak_id          SERIAL PRIMARY KEY,
    link_id          TEXT NOT NULL,                -- pipe id, e.g. 'p257'
    start_ts         TIMESTAMP NOT NULL,
    end_ts           TIMESTAMP NOT NULL,
    peak_ts          TIMESTAMP,
    leak_diameter_m  DOUBLE PRECISION,
    leak_type        TEXT CHECK (leak_type IN ('abrupt', 'incipient')),
    UNIQUE (link_id, start_ts)
);

-- One row per detector execution (method + config + scale), so every number in
-- the report traces back to a run.
CREATE TABLE IF NOT EXISTS detection_runs (
    run_id         SERIAL PRIMARY KEY,
    method         TEXT NOT NULL,                  -- e.g. 'threshold_baseline', 'cusum', 'isolation_forest'
    params         JSONB,
    n_sensors      INTEGER,
    freq_minutes   INTEGER,
    train_period   TEXT,
    test_period    TEXT,
    runtime_s      DOUBLE PRECISION,
    peak_memory_mb DOUBLE PRECISION,
    created_at     TIMESTAMP NOT NULL DEFAULT now()
);

-- Network-level alarm output of a run (anomaly score per timestamp).
CREATE TABLE IF NOT EXISTS alarms (
    run_id    INTEGER NOT NULL REFERENCES detection_runs (run_id) ON DELETE CASCADE,
    ts        TIMESTAMP NOT NULL,
    score     DOUBLE PRECISION,
    is_alarm  BOOLEAN NOT NULL,
    PRIMARY KEY (run_id, ts)
);
