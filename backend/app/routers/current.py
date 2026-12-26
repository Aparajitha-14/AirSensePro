"""
Current AQI / Environmental Status / Health Score / Insights
(Sections 21-24, 27). GET /api/current-aqi, /api/health-score, /api/insights
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from datetime import datetime, timezone

from ..database import get_db
from ..models import Location
from ..config import settings
from ..aggregator import build_current_snapshot, build_insights
from ..recommendation_engine import get_recommendations

router = APIRouter(prefix="/api", tags=["current"])


def _get_location(db: Session, name: str | None) -> Location:
    if name:
        loc = db.query(Location).filter(Location.location_name.ilike(f"%{name}%")).first()
        if not loc:
            raise HTTPException(status_code=404, detail=f"Unknown location '{name}'")
        return loc
    loc = (
        db.query(Location)
        .filter(
            Location.location_name == settings.default_location_name,
            Location.sensor_available == True,
        )
        .first()
    )  # noqa: E712
    if not loc:
        loc = db.query(Location).filter(Location.sensor_available == True).first()  # noqa: E712
    if not loc:
        raise HTTPException(status_code=404, detail="No default sensor location configured")
    return loc


@router.get("/current-aqi")
def current_aqi(location: str | None = Query(None), db: Session = Depends(get_db)):
    loc = _get_location(db, location)
    snap = build_current_snapshot(db, loc)
    if snap is None:
        raise HTTPException(status_code=404, detail="No sensor readings available yet for this location")

    recs, _ = get_recommendations(snap["category"])
    return {
        "location": loc.location_name,
        "data_source": "Local Sensor" if loc.sensor_available else "External API",
        "current_aqi": snap["current_aqi"],
        "category": snap["category"],
        "category_color": snap["category_color"],
        "last_updated": snap["last_updated"],
        "health_score": snap["health_score"],
        "health_status": snap["health_status"],
        "parameters": snap["parameters"],
        "quick_recommendations": recs,
    }


@router.get("/health-score")
def health_score(location: str | None = Query(None), db: Session = Depends(get_db)):
    loc = _get_location(db, location)
    snap = build_current_snapshot(db, loc)
    if snap is None:
        raise HTTPException(status_code=404, detail="No sensor readings available yet")
    return {
        "location": loc.location_name,
        "health_score": snap["health_score"],
        "health_status": snap["health_status"],
        "components": snap["health_components"],
        "disclaimer": "This is a project-defined environmental indicator, not a medical diagnosis or clinical score.",
    }


@router.get("/insights")
def insights(location: str | None = Query(None), db: Session = Depends(get_db)):
    loc = _get_location(db, location)
    items = build_insights(db, loc)
    return {"location": loc.location_name, "generated_at": datetime.now(timezone.utc), "insights": items}


@router.get("/recommendations")
def recommendations(location: str | None = Query(None), db: Session = Depends(get_db)):
    loc = _get_location(db, location)
    snap = build_current_snapshot(db, loc)
    if snap is None:
        raise HTTPException(status_code=404, detail="No sensor readings available yet")
    recs, tips = get_recommendations(snap["category"])
    return {"risk_level": snap["category"], "recommendations": recs, "respiratory_tips": tips}
