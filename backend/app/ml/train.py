"""
ML Training Pipeline (Sections 31-33, 52).

Trains and compares multiple candidate models (Linear Regression, Random
Forest, Gradient Boosting [XGBoost-style]) on the engineered feature table,
evaluates each with MAE / RMSE / R^2 on a held-out time-based split, and
persists the best-performing model + a metrics report + a version tag.

Run directly:  python -m app.ml.train
"""
import json
import joblib
import numpy as np
import pandas as pd
from datetime import datetime, timezone
from pathlib import Path

from sklearn.linear_model import LinearRegression
from sklearn.ensemble import RandomForestRegressor, GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from ..config import settings
from ..database import SessionLocal
from ..models import SensorReading
from .features import readings_to_hourly, build_training_table, FEATURE_COLS_WITH_HORIZON


def load_readings_df():
    db = SessionLocal()
    try:
        rows = db.query(SensorReading).all()
        data = [{
            "location_id": r.location_id, "timestamp": r.timestamp,
            "pm1": r.pm1, "pm25": r.pm25, "pm10": r.pm10, "co": r.co,
            "tvoc": r.tvoc, "eco2": r.eco2, "voc_index": r.voc_index, "hcho": r.hcho,
            "mq135_value": r.mq135_value, "mq2_value": r.mq2_value,
            "temperature": r.temperature, "humidity": r.humidity, "pressure": r.pressure,
            "computed_aqi": r.computed_aqi,
        } for r in rows]
        return pd.DataFrame(data)
    finally:
        db.close()


def time_based_split(df: pd.DataFrame, test_frac=0.2):
    df = df.sort_values("timestamp")
    split_idx = int(len(df) * (1 - test_frac))
    return df.iloc[:split_idx], df.iloc[split_idx:]


CANDIDATE_MODELS = {
    "LinearRegression": LinearRegression(),
    "RandomForest": RandomForestRegressor(n_estimators=200, max_depth=12, random_state=42, n_jobs=-1),
    "GradientBoosting": GradientBoostingRegressor(n_estimators=200, max_depth=3, learning_rate=0.05, random_state=42),
}


def train_and_select():
    raw = load_readings_df()
    if len(raw) < 200:
        raise RuntimeError("Not enough sensor_readings to train (need historical data -- run the simulator/seed script first).")

    hourly = readings_to_hourly(raw)
    table = build_training_table(hourly, max_horizon=24)

    feature_cols = [c for c in FEATURE_COLS_WITH_HORIZON if c in table.columns]
    table = table.dropna(subset=feature_cols)

    train_df, test_df = time_based_split(table, test_frac=0.2)
    X_train, y_train = train_df[feature_cols], train_df["target_aqi"]
    X_test, y_test = test_df[feature_cols], test_df["target_aqi"]

    results = {}
    fitted = {}
    for name, model in CANDIDATE_MODELS.items():
        model.fit(X_train, y_train)
        preds = model.predict(X_test)
        mae = mean_absolute_error(y_test, preds)
        rmse = np.sqrt(mean_squared_error(y_test, preds))
        r2 = r2_score(y_test, preds)
        results[name] = {"MAE": round(mae, 3), "RMSE": round(rmse, 3), "R2": round(r2, 3)}
        fitted[name] = model

    best_name = min(results, key=lambda n: results[n]["MAE"])
    best_model = fitted[best_name]

    version = datetime.now(timezone.utc).strftime("v%Y%m%d-%H%M%S") + f"-{best_name}"

    model_dir = Path(settings.model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": best_model, "feature_cols": feature_cols, "version": version}, model_dir / "aqi_model.joblib")

    report = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "n_samples": len(table), "n_train": len(train_df), "n_test": len(test_df),
        "results": results, "selected_model": best_name, "model_version": version,
    }
    with open(model_dir / "training_report.json", "w") as f:
        json.dump(report, f, indent=2)

    return report


if __name__ == "__main__":
    report = train_and_select()
    print(json.dumps(report, indent=2))
