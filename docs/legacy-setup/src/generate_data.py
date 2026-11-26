from pathlib import Path

import numpy as np
import pandas as pd


# Configuration
NUM_SENSORS = 10
NUM_RECORDS = 1000
RANDOM_SEED = 42

rng = np.random.default_rng(RANDOM_SEED)


def generate_sensor_data():
    timestamps = pd.date_range(
        start="2026-01-01",
        periods=NUM_RECORDS // NUM_SENSORS,
        freq="5min",
    )

    records = []

    for sensor_num in range(1, NUM_SENSORS + 1):
        sensor_id = f"S{sensor_num:03d}"

        for timestamp in timestamps:
            leak = int(rng.random() < 0.05)

            pressure = rng.normal(50, 3)
            flow_rate = rng.normal(20, 2)
            consumption = rng.normal(15, 1.5)

            if leak:
                pressure -= rng.uniform(10, 20)
                flow_rate += rng.uniform(5, 10)

            records.append(
                {
                    "sensor_id": sensor_id,
                    "timestamp": timestamp,
                    "pressure": round(pressure, 2),
                    "flow_rate": round(flow_rate, 2),
                    "consumption": round(consumption, 2),
                    "leak_label": leak,
                }
            )

    return pd.DataFrame(records)


def main():
    df = generate_sensor_data()

    output_dir = Path("data/raw")
    output_dir.mkdir(parents=True, exist_ok=True)

    output_file = output_dir / "sensor_data.csv"
    df.to_csv(output_file, index=False)

    print("Dataset generated successfully!")
    print(f"Total records: {len(df)}")
    print(f"Number of sensors: {df['sensor_id'].nunique()}")
    print(f"Leak events: {df['leak_label'].sum()}")
    print(f"Saved to: {output_file}")


if __name__ == "__main__":
    main()
