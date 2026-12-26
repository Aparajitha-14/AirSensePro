"""
Report Generation System + Email Delivery (Sections 39-41).
POST /api/report  -- generate + email a report
GET  /api/report/{id}/download -- fetch the generated file
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
import pandas as pd

from ..database import get_db
from ..models import Location, SensorReading, ReportFile, ReportRequest
from ..schemas import ReportRequestIn, ReportRequestOut
from ..aggregator import build_current_snapshot
from .current import _get_location
from ..recommendation_engine import get_recommendations
from ..ml.predict import generate_predictions
from ..ml.features import LAGS, POLLUTION_COLS, ENV_COLS
from ..services.report_service import build_pdf_report, build_excel_report
from ..services.email_service import email_report

router = APIRouter(prefix="/api", tags=["reports"])


def save_report(db: Session, record: ReportRequest) -> None:
    """Stores a new report request together with its file."""
    db.add(record)
    db.flush()  # gives the record its id
    db.add(ReportFile(report_id=record.id, content=Path(record.file_path).read_bytes()))
    db.commit()
    db.refresh(record)


def report_response(db: Session, report_id: int) -> Response:
    record = db.get(ReportRequest, report_id)
    if not record or not record.file_path:
        raise HTTPException(status_code=404, detail="Report not found")
    stored = db.get(ReportFile, report_id)
    path = Path(record.file_path)
    if stored:
        content = stored.content
    elif path.exists():  # made before reports were kept in the database
        content = path.read_bytes()
    else:
        raise HTTPException(status_code=404, detail="Report not found")
    media_type = "application/pdf" if record.format == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(content, media_type=media_type,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(path.name)}"})


def _generate_report_file(db: Session, loc: Location, fmt: str) -> tuple[Path, dict]:
    snap = build_current_snapshot(db, loc)
    if snap is None:
        raise HTTPException(status_code=404, detail="No sensor data available to generate a report")

    recs, _ = get_recommendations(snap["category"])

    since = datetime.now(timezone.utc) - timedelta(hours=30)
    rows = (
        db.query(SensorReading)
        .filter(SensorReading.location_id == loc.id, SensorReading.timestamp >= since)
        .order_by(SensorReading.timestamp).all()
    )
    data = [{"timestamp": r.timestamp, "computed_aqi": r.computed_aqi, "pm25": r.pm25,
             **{c: getattr(r, c) for c in POLLUTION_COLS + ENV_COLS}} for r in rows]
    preds, version = [], "n/a"
    peak = {"predicted_aqi": None, "forecast_timestamp": None}
    if data:
        df = pd.DataFrame(data).set_index("timestamp")
        hourly = df.resample("1h").mean().dropna(subset=["computed_aqi"])
        if not hourly.empty:
            latest_row = hourly.iloc[-1].to_dict()
            lag_history = {}
            for lag in LAGS:
                if len(hourly) > lag:
                    lag_history[f"aqi_lag_{lag}"] = hourly["computed_aqi"].iloc[-1 - lag]
                    lag_history[f"pm25_lag_{lag}"] = hourly["pm25"].iloc[-1 - lag]
            preds, version = generate_predictions(latest_row, lag_history)
            peak = max(preds, key=lambda p: p["predicted_aqi"])

    since_30d = datetime.now(timezone.utc) - timedelta(days=30)
    history_rows = (
        db.query(SensorReading.timestamp, SensorReading.computed_aqi, SensorReading.pm25, SensorReading.pm10)
        .filter(SensorReading.location_id == loc.id, SensorReading.timestamp >= since_30d)
        .order_by(SensorReading.timestamp).all()
    )
    hist_df = pd.DataFrame(history_rows, columns=["timestamp", "aqi", "pm25", "pm10"])
    daily_history = hist_df.set_index("timestamp").resample("1D").mean().dropna().reset_index() if not hist_df.empty else pd.DataFrame()

    context = {
        "place": loc.location_name, "indoor": False,
        "data_source": "Local Sensor" if loc.sensor_available else "External API",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "measured_at": snap["last_updated"],
        "current_aqi": snap["current_aqi"], "category": snap["category"],
        "health_score": snap["health_score"], "health_status": snap["health_status"],
        "parameters": snap["parameters"], "recommendations": recs,
        "predictions": preds, "predicted_peak_aqi": peak.get("predicted_aqi"),
        "predicted_peak_time": peak.get("forecast_timestamp"), "model_version": version,
        "history": daily_history.to_dict("records") if not daily_history.empty else [],
    }

    if fmt == "excel":
        path = build_excel_report(context)
    else:
        path = build_pdf_report(context)
    return path, context


@router.post("/report", response_model=ReportRequestOut)
def create_report(payload: ReportRequestIn, db: Session = Depends(get_db)):
    loc = _get_location(db, payload.location_name)
    fmt = payload.format if payload.format in ("pdf", "excel") else "pdf"

    file_path, context = _generate_report_file(db, loc, fmt)

    record = ReportRequest(email=payload.email, location_id=loc.id, format=fmt,
                            status="GENERATED", file_path=str(file_path))
    save_report(db, record)

    ok = email_report(payload.email, context, file_path)
    record.status = "SENT" if ok else "GENERATED_NOT_EMAILED"
    db.commit()

    return ReportRequestOut(
        id=record.id, status=record.status,
        message=(
            f"Report generated as {fmt.upper()} and sent to {payload.email}."
            if ok else
            f"Report generated as {fmt.upper()}, but email delivery was not completed. "
            f"Configure Gmail SMTP in backend/.env and try again. Download it directly below."
        ),
    )


@router.get("/report/{report_id}/download")
def download_report(report_id: int, db: Session = Depends(get_db)):
    return report_response(db, report_id)
