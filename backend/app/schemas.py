"""Pydantic schemas (API request/response contracts)."""
from pydantic import BaseModel, EmailStr, ConfigDict
from datetime import datetime
from typing import Optional, List


class LocationOut(BaseModel):
    id: int
    location_name: str
    latitude: float
    longitude: float
    source: str
    sensor_available: bool
    is_live: bool = False  # has a reading from the last 24 hours

    class Config:
        from_attributes = True


class SensorReadingOut(BaseModel):
    id: int
    device_id: str
    location_id: int
    timestamp: datetime
    temperature: Optional[float]
    humidity: Optional[float]
    pressure: Optional[float]
    pm1: Optional[float]
    pm25: Optional[float]
    pm10: Optional[float]
    co: Optional[float]
    tvoc: Optional[float]
    eco2: Optional[float]
    voc_index: Optional[float]
    hcho: Optional[float]
    mq135_value: Optional[float]
    mq2_value: Optional[float]
    computed_aqi: Optional[float]

    class Config:
        from_attributes = True


class ParameterStatus(BaseModel):
    parameter: str
    value: Optional[float]
    unit: str
    status: str          # WITHIN_GUIDELINE | NEAR_GUIDELINE | ABOVE_GUIDELINE | CRITICAL
    guideline_value: Optional[float]
    guideline_source: str


class CurrentAQIOut(BaseModel):
    location: str
    data_source: str
    current_aqi: float
    category: str
    last_updated: datetime
    health_score: float
    health_status: str
    parameters: List[ParameterStatus]


class InsightsOut(BaseModel):
    location: str
    generated_at: datetime
    insights: List[str]


class TrendPoint(BaseModel):
    timestamp: datetime
    value: float


class TrendOut(BaseModel):
    parameter: str
    location: str
    points: List[TrendPoint]
    minimum: float
    maximum: float
    average: float
    trend_direction: str


class PredictionPoint(BaseModel):
    forecast_timestamp: datetime
    predicted_aqi: float
    predicted_pm25: Optional[float] = None
    predicted_pm10: Optional[float] = None
    risk_level: str


class PredictionOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    location: str
    model_version: str
    generated_at: datetime
    predictions: List[PredictionPoint]
    predicted_peak_aqi: float
    predicted_peak_time: datetime
    predicted_min_aqi: float


class RecommendationOut(BaseModel):
    risk_level: str
    recommendations: List[str]
    respiratory_tips: List[str]


class AlertOut(BaseModel):
    id: int
    alert_type: str
    parameter: str
    message: str
    severity: str
    created_at: datetime

    class Config:
        from_attributes = True


class ReportRequestIn(BaseModel):
    email: EmailStr
    location_name: Optional[str] = None
    format: str = "pdf"  # pdf | excel


class ReportRequestOut(BaseModel):
    id: int
    status: str
    message: str


class SensorStatusOut(BaseModel):
    device_id: str
    sensor_id: str
    status: str
    last_seen: datetime

    class Config:
        from_attributes = True
