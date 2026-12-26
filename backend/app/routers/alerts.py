"""
Real-Time Alerts (Section 35). GET /api/alerts
Generates/reads threshold-based alerts for the latest reading of a location.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone

from ..database import get_db
from ..models import Location, Alert
from ..config import settings
from ..aggregator import get_latest_reading

router = APIRouter(prefix="/api", tags=["alerts"])

# Configurable real-time thresholds
REALTIME_THRESHOLDS = {
    "computed_aqi": (150, "AQI"), "pm25": (55.4, "PM2.5"), "pm10": (154, "PM10"),
    "co": (9.4, "CO"), "hcho": (0.1, "HCHO"), "tvoc": (500, "VOC/TVOC"),
}


@router.get("/alerts")
def get_alerts(location: str | None = Query(None), db: Session = Depends(get_db)):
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

    reading = get_latest_reading(db, loc.id)
    if reading is None:
        return {"location": loc.location_name, "alerts": []}

    # The dashboard polls this every minute. Reuse an alert raised in the last hour
    # instead of adding a new row each time, and return only what is over its
    # threshold now, so solved problems do not linger in the list.
    now = datetime.now(timezone.utc)
    active = []
    for field, (limit, label) in REALTIME_THRESHOLDS.items():
        value = getattr(reading, field, None)
        if value is None or value < limit:
            continue
        alert = (
            db.query(Alert)
            .filter(Alert.location_id == loc.id, Alert.parameter == label,
                    Alert.created_at >= now - timedelta(hours=1))
            .order_by(Alert.created_at.desc())
            .first()
        )
        if alert is None:
            alert = Alert(location_id=loc.id, alert_type="REALTIME", parameter=label, created_at=now)
            db.add(alert)
        alert.message = f"{label} is {value:g}, above the {limit:g} alert threshold."
        alert.severity = "CRITICAL" if value >= limit * 1.5 else "WARNING"
        active.append(alert)
    db.commit()

    return {
        "location": loc.location_name,
        "alerts": [
            {"id": a.id, "alert_type": a.alert_type, "parameter": a.parameter,
             "message": a.message, "severity": a.severity, "created_at": a.created_at}
            for a in active
        ],
    }
