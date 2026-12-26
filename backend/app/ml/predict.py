"""
24-Hour AQI Prediction (Section 33) -- inference side of the ML engine.

Loads the persisted best model (trained by train.py), builds the feature
row for "now" (current reading + lag history), then generates predictions
for horizon = 1..24 hours ahead by varying only the `horizon` feature and
re-deriving time features (hour/day/day_of_week) for each future timestamp.

If no model has been trained yet, falls back to a lightweight
persistence-plus-diurnal-pattern heuristic so the API never hard-fails
(Section 56, "ML failure" error handling).
"""
from functools import lru_cache

import joblib
import numpy as np
import pandas as pd
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..config import settings
from .features import LAGS, POLLUTION_COLS, ENV_COLS

MODEL_PATH = Path(settings.model_dir) / "aqi_model.joblib"


@lru_cache(maxsize=1)
def _read_model(path: Path, modified: float):
    return joblib.load(path)


def _load_model():
    """The model file is ~45 MB: read it once, and again only after retraining."""
    if MODEL_PATH.exists():
        return _read_model(MODEL_PATH, MODEL_PATH.stat().st_mtime)
    return None


def _heuristic_forecast(latest_row: dict, now: datetime):
    """Fallback: mild diurnal pattern around the last known AQI. Used only
    if no trained model is available yet."""
    base_aqi = latest_row.get("computed_aqi") or 50.0
    preds = []
    for h in range(1, 25):
        ts = now + timedelta(hours=h)
        diurnal = 1.0 + 0.15 * np.sin((ts.hour - 6) / 24 * 2 * np.pi)
        preds.append({
            "forecast_timestamp": ts,
            "predicted_aqi": round(max(0.0, base_aqi * diurnal), 1),
            "predicted_pm25": latest_row.get("pm25"),
            "predicted_pm10": latest_row.get("pm10"),
        })
    return preds, "heuristic-fallback-v0"


def generate_predictions(latest_row: dict, lag_history: dict, now: datetime = None):
    """
    latest_row: dict of the most recent hourly-aggregated sensor values
                (pollution + env cols + computed_aqi).
    lag_history: dict like {"aqi_lag_1": .., "aqi_lag_2": .., "aqi_lag_3": .., "aqi_lag_24": ..,
                             "pm25_lag_1": .., ...}
    """
    now = now or datetime.now(timezone.utc)
    bundle = _load_model()
    if bundle is None:
        return _heuristic_forecast(latest_row, now)

    model = bundle["model"]
    feature_cols = bundle["feature_cols"]
    version = bundle["version"]

    rows = []
    timestamps = []
    for h in range(1, 25):
        ts = now + timedelta(hours=h)
        row = {}
        for col in POLLUTION_COLS + ENV_COLS:
            row[col] = latest_row.get(col)
        row["hour"] = ts.hour
        row["day"] = ts.day
        row["day_of_week"] = ts.weekday()
        row["month"] = ts.month
        row["is_weekend"] = int(ts.weekday() >= 5)
        for lag in LAGS:
            row[f"aqi_lag_{lag}"] = lag_history.get(f"aqi_lag_{lag}")
            row[f"pm25_lag_{lag}"] = lag_history.get(f"pm25_lag_{lag}")
        row["horizon"] = h
        rows.append(row)
        timestamps.append(ts)

    X = pd.DataFrame(rows)[feature_cols].ffill().fillna(0)
    preds = model.predict(X)

    results = []
    for ts, p in zip(timestamps, preds):
        results.append({
            "forecast_timestamp": ts,
            "predicted_aqi": round(max(0.0, float(p)), 1),
            "predicted_pm25": latest_row.get("pm25"),
            "predicted_pm10": latest_row.get("pm10"),
        })
    return results, version
