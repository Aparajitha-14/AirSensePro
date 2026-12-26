"""
24-Hour AQI Prediction + Prediction Alerts (Sections 33-34, 46).
GET /api/predictions
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
import pandas as pd

from ..database import get_db
from ..models import Location, SensorReading, AQIPrediction
from ..ml.predict import generate_predictions
from ..ml.features import LAGS, POLLUTION_COLS, ENV_COLS
from ..thresholds import get_aqi_category
from ..config import settings

router = APIRouter(prefix="/api", tags=["predictions"])

ALERT_THRESHOLD_DEFAULT = 150  # configurable AQI threshold for prediction alerts


def _build_latest_row_and_lags(db: Session, location_id: int):
    since = datetime.now(timezone.utc) - timedelta(hours=30)
    rows = (
        db.query(SensorReading)
        .filter(SensorReading.location_id == location_id, SensorReading.timestamp >= since)
        .order_by(SensorReading.timestamp)
        .all()
    )
    if not rows:
        return None, None

    data = [{
        "timestamp": r.timestamp, "computed_aqi": r.computed_aqi, "pm25": r.pm25,
        **{c: getattr(r, c) for c in POLLUTION_COLS + ENV_COLS}
    } for r in rows]
    df = pd.DataFrame(data).set_index("timestamp")
    hourly = df.resample("1h").mean().dropna(subset=["computed_aqi"])
    if hourly.empty:
        return None, None

    latest_row = hourly.iloc[-1].to_dict()
    lag_history = {}
    for lag in LAGS:
        if len(hourly) > lag:
            lag_history[f"aqi_lag_{lag}"] = hourly["computed_aqi"].iloc[-1 - lag]
            lag_history[f"pm25_lag_{lag}"] = hourly["pm25"].iloc[-1 - lag]
        else:
            lag_history[f"aqi_lag_{lag}"] = latest_row.get("computed_aqi")
            lag_history[f"pm25_lag_{lag}"] = latest_row.get("pm25")
    return latest_row, lag_history


@router.get("/predictions")
def predictions(
    location: str | None = Query(None),
    threshold: float = Query(ALERT_THRESHOLD_DEFAULT),
    db: Session = Depends(get_db),
):
    loc_query = db.query(Location)
    loc = (
        loc_query.filter(Location.location_name.ilike(f"%{location}%")).first()
        if location else loc_query.filter(
            Location.location_name == settings.default_location_name,
            Location.sensor_available == True,
        ).first()
    )  # noqa: E712
    if not loc:
        raise HTTPException(status_code=404, detail="Location not found")

    latest_row, lag_history = _build_latest_row_and_lags(db, loc.id)
    if latest_row is None:
        raise HTTPException(status_code=404, detail="Not enough sensor history to generate a prediction yet")

    preds, version = generate_predictions(latest_row, lag_history)

    # persist to aqi_predictions table
    now = datetime.now(timezone.utc)
    for p in preds:
        db.add(AQIPrediction(
            location_id=loc.id, prediction_timestamp=now, forecast_timestamp=p["forecast_timestamp"],
            predicted_aqi=p["predicted_aqi"], predicted_pm25=p["predicted_pm25"],
            predicted_pm10=p["predicted_pm10"], risk_level=get_aqi_category(p["predicted_aqi"])[0],
            model_version=version,
        ))
    db.commit()

    peak = max(preds, key=lambda p: p["predicted_aqi"])
    trough = min(preds, key=lambda p: p["predicted_aqi"])

    exceed = next((p for p in preds if p["predicted_aqi"] >= threshold), None)
    alert = None
    if exceed:
        alert = {
            "message": f"AQI is predicted to exceed the configured threshold ({threshold}) within the next "
                       f"{int((exceed['forecast_timestamp'] - now).total_seconds() // 3600)} hours.",
            "expected_peak": peak["predicted_aqi"],
            "expected_time": peak["forecast_timestamp"],
        }

    return {
        "location": loc.location_name,
        "model_version": version,
        "generated_at": now,
        "predictions": [
            {**p, "risk_level": get_aqi_category(p["predicted_aqi"])[0]} for p in preds
        ],
        "predicted_peak_aqi": peak["predicted_aqi"],
        "predicted_peak_time": peak["forecast_timestamp"],
        "predicted_min_aqi": trough["predicted_aqi"],
        "alert": alert,
    }
