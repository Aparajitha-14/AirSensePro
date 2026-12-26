"""
One-shot setup script: creates tables, backfills 35 days of simulated
historical sensor data (Section 54 bootstrap dataset), then trains the
ML prediction model (Section 52 training pipeline) and prints the
model comparison report (Section 32).

Usage (from backend/):
    python seed_data.py
"""
import logging
logging.basicConfig(level=logging.INFO)

from app.database import Base, engine, SessionLocal
from app.models import Location
from app.config import settings
from app.simulator.sensor_simulator import backfill_history
from app.ml.train import train_and_select
import json


def main():
    print("Creating database tables...")
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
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
            print(f"Created default location: {loc.location_name}")

        print("Backfilling 35 days of simulated historical sensor data (15-min intervals)...")
        count = backfill_history(db, loc.id, days=35, interval_minutes=15)
        print(f"Backfilled {count} readings.")
    finally:
        db.close()

    print("Training ML models (Linear Regression / Random Forest / Gradient Boosting)...")
    report = train_and_select()
    print("\n=== Model Comparison ===")
    print(json.dumps(report["results"], indent=2))
    print(f"\nSelected model: {report['selected_model']}  (version {report['model_version']})")
    print("\nSetup complete. Start the API with:  uvicorn app.main:app --reload --port 8000")


if __name__ == "__main__":
    main()
