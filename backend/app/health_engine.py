"""
Health Score Engine (Section 24).

Produces a project-defined 0-100 environmental Health Score. This is
explicitly NOT a medical/clinical score -- it is a weighted composite of
AQI and pollutant/environmental readings, documented and configurable here.
"""
from dataclasses import dataclass

# Weights sum to 1.0. Documented and tunable in one place.
WEIGHTS = {
    "aqi": 0.45,
    "pm25": 0.15,
    "pm10": 0.10,
    "co": 0.10,
    "voc": 0.10,
    "hcho": 0.05,
    "thermal_comfort": 0.05,  # derived from temperature + humidity
}


def _score_from_ratio(value, guideline, invert=True):
    """0-100 sub-score: 100 at/under guideline, decaying to 0 at 3x guideline."""
    if value is None or guideline in (None, 0):
        return 100.0
    ratio = value / guideline
    score = max(0.0, 100.0 - (ratio - 1.0) * 50.0) if ratio > 1 else 100.0
    return round(min(100.0, score), 1)


def _thermal_comfort_score(temperature, humidity):
    if temperature is None or humidity is None:
        return 100.0
    temp_penalty = min(40, abs(temperature - 23) * 3)
    hum_penalty = min(30, max(0, humidity - 60) * 1.0 + max(0, 30 - humidity) * 0.5)
    return round(max(0.0, 100.0 - temp_penalty - hum_penalty), 1)


@dataclass
class HealthScoreResult:
    score: float
    status: str
    components: dict


def calculate_health_score(aqi, pm25, pm10, co, voc_index, hcho, temperature, humidity) -> HealthScoreResult:
    from .thresholds import WHO_GUIDELINES

    aqi_score = max(0.0, 100.0 - (aqi or 0) / 5.0)  # AQI 0->100, AQI 500->0
    pm25_score = _score_from_ratio(pm25, WHO_GUIDELINES["pm25"]["value"])
    pm10_score = _score_from_ratio(pm10, WHO_GUIDELINES["pm10"]["value"])
    co_score = _score_from_ratio(co, WHO_GUIDELINES["co"]["value"] / 1.145 if co is not None else None)  # rough mg/m3->ppm
    voc_score = _score_from_ratio(voc_index, WHO_GUIDELINES["voc_index"]["value"])
    hcho_score = _score_from_ratio(hcho, WHO_GUIDELINES["hcho"]["value"])
    thermal_score = _thermal_comfort_score(temperature, humidity)

    components = {
        "aqi": aqi_score, "pm25": pm25_score, "pm10": pm10_score,
        "co": co_score, "voc": voc_score, "hcho": hcho_score,
        "thermal_comfort": thermal_score,
    }

    total = sum(components[k] * WEIGHTS[k] for k in WEIGHTS)
    total = round(max(0.0, min(100.0, total)), 1)

    if total >= 80:
        status = "Excellent"
    elif total >= 60:
        status = "Moderate"
    elif total >= 40:
        status = "Poor"
    else:
        status = "Critical"

    return HealthScoreResult(score=total, status=status, components=components)
