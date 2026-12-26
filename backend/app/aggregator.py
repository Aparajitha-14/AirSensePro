"""
Shared aggregation helpers used by multiple routers (current, reports,
insights) so the "what is the current state of location X" logic lives
in exactly one place.
"""
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from sqlalchemy import desc

from .models import SensorReading, Location
from .aqi_engine import calculate_aqi
from .health_engine import calculate_health_score
from .thresholds import get_aqi_category, guideline_limit, guideline_status, WHO_GUIDELINES
from .recommendation_engine import get_recommendations

PARAM_META = [
    ("pm25", "PM2.5", "µg/m³"), ("pm10", "PM10", "µg/m³"), ("co", "CO", "ppm"),
    ("tvoc", "TVOC", "ppb"), ("eco2", "eCO₂", "ppm"), ("voc_index", "VOC Index", "index"),
    ("hcho", "HCHO", "mg/m³"), ("temperature", "Temperature", "°C"),
    ("humidity", "Humidity", "%"), ("pressure", "Pressure", "hPa"),
]


def get_latest_reading(db: Session, location_id: int) -> SensorReading | None:
    return (
        db.query(SensorReading)
        .filter(SensorReading.location_id == location_id)
        .order_by(desc(SensorReading.timestamp))
        .first()
    )


def build_parameter_statuses(reading: SensorReading):
    statuses = []
    for key, label, unit in PARAM_META:
        value = getattr(reading, key, None)
        guideline_key = key if key in WHO_GUIDELINES else None
        if guideline_key:
            status, guideline_value = guideline_status(guideline_key, value)
        else:
            status, guideline_value = "UNKNOWN", None
        statuses.append({
            "parameter": label, "value": value, "unit": unit,
            "status": status, "guideline_value": guideline_value,
            "guideline_source": WHO_GUIDELINES.get(guideline_key, {}).get("source", "Project reference") if guideline_key else "Project reference",
        })
    return statuses


def build_current_snapshot(db: Session, location: Location):
    reading = get_latest_reading(db, location.id)
    if reading is None:
        return None

    category, color = get_aqi_category(reading.computed_aqi or 0)
    hs = calculate_health_score(
        aqi=reading.computed_aqi, pm25=reading.pm25, pm10=reading.pm10, co=reading.co,
        voc_index=reading.voc_index, hcho=reading.hcho,
        temperature=reading.temperature, humidity=reading.humidity,
    )
    parameters = build_parameter_statuses(reading)

    return {
        "reading": reading,
        "current_aqi": reading.computed_aqi or 0,
        "category": category, "category_color": color,
        "health_score": hs.score, "health_status": hs.status,
        "health_components": hs.components,
        "parameters": parameters,
        "last_updated": reading.timestamp,
    }


def build_insights(db: Session, location: Location):
    now = datetime.now(timezone.utc)
    morning_cutoff = now.replace(hour=6, minute=0, second=0, microsecond=0)
    if now < morning_cutoff:
        morning_cutoff -= timedelta(days=1)

    latest = get_latest_reading(db, location.id)
    morning_reading = (
        db.query(SensorReading)
        .filter(SensorReading.location_id == location.id, SensorReading.timestamp <= morning_cutoff)
        .order_by(desc(SensorReading.timestamp)).first()
    )

    today_readings = (
        db.query(SensorReading)
        .filter(SensorReading.location_id == location.id, SensorReading.timestamp >= now - timedelta(hours=24))
        .all()
    )

    insights = []
    if latest and morning_reading and morning_reading.pm25 and latest.pm25:
        pct = ((latest.pm25 - morning_reading.pm25) / morning_reading.pm25) * 100
        if round(pct) == 0:
            insights.append("PM2.5 is about the same as this morning.")
        else:
            direction = "increased" if pct > 0 else "decreased"
            insights.append(f"PM2.5 has {direction} by {abs(round(pct))}% since this morning.")

    if today_readings:
        # Compare shares of each limit: the raw numbers have different units
        shares = {}
        for key, label, _ in PARAM_META[:7]:
            vals = [getattr(r, key) for r in today_readings if getattr(r, key) is not None]
            limit = guideline_limit(key)
            if vals and limit:
                shares[label] = sum(vals) / len(vals) / limit
        if shares:
            insights.append(f"{max(shares, key=shares.get)} was the highest reading relative to its limit over the last 24 hours.")
            insights.append(f"{min(shares, key=shares.get)} was the lowest relative to its limit.")

    if latest:
        cat, _ = get_aqi_category(latest.computed_aqi or 0)
        insights.append(f"Current AQI category is '{cat}' based on the most recent sensor reading.")

    return insights
