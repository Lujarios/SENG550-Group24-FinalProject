-- SENG 550 Project #27: Water Leakage Detection
-- PostgreSQL schema for the BattLeDIM (L-Town) dataset.
-- Owner: Luca
--
-- Design notes
--  * readings is stored in LONG format (one row per sensor per timestamp) so the
--    table shape does not change as sensors are added. The raw CSVs are WIDE
--    (one column per sensor); experiments/ compares the two layouts.
--  * sensor_id is a SMALLINT surrogate key: a node can carry two sensors
--    (e.g. n1 has a pressure sensor AND an AMR demand meter), so the element ID
--    alone is not unique. SMALLINT (2 bytes) + REAL (4 bytes) also keeps the
--    ~25M-row readings table small; values have 2 decimals, so REAL is enough.
--  * Primary key (sensor_id, ts) supports per-sensor time-range scans; a BRIN
--    index on ts is cheap for append-only time-series data. The bulk loader drops
--    and rebuilds these around COPY (faster than updating indexes row by row).
--  * Run:  python -m leakdetect.db --init   (or psql -d water_leakage -f db/schema.sql)

-- ---------------------------------------------------------------- network (EPANET)
-- Coordinates are local network units from L-TOWN.inp, NOT latitude/longitude.

CREATE TABLE IF NOT EXISTS network_nodes (
    node_id      TEXT PRIMARY KEY,                 -- e.g. 'n1', 'R1', 'T1'
    node_type    TEXT NOT NULL CHECK (node_type IN ('junction', 'reservoir', 'tank')),
    x            DOUBLE PRECISION,
    y            DOUBLE PRECISION,
    elevation_m  DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS network_links (
    link_id      TEXT PRIMARY KEY,                 -- e.g. 'p257', 'PUMP_1'
    link_type    TEXT NOT NULL CHECK (link_type IN ('pipe', 'pump', 'valve')),
    start_node   TEXT NOT NULL REFERENCES network_nodes (node_id),
    end_node     TEXT NOT NULL REFERENCES network_nodes (node_id),
    length_m     DOUBLE PRECISION,                 -- NULL for pumps / valves
    diameter_m   DOUBLE PRECISION
);

-- ---------------------------------------------------------------- sensors + readings

CREATE TABLE IF NOT EXISTS sensors (
    sensor_id    SMALLINT PRIMARY KEY,
    sensor_type  TEXT NOT NULL CHECK (sensor_type IN ('pressure', 'flow', 'level', 'demand')),
    element_id   TEXT NOT NULL,                    -- node or link ID in L-TOWN.inp (CSV column name)
    node_id      TEXT REFERENCES network_nodes (node_id),  -- set for node sensors
    link_id      TEXT REFERENCES network_links (link_id),  -- set for link (flow) sensors
    unit         TEXT,
    x            DOUBLE PRECISION,                 -- node position, or link midpoint
    y            DOUBLE PRECISION,
    UNIQUE (sensor_type, element_id)
);

CREATE TABLE IF NOT EXISTS readings (
    sensor_id  SMALLINT NOT NULL REFERENCES sensors (sensor_id),
    ts         TIMESTAMP NOT NULL,
    value      REAL,
    CONSTRAINT readings_pkey PRIMARY KEY (sensor_id, ts)
);

CREATE INDEX IF NOT EXISTS readings_ts_brin ON readings USING BRIN (ts);

-- ---------------------------------------------------------------- ground truth

-- One row per leak (dataset_configuration.yaml). A leak that carries over from
-- 2018 into 2019 is ONE row (its end_ts is in 2019).
CREATE TABLE IF NOT EXISTS leak_events (
    leak_id          SERIAL PRIMARY KEY,
    link_id          TEXT NOT NULL REFERENCES network_links (link_id),
    start_ts         TIMESTAMP NOT NULL,
    end_ts           TIMESTAMP NOT NULL,
    peak_ts          TIMESTAMP,
    leak_diameter_m  DOUBLE PRECISION,
    leak_type        TEXT CHECK (leak_type IN ('abrupt', 'incipient')),
    UNIQUE (link_id, start_ts)
);

-- Leak outflow time series ({year}_Leakages.csv), m3/h. Only non-zero values are
-- stored (most of the file is zeros before a leak starts / after it is repaired).
CREATE TABLE IF NOT EXISTS leak_flows (
    link_id   TEXT NOT NULL REFERENCES network_links (link_id),
    ts        TIMESTAMP NOT NULL,
    flow_m3h  REAL NOT NULL,
    PRIMARY KEY (link_id, ts)
);

-- ---------------------------------------------------------------- detection results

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

-- Alarm timesteps merged into episodes (one row = one alarm an operator would see),
-- with the evaluation outcome and the sensors ranked first for localization.
CREATE TABLE IF NOT EXISTS alarm_episodes (
    run_id        INTEGER NOT NULL REFERENCES detection_runs (run_id) ON DELETE CASCADE,
    episode_id    INTEGER NOT NULL,
    start_ts      TIMESTAMP NOT NULL,
    end_ts        TIMESTAMP NOT NULL,
    outcome       TEXT NOT NULL CHECK (outcome IN ('detection', 'false_alarm')),
    leak_id       INTEGER REFERENCES leak_events (leak_id),   -- set when outcome = 'detection'
    top_sensors   TEXT,                                        -- e.g. 'n726,n752,n288'
    PRIMARY KEY (run_id, episode_id)
);
