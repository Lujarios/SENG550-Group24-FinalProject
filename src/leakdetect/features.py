"""Workstream B: Feature engineering for leak detection.

Owner: Luca

Leaks are never repaired in much of BattLeDIM, so "normal" keeps changing. Every
feature here therefore compares the present with a ROLLING REFERENCE: the
previous `ref_days` days. A new leak shows up as a step change; once the leak is
older than `ref_days` it is part of the reference (the "new normal") and the
feature returns to ~0. See docs/ml-notes.md.

Features (one row per time step, at the chosen measurement frequency):
  z_<sensor>  pressure residual z-score for each pressure sensor. Each sensor is
              predicted from all OTHER pressure sensors with a linear (ridge)
              regression fitted on the reference window, refitted every day. Day-to-day
              demand changes move all pressures together and cancel out; a leak
              lowers pressure most near the leak, which the others don't predict.
              Negative z = pressure lower than expected. Smoothed with a
              trailing 6-hour mean (SMOOTH_HOURS).
  mnf_z       minimum-night-flow z-score: net network inflow between 02:00 and
              04:00 (when demand is lowest, so leak outflow is the largest share)
              vs. the previous `ref_days` nights. One value per day, available
              from 04:00 that day. Positive = more water than usual.
"""

import time

import numpy as np
import pandas as pd
from sqlalchemy import Engine, text
from threadpoolctl import threadpool_limits

from leakdetect.config import NETWORK_FILE

REF_DAYS = 14
# Ridge penalty for the pressure regression; chosen from a sweep over 0/1/10/100
# (see docs/ml-notes.md): 10 cut the noise tail by ~2x while keeping leak responses.
RIDGE_ALPHA = 10.0
# Trailing mean over the last 6 h of each pressure z-score. A leak is a PERSISTENT
# drop while noise is mostly short spikes, so averaging raises the signal-to-noise
# ratio. 6 h won over 1/12/24 h in a 2018->2019 test (docs/findings.md); 24 h was
# too slow for the 7-day detection window.
SMOOTH_HOURS = 6
NIGHT_START, NIGHT_END = "02:00", "04:00"
# A z-score is (value - reference) / reference spread. Floor the spread so a
# nearly perfect reference fit cannot produce huge z-scores from tiny residuals.
MIN_STD = 1e-3


# --------------------------------------------------------------------------- flow

def tank_area_m2() -> float:
    """Cross-section of tank T1 from the network file (cylindrical tank)."""
    import wntr  # local import: only needed here
    tank = wntr.network.WaterNetworkModel(str(NETWORK_FILE)).get_node("T1")
    return float(np.pi * tank.diameter ** 2 / 4)


def net_inflow(flows: pd.DataFrame, levels: pd.DataFrame, tank_area: float) -> pd.Series:
    """Water entering the pipes from outside, in m3/h.

    Reservoir inflow (p227 + p235) minus what is being stored in tank T1
    (level change x tank area). PUMP_1 only moves water from the network into the
    tank, so it cancels out and is not needed.
    """
    step_hours = (flows.index[1] - flows.index[0]).total_seconds() / 3600
    storage_m3h = levels["T1"].diff() * tank_area / step_hours
    return (flows["p227"] + flows["p235"] - storage_m3h).rename("net_inflow")


def min_night_flow(net: pd.Series) -> pd.Series:
    """Daily mean net inflow during the night window (02:00-04:00)."""
    night = net.between_time(NIGHT_START, NIGHT_END, inclusive="left")
    return night.resample("1D").mean().rename("mnf")


def robust_rolling_z(daily: pd.Series, ref_days: int = REF_DAYS) -> pd.Series:
    """(today - median of previous ref_days) / (1.4826 * MAD of previous ref_days).

    Median and MAD (median absolute deviation) instead of mean and std, so one
    unusual past day does not distort the reference. 1.4826 * MAD estimates the
    standard deviation for normal data.
    """
    ref = daily.shift(1).rolling(ref_days, min_periods=ref_days)
    median = ref.median()
    mad = ref.apply(lambda w: np.median(np.abs(w - np.median(w))), raw=True)
    return (daily - median) / (1.4826 * mad).clip(lower=MIN_STD)


def mnf_feature(flows: pd.DataFrame, levels: pd.DataFrame, index: pd.DatetimeIndex,
                tank_area: float, ref_days: int = REF_DAYS) -> pd.Series:
    """MNF z-score spread onto `index`: day d's value is known from d 04:00 on."""
    mnf = min_night_flow(net_inflow(flows, levels, tank_area))
    z = robust_rolling_z(mnf, ref_days)
    z.index = z.index + pd.Timedelta(NIGHT_END + ":00")   # available when the night ends
    return z.reindex(index, method="ffill").rename("mnf_z")


# --------------------------------------------------------------------------- pressure

