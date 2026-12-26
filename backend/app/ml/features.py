"""
Feature engineering for the ML Prediction Engine (Sections 29-30, 52).

Builds an hourly-aggregated feature table from raw sensor_readings:
  - Pollution features (PM1, PM2.5, PM10, CO, TVOC, eCO2, VOC index, HCHO, MQ135, MQ2)
  - Environmental features (temperature, humidity, pressure)
  - Time features (hour, day, day-of-week, month, is_weekend)
  - Lag features (AQI/PM2.5 at t-1, t-2, t-3, t-24)
  - `horizon` feature (1..24): hours-ahead being predicted, so a single
    model can be trained to forecast the full next-24-hour curve directly
    (multi-horizon-as-a-feature approach) instead of needing 24 separate models.
"""
import pandas as pd
import numpy as np

POLLUTION_COLS = ["pm1", "pm25", "pm10", "co", "tvoc", "eco2", "voc_index", "hcho", "mq135_value", "mq2_value"]
ENV_COLS = ["temperature", "humidity", "pressure"]
LAGS = [1, 2, 3, 24]


def readings_to_hourly(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate raw (sub-hourly) sensor readings into hourly means, per location."""
    df = df.copy()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.set_index("timestamp")
    numeric_cols = POLLUTION_COLS + ENV_COLS + ["computed_aqi"]
    hourly = (
        df.groupby("location_id")[numeric_cols]
        .resample("1h").mean()
        .reset_index()
    )
    hourly = hourly.dropna(subset=["computed_aqi"])
    return hourly


def add_time_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    ts = df["timestamp"]
    df["hour"] = ts.dt.hour
    df["day"] = ts.dt.day
    df["day_of_week"] = ts.dt.dayofweek
    df["month"] = ts.dt.month
    df["is_weekend"] = (ts.dt.dayofweek >= 5).astype(int)
    return df


def add_lag_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["location_id", "timestamp"]).copy()
    for lag in LAGS:
        df[f"aqi_lag_{lag}"] = df.groupby("location_id")["computed_aqi"].shift(lag)
        df[f"pm25_lag_{lag}"] = df.groupby("location_id")["pm25"].shift(lag)
    return df


BASE_FEATURE_COLS = (
    POLLUTION_COLS + ENV_COLS +
    ["hour", "day", "day_of_week", "month", "is_weekend"] +
    [f"aqi_lag_{l}" for l in LAGS] + [f"pm25_lag_{l}" for l in LAGS]
)


def build_training_table(hourly_df: pd.DataFrame, max_horizon: int = 24) -> pd.DataFrame:
    """
    Explode the hourly series into (features, horizon) -> label rows so a
    single model learns to predict AQI at any of the next 24 hours.
    """
    df = add_time_features(hourly_df)
    df = add_lag_features(df)
    df = df.dropna(subset=[f"aqi_lag_{l}" for l in LAGS])

    rows = []
    grouped = df.groupby("location_id")
    for loc_id, g in grouped:
        g = g.reset_index(drop=True)
        for h in range(1, max_horizon + 1):
            g_h = g.copy()
            g_h["horizon"] = h
            g_h["target_aqi"] = g["computed_aqi"].shift(-h)
            g_h["target_pm25"] = g["pm25"].shift(-h)
            rows.append(g_h)
    full = pd.concat(rows, ignore_index=True)
    full = full.dropna(subset=["target_aqi"])
    return full


FEATURE_COLS_WITH_HORIZON = BASE_FEATURE_COLS + ["horizon"]
