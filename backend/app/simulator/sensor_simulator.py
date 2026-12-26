"""
Sensor Data Acquisition Layer -- SIMULATED (stands in for Sections 5-15:
Raspberry Pi + BME280 + SGP40 + ENS160 + MQ135/MQ7/MQ2 + HCHO + PM sensor).

No physical hardware is attached in this environment, so this module
generates physically-plausible, time-correlated synthetic readings
(diurnal PM/traffic pattern, weather-linked temperature/humidity, gas
sensor noise) and pushes them through the same validation step a real
Raspberry Pi would perform (Section 15) before they reach the cloud DB.

Swap this module for real GPIO/I2C/SPI sensor reads and the rest of the
system (validation -> AQI/health engines -> ML -> API -> dashboard) is
unaffected -- this is the ONLY file that would change on real hardware.
"""
import random
import math
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ..models import SensorReading, SensorStatus, Location
from ..aqi_engine import calculate_aqi

DEVICE_ID = "AQI_DEVICE_01"
SENSOR_IDS = ["BME280", "SGP40", "ENS160", "MQ135", "MQ7", "MQ2", "HCHO", "PM_SENSOR"]


def _diurnal_pm_base(ts: datetime) -> float:
    """Traffic-linked diurnal PM2.5 pattern: morning + evening rush peaks."""
    hour = ts.hour + ts.minute / 60
    morning_peak = 18 * math.exp(-((hour - 8.5) ** 2) / (2 * 1.6 ** 2))
    evening_peak = 22 * math.exp(-((hour - 19.5) ** 2) / (2 * 2.0 ** 2))
    night_baseline = 14 + 6 * math.exp(-((hour - 3) ** 2) / (2 * 3 ** 2))
    return 20 + morning_peak + evening_peak + night_baseline * 0.3


def generate_reading(ts: datetime = None, seed_offset: int = 0) -> dict:
    ts = ts or datetime.now(timezone.utc)
    rnd = random.Random(int(ts.timestamp()) + seed_offset)

    pm25_base = _diurnal_pm_base(ts)
    pm25 = max(2.0, rnd.gauss(pm25_base, 4.0))
    pm10 = max(pm25, pm25 * rnd.uniform(1.3, 1.9) + rnd.gauss(0, 3))
    pm1 = max(0.5, pm25 * rnd.uniform(0.55, 0.75))

    temp_base = 24 + 6 * math.sin((ts.hour - 9) / 24 * 2 * math.pi)
    temperature = round(rnd.gauss(temp_base, 1.2), 1)
    humidity = round(max(20, min(95, rnd.gauss(70 - (temperature - 24) * 2, 6))), 1)
    pressure = round(rnd.gauss(1008, 3), 1)

    co = max(0.1, rnd.gauss(0.8 + pm25 / 60, 0.3))
    tvoc = max(20, rnd.gauss(180 + pm25 * 4, 60))
    eco2 = max(400, rnd.gauss(500 + pm25 * 6, 80))
    voc_index = max(50, min(500, rnd.gauss(100 + pm25 * 2, 30)))
    hcho = max(0.005, rnd.gauss(0.02 + pm25 / 2000, 0.01))

    mq135_value = max(0, rnd.gauss(200 + pm25 * 5, 40))
    mq2_value = max(0, rnd.gauss(150 + pm25 * 3, 30))

    aqi_result = calculate_aqi(pm25=pm25, pm10=pm10, co=co)

    return {
        "device_id": DEVICE_ID, "timestamp": ts,
        "temperature": temperature, "humidity": humidity, "pressure": pressure,
        "pm1": round(pm1, 1), "pm25": round(pm25, 1), "pm10": round(pm10, 1),
        "co": round(co, 2), "tvoc": round(tvoc, 1), "eco2": round(eco2, 1),
        "voc_index": round(voc_index, 1), "hcho": round(hcho, 3),
        "mq135_value": round(mq135_value, 1), "mq2_value": round(mq2_value, 1),
        "computed_aqi": aqi_result.aqi,
    }


def validate_reading(reading: dict) -> bool:
    """Section 15: range validation / sanity checks before cloud storage."""
    checks = [
        0 <= reading["pm25"] <= 1000,
        0 <= reading["pm10"] <= 1500,
        -10 <= reading["temperature"] <= 55,
        0 <= reading["humidity"] <= 100,
        850 <= reading["pressure"] <= 1100,
        reading["co"] >= 0,
    ]
    return all(checks)


def ingest_reading(db: Session, location_id: int, ts: datetime = None, seed_offset: int = 0) -> SensorReading | None:
    data = generate_reading(ts=ts, seed_offset=seed_offset)
    if not validate_reading(data):
        return None
    reading = SensorReading(location_id=location_id, **data)
    db.add(reading)
    db.commit()
    db.refresh(reading)
    _refresh_sensor_status(db)
    return reading


def _refresh_sensor_status(db: Session):
    now = datetime.now(timezone.utc)
    for sensor_id in SENSOR_IDS:
        status = db.query(SensorStatus).filter_by(device_id=DEVICE_ID, sensor_id=sensor_id).first()
        online = random.random() > 0.02  # ~2% simulated flakiness
        if status is None:
            status = SensorStatus(device_id=DEVICE_ID, sensor_id=sensor_id)
            db.add(status)
        status.status = "ONLINE" if online else "OFFLINE"
        status.last_seen = now
        status.error_message = None if online else "No response from sensor bus"
    db.commit()


def backfill_history(db: Session, location_id: int, days: int = 35, interval_minutes: int = 15,
                     since: datetime = None):
    """Populate historical sensor_readings so the ML pipeline and 30-day
    trend views have real data to work with (Section 54: bootstrap with
    generated/public-style data before real hardware history accumulates)."""
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    if since is not None:  # continue from an existing reading instead
        start = max(start, since + timedelta(minutes=interval_minutes))
    ts = start
    count = 0
    batch = []
    while ts < now:
        data = generate_reading(ts=ts, seed_offset=count)
        if validate_reading(data):
            batch.append(SensorReading(location_id=location_id, **data))
        ts += timedelta(minutes=interval_minutes)
        count += 1
        if len(batch) >= 500:
            db.add_all(batch)
            db.commit()
            batch = []
    if batch:
        db.add_all(batch)
        db.commit()
    _refresh_sensor_status(db)
    return count
