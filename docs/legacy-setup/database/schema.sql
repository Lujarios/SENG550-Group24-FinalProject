-- SENG 550: Water Leakage Detection
-- Initial PostgreSQL database schema

CREATE TABLE IF NOT EXISTS sensors (
    sensor_id VARCHAR(20) PRIMARY KEY,
    location VARCHAR(100),
    sensor_type VARCHAR(50),
    installation_date DATE
);

CREATE TABLE IF NOT EXISTS sensor_readings (
    reading_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sensor_id VARCHAR(20) REFERENCES sensors(sensor_id),
    timestamp TIMESTAMP NOT NULL,
    pressure DOUBLE PRECISION,
    flow_rate DOUBLE PRECISION,
    consumption DOUBLE PRECISION,
    leak_label INTEGER
);

-- Index for time-series queries
CREATE INDEX IF NOT EXISTS idx_sensor_readings_time
ON sensor_readings(timestamp);

-- Index for sensor-specific queries
CREATE INDEX IF NOT EXISTS idx_sensor_readings_sensor_time
ON sensor_readings(sensor_id, timestamp);
