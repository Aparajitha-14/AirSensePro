"""Pydantic schemas for the Live Device API."""
import logging

from pydantic import BaseModel, Field, ConfigDict, ValidationError, field_validator
from datetime import datetime
from typing import Optional, List

logger = logging.getLogger("aqi_system.devices")


class DeviceReadingIn(BaseModel):
    """Single reading payload from the Pi agent."""
    device_id: Optional[str] = None  # can come from URL path instead
    timestamp: Optional[datetime] = None

    # BME280
    temperature: Optional[float] = Field(None, ge=-40, le=85)
    humidity: Optional[float] = Field(None, ge=0, le=100)
    pressure: Optional[float] = Field(None, ge=300, le=1200)

    # ENS160
    eco2: Optional[float] = Field(None, ge=400, le=65000)
    tvoc: Optional[float] = Field(None, ge=0, le=65000)
    aqi_uba: Optional[int] = Field(None, ge=1, le=5)

    # SGP40
    voc_index: Optional[float] = Field(None, ge=0, le=500)

    # MQ sensors
    mq135_ppm: Optional[float] = Field(None, ge=0)
    mq7_co_ppm: Optional[float] = Field(None, ge=0, le=1000)
    mq2_smoke_ppm: Optional[float] = Field(None, ge=0)

    # HCHO
    hcho: Optional[float] = Field(None, ge=0, le=10)

    # PM — always null (no sensor), accepted for forward-compat
    pm1: Optional[float] = None
    pm25: Optional[float] = None
    pm10: Optional[float] = None

    # Raw ADC voltages (debugging)
    adc_a0_raw: Optional[float] = None
    adc_a1_raw: Optional[float] = None
    adc_a2_raw: Optional[float] = None
    adc_a3_raw: Optional[float] = None
    mq135_voltage: Optional[float] = None
    mq7_voltage: Optional[float] = None
    mq2_voltage: Optional[float] = None
    hcho_voltage: Optional[float] = None

    @field_validator("temperature", "humidity", "pressure", "eco2", "tvoc", "aqi_uba", "voc_index",
                     "mq135_ppm", "mq7_co_ppm", "mq2_smoke_ppm", "hcho", mode="wrap")
    @classmethod
    def drop_impossible_value(cls, value, validate, info):
        """
        One sensor out of range (the ENS160 sends eCO2 = 0 while it warms up)
        counts as "no data" for that sensor. It must not reject the readings
        of all the others.
        """
        try:
            return validate(value)
        except ValidationError:
            logger.warning(f"Ignoring {info.field_name}={value!r}: outside the sensor's range")
            return None


class DeviceReadingBatchIn(BaseModel):
    """Batch of readings from the Pi agent's offline buffer."""
    readings: List[DeviceReadingIn]


class DeviceRegisterIn(BaseModel):
    device_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field("Unnamed Device", max_length=128)
    location: Optional[str] = Field(None, max_length=128)


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: str
    name: str
    location: Optional[str]
    last_seen_at: Optional[datetime]
    created_at: datetime
    is_online: bool = False


class DeviceReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: str
    timestamp: datetime
    temperature: Optional[float] = None
    humidity: Optional[float] = None
    pressure: Optional[float] = None
    eco2: Optional[float] = None
    tvoc: Optional[float] = None
    aqi_uba: Optional[int] = None
    voc_index: Optional[float] = None
    mq135_ppm: Optional[float] = None
    mq7_co_ppm: Optional[float] = None
    mq2_smoke_ppm: Optional[float] = None
    hcho: Optional[float] = None
    computed_indoor_aqi: Optional[float] = None


class DeviceCurrentOut(BaseModel):
    device_id: str
    device_name: str
    is_online: bool
    last_seen_seconds_ago: Optional[float] = None
    reading: Optional[DeviceReadingOut] = None
    indoor_aqi: Optional[float] = None
    indoor_aqi_label: str = "Indoor AQI (gas-based)"
    indoor_aqi_dominant: Optional[str] = None
    indoor_aqi_sub_indices: Optional[dict] = None
    category: Optional[str] = None
    category_color: Optional[str] = None
    health_score: Optional[float] = None
    health_status: Optional[str] = None
    health_components: Optional[dict] = None
    recommendations: Optional[List[str]] = None
    respiratory_tips: Optional[List[str]] = None


class DeviceHistoryOut(BaseModel):
    device_id: str
    range: str
    readings: List[DeviceReadingOut]
    count: int


class DevicePredictionOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    device_id: str
    model_status: str  # "ready" | "collecting_data"
    model_version: Optional[str] = None
    data_days: Optional[float] = None
    predictions: Optional[List[dict]] = None
    message: Optional[str] = None


class DeviceReportIn(BaseModel):
    email: str = Field(..., min_length=5)
    format: str = Field("pdf", pattern="^(pdf|excel)$")


class DeviceReportOut(BaseModel):
    id: int
    status: str
    message: str
