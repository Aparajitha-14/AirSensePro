"""
FastAPI application entrypoint -- the Backend layer (Section 45) sitting
between IoT/simulator, cloud DB, ML model, external APIs and the frontend.

Run:  uvicorn app.main:app --reload --port 8000   (from backend/)
Docs: http://localhost:8000/docs
"""
import logging
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import func, text

from .database import Base, engine, SessionLocal
from .models import Location, SensorReading
from .config import ON_VERCEL, settings
from .simulator.sensor_simulator import ingest_reading, backfill_history
from .ml.predict import _load_model
from .routers import current, history, trends, predictions, sensors, alerts, location, reports, devices

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("aqi_system")

scheduler = BackgroundScheduler()
STATION_INTERVAL = timedelta(minutes=5)


def _ensure_default_location(db):
    loc = db.query(Location).filter_by(location_name=settings.default_location_name).first()
    if not loc:
        loc = Location(
            location_name=settings.default_location_name,
            latitude=settings.default_location_lat,
            longitude=settings.default_location_lon,
            source="local_sensor", sensor_available=True,
        )
        db.add(loc)
        db.commit()
        db.refresh(loc)
    return loc


def _scheduled_ingest():
    db = SessionLocal()
    try:
        loc = _ensure_default_location(db)
        reading = ingest_reading(db, loc.id)
        if reading:
            logger.info(f"Ingested reading @ {reading.timestamp.isoformat()} AQI={reading.computed_aqi}")
    except Exception as e:
        logger.error(f"Scheduled ingest failed: {e}")
    finally:
        db.close()


def _bring_station_up_to_date():
    """
    The simulated station only gets readings while the backend runs. Fill the time
    it was off, or the forecast (last 30 h) and trends (last 30 days) have no data.
    """
    db = SessionLocal()
    try:
        loc = _ensure_default_location(db)
        count = db.query(SensorReading).filter_by(location_id=loc.id).count()
        if count < 50:
            logger.info("No/low historical data found -- backfilling 35 days of simulated sensor history "
                        "(Section 54: bootstrap dataset before real hardware history accumulates)...")
            backfill_history(db, loc.id, days=35, interval_minutes=15)
            logger.info("Backfill complete.")
            return
        latest = db.query(func.max(SensorReading.timestamp)).filter_by(location_id=loc.id).scalar()
        silence = datetime.now(timezone.utc) - latest
        if silence > timedelta(minutes=30):
            added = backfill_history(db, loc.id, since=latest)
            logger.info(f"Filled {added} simulated station readings since {latest.isoformat()}")
        if ON_VERCEL and silence >= STATION_INTERVAL:
            ingest_reading(db, loc.id)
    finally:
        db.close()


def _prepare_database():
    if engine.dialect.name != "postgresql":
        Base.metadata.create_all(bind=engine)
        _bring_station_up_to_date()
        return
    # Copies of the backend can start at the same moment. The first one does the
    # work, the others wait here and then find it done.
    with engine.begin() as lock:
        lock.execute(text("SELECT pg_advisory_xact_lock(720115)"))
        Base.metadata.create_all(bind=engine)
        _bring_station_up_to_date()


_refresh_lock = threading.Lock()
_refreshed_at = float("-inf")


def refresh_station():
    """
    Vercel pauses the backend between requests, so the 5-minute timer below cannot
    run there. The station gets its next reading when somebody looks at it instead.
    """
    global _refreshed_at
    if time.monotonic() - _refreshed_at < STATION_INTERVAL.total_seconds() or not _refresh_lock.acquire(blocking=False):
        return
    try:
        _prepare_database()
        _refreshed_at = time.monotonic()
    except Exception as e:
        logger.error(f"The station could not be refreshed: {e}")
    finally:
        _refresh_lock.release()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if ON_VERCEL:
        global _refreshed_at
        _prepare_database()
        _refreshed_at = time.monotonic()
        yield
        return

    _prepare_database()

    # Simulate the Raspberry Pi pushing a fresh reading every 5 minutes (Section 14: configurable sampling)
    scheduler.add_job(_scheduled_ingest, "interval", minutes=5, id="sensor_ingest",
                      replace_existing=True, next_run_time=datetime.now(timezone.utc))
    scheduler.add_job(_load_model)  # so the first forecast request does not wait for it
    scheduler.start()

    yield

    scheduler.shutdown()


app = FastAPI(
    title="AirSensePro API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

station = [Depends(refresh_station)] if ON_VERCEL else []
app.include_router(current.router, dependencies=station)
app.include_router(history.router, dependencies=station)
app.include_router(trends.router, dependencies=station)
app.include_router(predictions.router, dependencies=station)
app.include_router(sensors.router, dependencies=station)
app.include_router(alerts.router, dependencies=station)
app.include_router(location.router)
app.include_router(reports.router, dependencies=station)
app.include_router(devices.router)
app.include_router(devices.ws_router)


@app.get("/")
def root():
    return {
        "system": "AI-Powered AQI Monitoring & Prediction System",
        "status": "online",
        "time": datetime.now(timezone.utc),
        "docs": "/docs",
    }


@app.get("/api/health")
def health_check():
    return {"status": "ok"}
