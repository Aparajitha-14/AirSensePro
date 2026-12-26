"""
30-Day AQI Trends (Section 28). GET /api/trends
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
import pandas as pd

from ..database import get_db
from ..models import Location, SensorReading
from ..config import settings

router = APIRouter(prefix="/api", tags=["trends"])

VALID_PARAMS = {
    "aqi": "computed_aqi", "pm25": "pm25", "pm10": "pm10", "co": "co",
    "tvoc": "tvoc", "temperature": "temperature", "humidity": "humidity",
}


@router.get("/trends")
def trends(
    location: str | None = Query(None),
    parameter: str = Query("aqi", description="aqi | pm25 | pm10 | co | tvoc | temperature | humidity"),
    days: int = Query(30, ge=1, le=90),
    db: Session = Depends(get_db),
):
    if parameter not in VALID_PARAMS:
        raise HTTPException(status_code=400, detail=f"Unsupported parameter '{parameter}'")
    column = VALID_PARAMS[parameter]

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

    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (
        db.query(SensorReading.timestamp, getattr(SensorReading, column))
        .filter(SensorReading.location_id == loc.id, SensorReading.timestamp >= since)
        .order_by(SensorReading.timestamp)
        .all()
    )
    if not rows:
        raise HTTPException(status_code=404, detail="No historical data available for this range")

    df = pd.DataFrame(rows, columns=["timestamp", "value"]).dropna()
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    daily = df.set_index("timestamp")["value"].resample("1D").mean().dropna()

    values = daily.values
    trend_direction = "stable"
    if len(values) >= 2:
        delta = values[-1] - values[0]
        if delta > values.mean() * 0.05:
            trend_direction = "increasing"
        elif delta < -values.mean() * 0.05:
            trend_direction = "decreasing"

    return {
        "parameter": parameter,
        "location": loc.location_name,
        "points": [{"timestamp": ts, "value": round(float(v), 2)} for ts, v in daily.items()],
        "minimum": round(float(values.min()), 2) if len(values) else 0,
        "maximum": round(float(values.max()), 2) if len(values) else 0,
        "average": round(float(values.mean()), 2) if len(values) else 0,
        "trend_direction": trend_direction,
    }
