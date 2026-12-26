"""
Live Device API Router.

Endpoints for physical Raspberry Pi sensor stations:
  POST /api/devices/register          — register a new device, returns API key
  POST /api/devices/{id}/readings     — ingest single or batch readings
  GET  /api/devices                   — list devices with online/offline status
  GET  /api/devices/{id}/current      — latest reading + indoor AQI + health
  GET  /api/devices/{id}/history      — historical readings (1h|24h|7d|30d)
  GET  /api/devices/{id}/predict      — 24h indoor AQI forecast
  POST /api/devices/{id}/report       — generate PDF/Excel report
  GET  /api/devices/{id}/report/{rid}/download — download a generated report
  WS   /ws/devices/{id}               — real-time reading stream (no /api prefix)
"""
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Header, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session
from sqlalchemy import desc, func

from ..config import ON_VERCEL
from ..database import get_db
from ..models import Device, DeviceReading, ReportRequest
from ..schemas_device import (
    DeviceRegisterIn, DeviceReadingIn, DeviceReadingBatchIn,
    DeviceOut, DeviceCurrentOut, DeviceHistoryOut, DeviceReadingOut,
    DevicePredictionOut, DeviceReportIn, DeviceReportOut,
)
from ..services.device_aqi import calculate_indoor_aqi, calculate_indoor_health_score
from .reports import report_response, save_report
from ..services.report_service import build_pdf_report, build_excel_report
from ..services.email_service import email_report
from ..thresholds import get_aqi_category, guideline_limit, guideline_status, readable, WHO_GUIDELINES
from ..recommendation_engine import get_recommendations

logger = logging.getLogger("aqi_system.devices")

router = APIRouter(prefix="/api", tags=["devices"])
ws_router = APIRouter(tags=["devices"])  # the stream lives at /ws/..., outside /api

LOOPBACK = {"127.0.0.1", "::1"}
HIDDEN_DEVICE_IDS = {"test-mock-01", "test-01"}
HIDDEN_DEVICE_NAMES = {"Mock Test Device", "Test Device"}

# ── WebSocket connection manager ────────────────────────────────────

class ConnectionManager:
    """Simple in-memory WebSocket connection manager per device."""

    def __init__(self):
        self._connections: dict[str, list[WebSocket]] = {}

    async def connect(self, device_id: str, ws: WebSocket):
        await ws.accept()
        self._connections.setdefault(device_id, []).append(ws)

    def disconnect(self, device_id: str, ws: WebSocket):
        conns = self._connections.get(device_id, [])
        if ws in conns:
            conns.remove(ws)

    async def broadcast(self, device_id: str, data: dict):
        conns = list(self._connections.get(device_id, []))
        if not conns:
            return
        # send_json cannot encode datetimes or Pydantic models. That error used to
        # be taken for a closed connection, so no viewer ever received a reading.
        data = jsonable_encoder(data)
        dead = []
        for ws in conns:
            try:
                await ws.send_json(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(device_id, ws)


ws_manager = ConnectionManager()


# ── Helpers ─────────────────────────────────────────────────────────

def _hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode()).hexdigest()