def ridge_coefficients(X_ref: np.ndarray, alpha: float) -> np.ndarray:
    """Ridge coefficients predicting every column of X_ref from all the others.

    X_ref must be centered (column means subtracted), so no intercept is needed.
    Returns B (n x n) with B[k, j] = weight of sensor k when predicting sensor j and
    B[j, j] = 0, so the predictions for all sensors are simply X @ B.

    Ridge regression minimizes ||y - A b||^2 + alpha * ||b||^2, with the closed-form
    solution b = (A^T A + alpha I)^-1 A^T y. Pressure sensors are highly correlated;
    plain least squares (alpha = 0) then gives large, unstable coefficients that
    blow up on unusual days. The alpha penalty keeps them small and stable.

    Speed-up: A^T A and A^T y for every sensor j are sub-blocks of ONE matrix
    G = X^T X (drop row/column j), so G is computed once instead of once per sensor.
    """
    G = X_ref.T @ X_ref
    n = G.shape[0]
    B = np.zeros((n, n))
    for j in range(n):
        others = [k for k in range(n) if k != j]
        AtA = G[np.ix_(others, others)]
        Aty = G[others, j]
        B[others, j] = np.linalg.solve(AtA + alpha * np.eye(n - 1), Aty)
    return B


def regression_residuals(pressures: pd.DataFrame, ref_days: int = REF_DAYS,
                         alpha: float = RIDGE_ALPHA) -> pd.DataFrame:
    """Rolling 'predict each sensor from the others' z-scores (see module doc).

    For every day d:
      1. center all sensors by their mean over the reference window [d - ref_days, d)
      2. fit, for every sensor j, p_j ~ sum_k b_k * p_k (k != j) with ridge regression
         on the reference window
      3. residual on day d = actual - predicted
      4. z = residual / std of the fit's residuals on the reference window
    The first ref_days days have no reference and stay NaN.
    """
    X = pressures.to_numpy()
    days = pressures.index.normalize()
    z = np.full(X.shape, np.nan)

    # The matrices here are small (<= ~115 x 115) but there are tens of thousands of
    # them. A multi-threaded BLAS (numpy's linear-algebra library) spends more time
    # coordinating threads than computing on such small problems, which made the
    # 115-sensor run crawl on a many-core laptop. One thread is faster here.
    with threadpool_limits(limits=1):
        for d in days.unique()[ref_days:]:
            ref_rows = (days >= d - pd.Timedelta(days=ref_days)) & (days < d)
            cur_rows = days == d
            mean = X[ref_rows].mean(axis=0)            # centering replaces the intercept
            X_ref, X_cur = X[ref_rows] - mean, X[cur_rows] - mean
            B = ridge_coefficients(X_ref, alpha)
            ref_std = np.maximum((X_ref - X_ref @ B).std(axis=0), MIN_STD)
            z[cur_rows] = (X_cur - X_cur @ B) / ref_std
    return pd.DataFrame(z, index=pressures.index, columns=[f"z_{c}" for c in pressures.columns])


def profile_residuals(df: pd.DataFrame, ref_days: int = 7) -> pd.DataFrame:
    """Simpler alternative: value minus the median of the same time of day over
    the previous ref_days days. Removes the daily demand cycle but NOT
    day-to-day changes, so it is noisier than regression_residuals. Used for the
    AMR demand meters in the sensor-count scalability sweep (they can't be
    predicted from each other the same way)."""
    time_of_day = df.index.time
    reference = df.groupby(time_of_day).transform(
        lambda s: s.shift(1).rolling(ref_days, min_periods=ref_days).median()
    )
    return df - reference


# --------------------------------------------------------------------------- assemble

def build_features(pressures: pd.DataFrame, flows: pd.DataFrame, levels: pd.DataFrame,
                   tank_area: float, ref_days: int = REF_DAYS,
                   smooth_hours: float = SMOOTH_HOURS) -> pd.DataFrame:
    """Feature frame for the detectors at the frequency of `pressures`.

    flows/levels must be at the 5-min base rate or the same rate as pressures.
    Rows without a complete reference (the first ref_days days) are dropped.
    """
    z = regression_residuals(pressures, ref_days)
    step_hours = (pressures.index[1] - pressures.index[0]).total_seconds() / 3600
    window = max(1, round(smooth_hours / step_hours))           # e.g. 6 rows at 60 min
    z = z.rolling(window, min_periods=1).mean()                 # trailing: uses past only
    z["mnf_z"] = mnf_feature(flows, levels, z.index, tank_area, ref_days)
    return z.dropna()


def pressure_columns(features: pd.DataFrame) -> list[str]:
    return [c for c in features.columns if c.startswith("z_")]


# --------------------------------------------------------------------------- SQL vs pandas

def rolling_mean_sql(engine: Engine, sensor_type: str, start: str, end: str, window_steps: int) -> pd.DataFrame:
    """Per-sensor trailing moving average computed INSIDE PostgreSQL with a window
    function. Used only for the SQL-vs-pandas timing experiment."""
    sql = text("""
        SELECT r.ts, s.element_id,
               AVG(r.value) OVER (PARTITION BY r.sensor_id ORDER BY r.ts
                                  ROWS BETWEEN :w PRECEDING AND CURRENT ROW) AS value
        FROM readings r
        JOIN sensors s USING (sensor_id)
        WHERE s.sensor_type = :t AND r.ts >= :start AND r.ts < :end
    """)
    params = {"w": window_steps - 1, "t": sensor_type, "start": start, "end": end}
    long = pd.read_sql(sql, engine, params=params)
    return long.pivot(index="ts", columns="element_id", values="value")


def rolling_mean_pandas(wide: pd.DataFrame, window_steps: int) -> pd.DataFrame:
    """The same moving average in pandas, on an already loaded wide frame."""
    return wide.rolling(window_steps, min_periods=1).mean()


def time_call(fn, *args, **kwargs):
    """Run fn and return (result, seconds)."""
    t0 = time.perf_counter()
    result = fn(*args, **kwargs)
    return result, time.perf_counter() - t0
