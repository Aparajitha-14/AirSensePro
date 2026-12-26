"""
Sensor Status (Section 48.4, 55). GET /api/sensors
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import SensorStatus
from ..schemas import SensorStatusOut

router = APIRouter(prefix="/api", tags=["sensors"])


@router.get("/sensors", response_model=list[SensorStatusOut])
def sensor_status(db: Session = Depends(get_db)):
    return db.query(SensorStatus).all()
