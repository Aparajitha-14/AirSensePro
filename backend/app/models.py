"""
SQLAlchemy ORM models mirroring the SRS "Database Structure" (Section 17):
sensor_readings, aqi_predictions, locations, health_recommendations,
sensor_status -- plus a small alerts table used by the alerting endpoints.
"""
from sqlalchemy import (
    Column, Integer, Float, String, Boolean, ForeignKey, LargeBinary, Text
)
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
from .database import Base, UTCDateTime


def utcnow():
    return datetime.now(timezone.utc)


class Location(Base):
    __tablename__ = "locations"

    id = Column(Integer, primary_key=True, index=True)
    location_name = Column(String, unique=True, index=True, nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    source = Column(String, default="local_sensor")  # local_sensor | external_api
    sensor_available = Column(Boolean, default=False)

    readings = relationship("SensorReading", back_populates="location")


class SensorReading(Base):
    __tablename__ = "sensor_readings"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, index=True, default="AQI_DEVICE_01")
    location_id = Column(Integer, ForeignKey("locations.id"), index=True)
    timestamp = Column(UTCDateTime, default=utcnow, index=True)

    temperature = Column(Float)
    humidity = Column(Float)
    pressure = Column(Float)

    pm1 = Column(Float)
    pm25 = Column(Float)
    pm10 = Column(Float)

    co = Column(Float)
    tvoc = Column(Float)
    eco2 = Column(Float)
    voc_index = Column(Float)
    hcho = Column(Float)

    mq135_value = Column(Float)
    mq2_value = Column(Float)

    computed_aqi = Column(Float)  # AQI computed from this reading

    location = relationship("Location", back_populates="readings")


class AQIPrediction(Base):
    __tablename__ = "aqi_predictions"

    id = Column(Integer, primary_key=True, index=True)
    location_id = Column(Integer, ForeignKey("locations.id"), index=True)
    prediction_timestamp = Column(UTCDateTime, default=utcnow)  # when the forecast was generated
    forecast_timestamp = Column(UTCDateTime, index=True)         # the future hour being forecast
    predicted_aqi = Column(Float)
    predicted_pm25 = Column(Float)
    predicted_pm10 = Column(Float)
    risk_level = Column(String)
    model_version = Column(String)


class HealthRecommendation(Base):
    __tablename__ = "health_recommendations"

    id = Column(Integer, primary_key=True, index=True)
    aqi_range = Column(String)       # e.g. "0-50"
    risk_level = Column(String)      # Good / Moderate / Poor / Very Poor / Severe
    recommendation = Column(Text)
    target_group = Column(String)    # General / Sensitive / Asthma / COPD / Children / Elderly


class SensorStatus(Base):
    __tablename__ = "sensor_status"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, index=True)
    sensor_id = Column(String, index=True)
    status = Column(String, default="ONLINE")  # ONLINE | OFFLINE | ERROR
    last_seen = Column(UTCDateTime, default=utcnow)
    error_message = Column(String, nullable=True)


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    location_id = Column(Integer, ForeignKey("locations.id"))
    created_at = Column(UTCDateTime, default=utcnow)
    alert_type = Column(String)     # REALTIME | PREDICTION
    parameter = Column(String)      # AQI, PM2.5, CO, ...
    message = Column(Text)
    severity = Column(String)       # WARNING | CRITICAL
    acknowledged = Column(Boolean, default=False)


class ReportRequest(Base):
    __tablename__ = "report_requests"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, index=True)
    location_id = Column(Integer, ForeignKey("locations.id"))
    requested_at = Column(UTCDateTime, default=utcnow)
    format = Column(String, default="pdf")  # pdf | excel
    status = Column(String, default="PENDING")  # PENDING | SENT | FAILED
    file_path = Column(String, nullable=True)


class ReportFile(Base):
    """
    The report itself. The copy on disk is gone when the download is answered
    by another copy of the backend, which happens on Vercel.
    """
    __tablename__ = "report_files"

    report_id = Column(Integer, ForeignKey("report_requests.id"), primary_key=True)
    content = Column(LargeBinary, nullable=False)


# ── Live Device tables (separate from simulator data) ──────────────


class Device(Base):
    """Registered physical sensor devices (Raspberry Pi stations)."""
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False, default="Unnamed Device")
    location = Column(String, nullable=True)
    api_key_hash = Column(String, nullable=False)
    last_seen_at = Column(UTCDateTime, nullable=True)
    created_at = Column(UTCDateTime, default=utcnow)

    readings = relationship("DeviceReading", back_populates="device")


class DeviceReading(Base):
    """
    Readings from physical sensor devices.
    Separate table from sensor_readings to avoid any risk to the existing
    simulator-based dashboard and ML pipeline.

    NOTE: pm1, pm25, pm10 columns exist but are always NULL — no PM sensor
    is installed.  The Live Device tab shows "Sensor not installed" for PM.
    """
    __tablename__ = "device_readings"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(String, ForeignKey("devices.device_id"), index=True, nullable=False)
    timestamp = Column(UTCDateTime, default=utcnow, index=True)

    # BME280
    temperature = Column(Float, nullable=True)
    humidity = Column(Float, nullable=True)
    pressure = Column(Float, nullable=True)

    # ENS160
    eco2 = Column(Float, nullable=True)       # ppm
    tvoc = Column(Float, nullable=True)       # ppb
    aqi_uba = Column(Integer, nullable=True)  # 1-5

    # SGP40
    voc_index = Column(Float, nullable=True)  # 0-500

    # MQ sensors (ppm estimates from mq.py)
    mq135_ppm = Column(Float, nullable=True)
    mq7_co_ppm = Column(Float, nullable=True)  # CO in ppm — used for EPA sub-index
    mq2_smoke_ppm = Column(Float, nullable=True)

    # HCHO (DFRobot Fermion MEMS, mg/m³)
    hcho = Column(Float, nullable=True)

    # PM columns — always NULL (no PM sensor installed)
    pm1 = Column(Float, nullable=True)
    pm25 = Column(Float, nullable=True)
    pm10 = Column(Float, nullable=True)

    # Raw ADC voltages for debugging
    adc_a0_raw = Column(Float, nullable=True)
    adc_a1_raw = Column(Float, nullable=True)
    adc_a2_raw = Column(Float, nullable=True)
    adc_a3_raw = Column(Float, nullable=True)

    # Corrected sensor voltages (after voltage divider correction)
    mq135_voltage = Column(Float, nullable=True)
    mq7_voltage = Column(Float, nullable=True)
    mq2_voltage = Column(Float, nullable=True)
    hcho_voltage = Column(Float, nullable=True)

    # Computed indoor AQI (gas-based, no PM)
    computed_indoor_aqi = Column(Float, nullable=True)

    device = relationship("Device", back_populates="readings")
