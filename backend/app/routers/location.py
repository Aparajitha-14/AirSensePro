"""
Location + Multi-Location Monitoring (Sections 36-38).
GET /api/places   -- suggestions while typing.
GET /api/location -- search/resolve a location (local sensor DB first, else external API).
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..aggregator import get_latest_reading
from ..database import get_db
from ..models import Location
from ..schemas import LocationOut
from ..services.external_api import (
    geocode_location, suggest_places, fetch_external_air_quality, fetch_external_weather, fetch_weekly_aqi,
)
from ..config import settings
from ..thresholds import get_aqi_category
from ..recommendation_engine import get_recommendations

logger = logging.getLogger("aqi_system.location")

router = APIRouter(prefix="/api", tags=["location"])


async def _optional(request, fallback):
    """Weather and the weekly chart are extras: without them the AQI is still worth showing."""
    try:
        return await request
    except httpx.HTTPError as e:
        logger.warning(f"Optional external data is missing: {e}")
        return fallback


def _is_live(db: Session, loc: Location) -> bool:
    """A station counts only while it reports; old demo locations have stale data."""
    reading = get_latest_reading(db, loc.id)
    return (loc.sensor_available and reading is not None
            and datetime.now(timezone.utc) - reading.timestamp < timedelta(hours=24))


@router.get("/locations", response_model=list[LocationOut])
def list_locations(db: Session = Depends(get_db)):
    out = []
    for loc in db.query(Location).all():
        item = LocationOut.model_validate(loc)
        item.is_live = _is_live(db, loc)
        out.append(item)
    return out


@router.get("/places")
async def places(q: str = Query(..., min_length=2, max_length=80)):
    """Place suggestions while the user types."""
    try:
        return {"places": await suggest_places(q)}
    except httpx.HTTPError as e:
        logger.warning(f"Place suggestions failed: {e}")
        raise HTTPException(status_code=502, detail="The place search service is not reachable")


@router.get("/location")
async def search_location(
    q: str = Query(..., description="City / town / area / destination"),
    latitude: float | None = Query(None, ge=-90, le=90, description="Set when a suggestion was picked"),
    longitude: float | None = Query(None, ge=-180, le=180),
    db: Session = Depends(get_db),
):
    picked = latitude is not None and longitude is not None

    # 1. Check if this resolves to a location we already have local sensor data for.
    #    A picked suggestion is an exact place, so it never matches a station by part of its name.
    if not picked:
        for loc in db.query(Location).filter(Location.location_name.ilike(f"%{q}%")).all():
            if _is_live(db, loc):
                return {
                    "location": loc.location_name, "latitude": loc.latitude,
                    "longitude": loc.longitude, "source": "local_sensor",
                    "sensor_available": True,
                }

    # 2. Otherwise resolve via external geocoding + air quality API
    try:
        geo = {"name": q, "latitude": latitude, "longitude": longitude} if picked else await geocode_location(q)
        if geo is None:
            raise HTTPException(status_code=404, detail=f"Could not resolve location '{q}'")

        aqi_data, weather_data, current_week, destination_week = await asyncio.gather(
            fetch_external_air_quality(geo["latitude"], geo["longitude"]),
            _optional(fetch_external_weather(geo["latitude"], geo["longitude"]), {}),
            _optional(fetch_weekly_aqi(settings.default_location_lat, settings.default_location_lon), []),
            _optional(fetch_weekly_aqi(geo["latitude"], geo["longitude"]), []),
        )
    except httpx.HTTPError as e:
        logger.warning(f"External air quality lookup failed for '{q}': {e}")
        raise HTTPException(status_code=502, detail="The external air quality service is not reachable")

    category, _ = get_aqi_category(aqi_data["computed_aqi"])
    recommendations, respiratory_tips = get_recommendations(category)

    return {
        "location": geo["name"], "latitude": geo["latitude"], "longitude": geo["longitude"],
        "sensor_available": False,
        "category": category,
        "recommendations": recommendations,
        "respiratory_tips": respiratory_tips,
        "weekly_comparison": {
            "current_location": settings.default_location_name,
            "destination": geo["name"],
            "points": [
                {"date": here["date"], "current_aqi": here["aqi"], "destination_aqi": there["aqi"],
                 "estimated": bool(here.get("estimated") or there.get("estimated"))}
                for here, there in zip(current_week, destination_week)
            ],
        },
        **weather_data,
        **aqi_data,
        "source": "external_api",
    }