def _verify_device_key(db: Session, device_id: str, key: str):
    device = db.query(Device).filter_by(device_id=device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found")
    if device.api_key_hash != _hash_key(key):
        raise HTTPException(status_code=403, detail="Invalid device API key")
    return device


def _is_online(device: Device) -> bool:
    if device.last_seen_at is None:
        return False
    return (datetime.now(timezone.utc) - device.last_seen_at.replace(tzinfo=timezone.utc)).total_seconds() < 30


def _build_device_parameter_statuses(reading: DeviceReading):
    """Build WHO guideline comparison for each device parameter, similar to
    aggregator.build_parameter_statuses but adapted for device readings.
    Note: PM2.5/PM10 are excluded since the device has no PM sensor."""
    DEVICE_PARAM_META = [
        ("mq7_co_ppm", "CO", "ppm", "co"),
        ("tvoc", "TVOC", "ppb", "tvoc"),
        ("eco2", "eCO₂", "ppm", "eco2"),
        ("voc_index", "VOC Index", "index", "voc_index"),
        ("hcho", "HCHO", "mg/m³", "hcho"),
        ("temperature", "Temperature", "°C", None),
        ("humidity", "Humidity", "%", None),
        ("pressure", "Pressure", "hPa", None),
    ]
    statuses = []
    for attr, label, unit, guideline_key in DEVICE_PARAM_META:
        value = getattr(reading, attr, None)
        if guideline_key and guideline_key in WHO_GUIDELINES:
            status, guideline_value = guideline_status(guideline_key, value)
        else:
            status, guideline_value = "UNKNOWN", None
        statuses.append({
            "parameter": label, "value": round(value, 3) if isinstance(value, float) else value,
            "unit": unit, "status": status, "guideline_value": guideline_value,
            "guideline_source": WHO_GUIDELINES.get(guideline_key, {}).get("source", "Project reference") if guideline_key else "Project reference",
        })
    return statuses


def _build_device_alerts(reading: DeviceReading):
    """Generate real-time alerts from a device reading based on WHO guideline comparison."""
    ALERT_PARAMS = [
        ("mq7_co_ppm", "CO", "co", " ppm"),
        ("tvoc", "TVOC", "tvoc", " ppb"),
        ("eco2", "eCO₂", "eco2", " ppm"),
        ("hcho", "HCHO", "hcho", " mg/m³"),
        ("voc_index", "VOC Index", "voc_index", ""),
    ]
    alerts = []
    for attr, label, guideline_key, unit in ALERT_PARAMS:
        value = getattr(reading, attr, None)
        if value is None or guideline_key not in WHO_GUIDELINES:
            continue
        status, gval = guideline_status(guideline_key, value)
        if status == "ABOVE_GUIDELINE":
            alerts.append({
                "id": f"device-alert-{attr}", "parameter": label, "severity": "WARNING",
                "message": f"{label} is {readable(value)}{unit}, above the {gval:g}{unit} limit.",
                "created_at": reading.timestamp.isoformat() if reading.timestamp else None,
            })
        elif status == "CRITICAL":
            alerts.append({
                "id": f"device-alert-{attr}", "parameter": label, "severity": "CRITICAL",
                "message": f"{label} is {readable(value)}{unit}, more than twice the {gval:g}{unit} limit. Ventilate the room now.",
                "created_at": reading.timestamp.isoformat() if reading.timestamp else None,
            })
    return alerts


def _build_device_insights(reading: DeviceReading, db: Session):
    """Generate simple insights for the device based on current and recent readings."""
    insights = []

    # Current AQI category
    if reading.computed_indoor_aqi is not None:
        cat, _ = get_aqi_category(reading.computed_indoor_aqi)
        insights.append(f"Current Indoor AQI category is '{cat}' based on gas-phase sensor readings.")

    # Recent trend (last 1 hour)
    one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    recent = (
        db.query(DeviceReading)
        .filter(DeviceReading.device_id == reading.device_id, DeviceReading.timestamp >= one_hour_ago)
        .order_by(DeviceReading.timestamp).all()
    )
    if len(recent) >= 2:
        first_aqi = recent[0].computed_indoor_aqi
        last_aqi = recent[-1].computed_indoor_aqi
        if first_aqi and last_aqi and first_aqi > 0:
            pct = ((last_aqi - first_aqi) / first_aqi) * 100
            if round(pct) == 0:
                insights.append("Indoor AQI is about the same as an hour ago.")
            else:
                direction = "increased" if pct > 0 else "decreased"
                insights.append(f"Indoor AQI has {direction} by {abs(round(pct))}% in the last hour.")

    # Identify highest gas-phase contributor
    param_vals = {}
    for attr, label, gkey in [("mq7_co_ppm", "CO", "co"), ("tvoc", "TVOC", "tvoc"),
                               ("eco2", "eCO₂", "eco2"), ("hcho", "HCHO", "hcho"),
                               ("voc_index", "VOC Index", "voc_index")]:
        v = getattr(reading, attr, None)
        if v is not None and gkey in WHO_GUIDELINES:
            ratio = v / guideline_limit(gkey)
            param_vals[label] = ratio
    if param_vals:
        highest = max(param_vals, key=param_vals.get)
        insights.append(f"{highest} is the most elevated parameter relative to its guideline threshold.")

    # Thermal comfort
    if reading.temperature is not None and reading.humidity is not None:
        if 20 <= reading.temperature <= 26 and 30 <= reading.humidity <= 60:
            insights.append("Temperature and humidity are within the comfort zone.")
        else:
            issues = []
            if reading.temperature < 20:
                issues.append("temperature is below the comfort range")
            elif reading.temperature > 26:
                issues.append("temperature is above the comfort range")
            if reading.humidity < 30:
                issues.append("humidity is low")
            elif reading.humidity > 60:
                issues.append("humidity is high")
            if issues:
                insights.append(f"Note: {', '.join(issues)}. Consider ventilation adjustments.")

    return insights


def _build_sensor_statuses(reading: DeviceReading):
    """Build sensor online/offline pills based on whether each sensor returned data."""
    SENSORS = [
        ("BME280", ["temperature", "humidity", "pressure"]),
        ("ENS160", ["eco2", "tvoc", "aqi_uba"]),
        ("SGP40", ["voc_index"]),
        ("MQ-135", ["mq135_ppm"]),
        ("MQ-7", ["mq7_co_ppm"]),
        ("MQ-2", ["mq2_smoke_ppm"]),
        ("HCHO", ["hcho"]),
    ]
    statuses = []
    for sensor_id, fields in SENSORS:
        has_data = any(getattr(reading, f, None) is not None for f in fields)
        statuses.append({
            "sensor_id": sensor_id,
            "status": "ONLINE" if has_data else "OFFLINE",
        })
    return statuses


def _build_current_response(device: Device, reading: DeviceReading | None, db: Session = None) -> dict:
    now = datetime.now(timezone.utc)
    online = _is_online(device)
    last_seen_sec = None
    if device.last_seen_at:
        last_seen_sec = round((now - device.last_seen_at.replace(tzinfo=timezone.utc)).total_seconds(), 1)

    if reading is None:
        return {
            "device_id": device.device_id,
            "device_name": device.name,
            "is_online": online,
            "last_seen_seconds_ago": last_seen_sec,
        }

    # Indoor AQI
    aqi_result = calculate_indoor_aqi(
        co_ppm=reading.mq7_co_ppm,
        aqi_uba=reading.aqi_uba,
        tvoc=reading.tvoc,
        eco2=reading.eco2,
        voc_index=reading.voc_index,
        hcho=reading.hcho,
    )

    # Health score
    hs = calculate_indoor_health_score(
        indoor_aqi=aqi_result["indoor_aqi"],
        co_ppm=reading.mq7_co_ppm,
        voc_index=reading.voc_index,
        hcho=reading.hcho,
        tvoc=reading.tvoc,
        eco2=reading.eco2,
        temperature=reading.temperature,
        humidity=reading.humidity,
    )

    category, color = get_aqi_category(aqi_result["indoor_aqi"])
    recs, tips = get_recommendations(category, indoor=True)

    # Parameter statuses (WHO guidelines)
    parameters = _build_device_parameter_statuses(reading)

    # Alerts
    alerts = _build_device_alerts(reading)

    # Insights (need db for trend queries)
    insights = _build_device_insights(reading, db) if db else []

    # Sensor statuses
    sensor_statuses = _build_sensor_statuses(reading)

    return {
        "device_id": device.device_id,
        "device_name": device.name,
        "is_online": online,
        "last_seen_seconds_ago": last_seen_sec,
        "reading": DeviceReadingOut.model_validate(reading),
        "indoor_aqi": aqi_result["indoor_aqi"],
        "indoor_aqi_label": aqi_result["label"],
        "indoor_aqi_dominant": aqi_result["dominant"],
        "indoor_aqi_sub_indices": aqi_result["sub_indices"],
        "category": category,
        "category_color": color,
        "health_score": hs["score"],
        "health_status": hs["status"],
        "health_components": hs["components"],
        "recommendations": recs,
        "respiratory_tips": tips,
        "parameters": parameters,
        "alerts": alerts,
        "insights": insights,
        "sensor_statuses": sensor_statuses,
    }


# ── Device Registration ────────────────────────────────────────────

@router.post("/devices/register")
def register_device(payload: DeviceRegisterIn, request: Request, db: Session = Depends(get_db)):
    raw_key = secrets.token_urlsafe(32)
    existing = db.query(Device).filter_by(device_id=payload.device_id).first()
    if existing:
        # serial_bridge.py keeps its key in serial_bridge.json. If that file is lost
        # the bridge registers again, and a flat refusal would lock the hardware out
        # for good. Issue a new key, but only to a program on this same machine and
        # only while the device is silent, so a working device is never cut off.
        # On Vercel every request can look local, because its own proxy sits in between.
        local = not ON_VERCEL and request.client is not None and request.client.host in LOOPBACK
        if _is_online(existing):
            raise HTTPException(status_code=409, detail=f"“{existing.name}” is already sending from another program or computer. "
                                                        "Stop that one, wait 30 seconds and try again.")
        if not local:
            raise HTTPException(status_code=409, detail=f"“{existing.name}” was added from another browser. "
                                                        "Choose a different name for this one.")
        existing.api_key_hash = _hash_key(raw_key)
        db.commit()
        logger.info(f"Issued a new key for device '{existing.device_id}' to a local program")
        return {
            "device_id": existing.device_id,
            "api_key": raw_key,
            "message": "New API key issued. The previous key no longer works.",
        }

    device = Device(
        device_id=payload.device_id,
        name=payload.name,
        location=payload.location,
        api_key_hash=_hash_key(raw_key),
    )
    db.add(device)
    db.commit()
    db.refresh(device)

    return {
        "device_id": device.device_id,
        "api_key": raw_key,
        "message": "Save this API key — it cannot be retrieved again.",
    }


# ── Ingest Readings ────────────────────────────────────────────────

@router.post("/devices/{device_id}/readings")
async def ingest_readings(
    device_id: str,
    payload: DeviceReadingIn | DeviceReadingBatchIn = None,
    x_device_key: str = Header(..., alias="X-Device-Key"),
    db: Session = Depends(get_db),
):
    device = _verify_device_key(db, device_id, x_device_key)

    # Support both single and batch payloads
    if isinstance(payload, DeviceReadingBatchIn):
        readings_data = payload.readings
    else:
        readings_data = [payload]

    results = []
    latest_response = None
    for r in readings_data:
        aqi_result = calculate_indoor_aqi(
            co_ppm=r.mq7_co_ppm,
            aqi_uba=r.aqi_uba,
            tvoc=r.tvoc,
            eco2=r.eco2,
            voc_index=r.voc_index,
            hcho=r.hcho,
        )

        reading = DeviceReading(
            device_id=device_id,
            timestamp=r.timestamp or datetime.now(timezone.utc),
            temperature=r.temperature,
            humidity=r.humidity,
            pressure=r.pressure,
            eco2=r.eco2,
            tvoc=r.tvoc,
            aqi_uba=r.aqi_uba,
            voc_index=r.voc_index,
            mq135_ppm=r.mq135_ppm,
            mq7_co_ppm=r.mq7_co_ppm,
            mq2_smoke_ppm=r.mq2_smoke_ppm,
            hcho=r.hcho,
            adc_a0_raw=r.adc_a0_raw,
            adc_a1_raw=r.adc_a1_raw,
            adc_a2_raw=r.adc_a2_raw,
            adc_a3_raw=r.adc_a3_raw,
            mq135_voltage=r.mq135_voltage,
            mq7_voltage=r.mq7_voltage,
            mq2_voltage=r.mq2_voltage,
            hcho_voltage=r.hcho_voltage,
            computed_indoor_aqi=aqi_result["indoor_aqi"],
        )
        db.add(reading)
        results.append(reading)

    device.last_seen_at = datetime.now(timezone.utc)
    db.commit()

    # Broadcast latest reading via WebSocket
    if results:
        # Not results[-1]: after an outage the Pi sends its buffered, older readings
        # after a fresh one, and those must not be shown as the current state.
        latest = (
            db.query(DeviceReading)
            .filter_by(device_id=device_id)
            .order_by(desc(DeviceReading.timestamp))
            .first()
        )
        response_data = _build_current_response(device, latest, db)
        latest_response = response_data
        await ws_manager.broadcast(device_id, response_data)

    return {
        "status": "ok",
        "ingested": len(results),
        "indoor_aqi": latest_response.get("indoor_aqi") if latest_response else None,
    }


# ── List Devices ────────────────────────────────────────────────────

@router.get("/devices", response_model=List[DeviceOut])
def list_devices(db: Session = Depends(get_db)):
    devices = db.query(Device).all()
    result = []
    for d in devices:
        if d.device_id in HIDDEN_DEVICE_IDS or d.name in HIDDEN_DEVICE_NAMES:
            continue
        out = DeviceOut.model_validate(d)
        out.is_online = _is_online(d)
        result.append(out)
    return result


# ── Current Reading ─────────────────────────────────────────────────

@router.get("/devices/{device_id}/current")
def device_current(device_id: str, db: Session = Depends(get_db)):
    device = db.query(Device).filter_by(device_id=device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found")

    reading = (
        db.query(DeviceReading)
        .filter_by(device_id=device_id)
        .order_by(desc(DeviceReading.timestamp))
        .first()
    )

    return _build_current_response(device, reading, db)


# ── History ─────────────────────────────────────────────────────────

RANGE_DELTAS = {
    "1h": timedelta(hours=1),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
}


@router.get("/devices/{device_id}/history")
def device_history(
    device_id: str,
    range: str = Query("24h", pattern="^(1h|24h|7d|30d)$"),
    db: Session = Depends(get_db),
):
    device = db.query(Device).filter_by(device_id=device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found")

    delta = RANGE_DELTAS.get(range, timedelta(hours=24))
    cutoff = datetime.now(timezone.utc) - delta

    query = (
        db.query(DeviceReading)
        .filter(DeviceReading.device_id == device_id, DeviceReading.timestamp >= cutoff)
        .order_by(DeviceReading.timestamp)
    )

    # Downsample in the database to ~300 points: a device sending every few
    # seconds has hundreds of thousands of rows after a month.
    step = query.count() // 300
    if step > 1:
        query = query.filter(DeviceReading.id % step == 0)
    readings = query.all()

    return {
        "device_id": device_id,
        "range": range,
        "readings": [DeviceReadingOut.model_validate(r) for r in readings],
        "count": len(readings),
    }


# ── Prediction ──────────────────────────────────────────────────────

@router.get("/devices/{device_id}/predict")
def device_predict(device_id: str, db: Session = Depends(get_db)):
    device = db.query(Device).filter_by(device_id=device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found")

    # Count how many days of data we have
    earliest = (
        db.query(func.min(DeviceReading.timestamp))
        .filter_by(device_id=device_id)
        .scalar()
    )

    if earliest is None:
        return DevicePredictionOut(
            device_id=device_id,
            model_status="collecting_data",
            data_days=0,
            message="No data yet. Predictions will be available after 3 days of data collection.",
        )

    data_days = (datetime.now(timezone.utc) - earliest.replace(tzinfo=timezone.utc)).total_seconds() / 86400

    if data_days < 3:
        return DevicePredictionOut(
            device_id=device_id,
            model_status="collecting_data",
            data_days=round(data_days, 1),
            message=f"Collecting data — prediction improves after 3 days. Currently have {data_days:.1f} days.",
        )

    # Use heuristic forecast based on recent indoor AQI
    latest = (
        db.query(DeviceReading)
        .filter_by(device_id=device_id)
        .order_by(desc(DeviceReading.timestamp))
        .first()
    )

    if latest is None:
        return DevicePredictionOut(
            device_id=device_id,
            model_status="collecting_data",
            data_days=round(data_days, 1),
        )

    # Generate heuristic forecast for indoor AQI
    import numpy as np
    now = datetime.now(timezone.utc)
    base_aqi = latest.computed_indoor_aqi or 50.0
    predictions = []
    for h in range(1, 25):
        ts = now + timedelta(hours=h)
        diurnal = 1.0 + 0.12 * np.sin((ts.hour - 8) / 24 * 2 * np.pi)
        pred_aqi = round(max(0.0, base_aqi * diurnal), 1)
        category, _ = get_aqi_category(pred_aqi)
        predictions.append({
            "forecast_timestamp": ts.isoformat(),
            "predicted_indoor_aqi": pred_aqi,
            "category": category,
        })

    return DevicePredictionOut(
        device_id=device_id,
        model_status="ready" if data_days >= 3 else "collecting_data",
        model_version="indoor-heuristic-v1",
        data_days=round(data_days, 1),
        predictions=predictions,
    )


# ── Device Report Generation ────────────────────────────────────────

@router.post("/devices/{device_id}/report", response_model=DeviceReportOut)
def create_device_report(
    device_id: str,
    payload: DeviceReportIn,
    db: Session = Depends(get_db),
):
    device = db.query(Device).filter_by(device_id=device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found")

    # Get latest reading for current snapshot
    reading = (
        db.query(DeviceReading)
        .filter_by(device_id=device_id)
        .order_by(desc(DeviceReading.timestamp))
        .first()
    )
    if reading is None:
        raise HTTPException(status_code=404, detail="No sensor data available to generate a report")

    # Build current snapshot
    aqi_result = calculate_indoor_aqi(
        co_ppm=reading.mq7_co_ppm, aqi_uba=reading.aqi_uba,
        tvoc=reading.tvoc, eco2=reading.eco2,
        voc_index=reading.voc_index, hcho=reading.hcho,
    )
    hs = calculate_indoor_health_score(
        indoor_aqi=aqi_result["indoor_aqi"], co_ppm=reading.mq7_co_ppm,
        voc_index=reading.voc_index, hcho=reading.hcho,
        tvoc=reading.tvoc, eco2=reading.eco2,
        temperature=reading.temperature, humidity=reading.humidity,
    )
    category, _ = get_aqi_category(aqi_result["indoor_aqi"])
    recs, _ = get_recommendations(category, indoor=True)
    parameters = _build_device_parameter_statuses(reading)

    # Prediction (heuristic)
    preds = []
    now = datetime.now(timezone.utc)
    base_aqi = reading.computed_indoor_aqi or 50.0
    import numpy as np
    for h in range(1, 25):
        ts = now + timedelta(hours=h)
        diurnal = 1.0 + 0.12 * np.sin((ts.hour - 8) / 24 * 2 * np.pi)
        pred_aqi = round(max(0.0, base_aqi * diurnal), 1)
        preds.append({"forecast_timestamp": ts.isoformat(), "predicted_aqi": pred_aqi})
    peak = max(preds, key=lambda p: p["predicted_aqi"]) if preds else {"predicted_aqi": None, "forecast_timestamp": None}

    # 30-day history
    since_30d = now - timedelta(days=30)
    history_rows = (
        db.query(DeviceReading.timestamp, DeviceReading.computed_indoor_aqi,
                 DeviceReading.mq7_co_ppm, DeviceReading.tvoc)
        .filter(DeviceReading.device_id == device_id, DeviceReading.timestamp >= since_30d)
        .order_by(DeviceReading.timestamp).all()
    )
    hist_df = pd.DataFrame(history_rows, columns=["timestamp", "aqi", "co", "tvoc"])
    daily_history = hist_df.set_index("timestamp").resample("1D").mean().dropna().reset_index() if not hist_df.empty else pd.DataFrame()

    context = {
        "place": device.name,
        "indoor": True,
        "data_source": "Live Device Sensor",
        "generated_at": now.isoformat(),
        "measured_at": reading.timestamp,
        "current_aqi": aqi_result["indoor_aqi"],
        "category": category,
        "health_score": hs["score"],
        "health_status": hs["status"],
        "parameters": parameters,
        "recommendations": recs,
        "predictions": preds,
        "predicted_peak_aqi": peak.get("predicted_aqi"),
        "predicted_peak_time": peak.get("forecast_timestamp"),
        "model_version": "indoor-heuristic-v1",
        "history": daily_history.to_dict("records") if not daily_history.empty else [],
    }

    fmt = payload.format if payload.format in ("pdf", "excel") else "pdf"
    if fmt == "excel":
        file_path = str(build_excel_report(context))
    else:
        file_path = str(build_pdf_report(context))

    record = ReportRequest(email=payload.email, format=fmt,
                           status="GENERATED", file_path=file_path)
    save_report(db, record)

    ok = email_report(payload.email, context, Path(file_path))
    record.status = "SENT" if ok else "GENERATED_NOT_EMAILED"
    db.commit()

    return DeviceReportOut(
        id=record.id, status=record.status,
        message=(
            f"Report generated as {fmt.upper()} and sent to {payload.email}."
            if ok else
            f"Report generated as {fmt.upper()}, but email delivery was not completed. Download it directly below."
        ),
    )


@router.get("/devices/{device_id}/report/{report_id}/download")
def download_device_report(device_id: str, report_id: int, db: Session = Depends(get_db)):
    return report_response(db, report_id)


# ── WebSocket ───────────────────────────────────────────────────────

@ws_router.websocket("/ws/devices/{device_id}")
async def device_websocket(websocket: WebSocket, device_id: str):
    await ws_manager.connect(device_id, websocket)
    try:
        while True:
            # Keep connection alive; client can send pings
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(device_id, websocket)
    except Exception:
        ws_manager.disconnect(device_id, websocket)
