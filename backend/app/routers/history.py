"""
Raw history access (Section 16-18). GET /api/history
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from datetime import datetime, timedelta, timezone

from ..database import get_db
from ..models import Location, SensorReading
from ..schemas import SensorReadingOut

router = APIRouter(prefix="/api", tags=["history"])


@router.get("/history", response_model=list[SensorReadingOut])
def history(
    location: str | None = Query(None),
    hours: int = Query(24, ge=1, le=24 * 60),
    limit: int = Query(1000, le=5000),
    db: Session = Depends(get_db),
):
    loc_query = db.query(Location)
    loc = loc_query.filter(Location.location_name.ilike(f"%{location}%")).first() if location else loc_query.filter(Location.sensor_available == True).first()  # noqa: E712
    if not loc:
        raise HTTPException(status_code=404, detail="Location not found")

    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = (
        db.query(SensorReading)
        .filter(SensorReading.location_id == loc.id, SensorReading.timestamp >= since)
        .order_by(desc(SensorReading.timestamp))
        .limit(limit)
        .all()
    )
    return rows
