"""
Static reference/guideline values.

WHO_GUIDELINES mirrors the SRS "WHO Guideline Integration" table (Section 20):
pollutant, guideline value, unit, averaging period, source, document version,
effective date. These are used ONLY for health-oriented comparisons on the
dashboard (Section 23) -- they are a separate concept from the AQI category
breakpoints used by the AQI engine (Section 19/20).

Values below are the WHO Global Air Quality Guidelines, 2021 edition.
All values are configurable -- edit this table (or move it into the DB
`health_recommendations`-style config table) to change methodology without
touching engine code.
"""

WHO_GUIDELINES = {
    "pm25": {
        "value": 15.0, "unit": "µg/m³", "averaging_period": "24-hour",
        "source": "WHO Global Air Quality Guidelines", "document_version": "2021",
        "effective_date": "2021-09-22",
    },
    "pm10": {
        "value": 45.0, "unit": "µg/m³", "averaging_period": "24-hour",
        "source": "WHO Global Air Quality Guidelines", "document_version": "2021",
        "effective_date": "2021-09-22",
    },
    "co": {
        "value": 4.0, "unit": "mg/m³", "averaging_period": "24-hour",
        "source": "WHO Global Air Quality Guidelines", "document_version": "2021",
        "effective_date": "2021-09-22",
    },
    "tvoc": {
        "value": 500.0, "unit": "ppb", "averaging_period": "8-hour (project reference)",
        "source": "Project-configured indoor-air reference", "document_version": "1.0",
        "effective_date": "2024-01-01",
    },
    "eco2": {
        "value": 1000.0, "unit": "ppm", "averaging_period": "8-hour (project reference)",
        "source": "Project-configured indoor-air reference (ASHRAE-informed)",
        "document_version": "1.0", "effective_date": "2024-01-01",
    },
    "hcho": {
        "value": 0.1, "unit": "mg/m³", "averaging_period": "30-minute",
        "source": "WHO Indoor Air Quality Guidelines", "document_version": "2010",
        "effective_date": "2010-01-01",
    },
    "voc_index": {
        "value": 200.0, "unit": "index", "averaging_period": "instantaneous (project reference)",
        "source": "Sensirion VOC Index reference band", "document_version": "1.0",
        "effective_date": "2024-01-01",
    },
}

# AQI category bands (used for both the AQI engine's category labels and the
# color-coding shown on the dashboard). Matches the US EPA AQI scale, which
# the AQI engine below is built around by default.
AQI_CATEGORIES = [
    (0, 50, "Good", "#4ade80"),
    (51, 100, "Moderate", "#facc15"),
    (101, 150, "Unhealthy for Sensitive Groups", "#fb923c"),
    (151, 200, "Unhealthy", "#f87171"),
    (201, 300, "Very Unhealthy", "#c084fc"),
    (301, 500, "Hazardous", "#991b1b"),
]


def get_aqi_category(aqi: float):
    # Compare against upper bounds only: the bands are whole numbers, so a
    # forecast of 100.4 falls between them and used to come out as "Good".
    for _, high, label, color in AQI_CATEGORIES:
        if round(aqi) <= high:
            return label, color
    return "Hazardous", "#991b1b"


# The CO guideline is in mg/m³ but every CO reading in the system is in ppm.
CO_MG_M3_PER_PPM = 1.145


def readable(value: float) -> str:
    """699.665 -> "700", 26.759 -> "26.8", 0.0186 -> "0.019"."""
    digits = 0 if abs(value) >= 100 else 1 if abs(value) >= 10 else 3
    return f"{round(value, digits):g}"


def guideline_limit(parameter_key: str) -> float | None:
    """Guideline value in the same unit as the readings it is compared with."""
    guideline = WHO_GUIDELINES.get(parameter_key)
    if guideline is None:
        return None
    if parameter_key == "co":
        return round(guideline["value"] / CO_MG_M3_PER_PPM, 2)
    return guideline["value"]


def guideline_status(parameter_key: str, value: float | None):
    """Compare a live value against its configured guideline and classify it."""
    g = guideline_limit(parameter_key)
    if value is None or g is None:
        return "UNKNOWN", g
    ratio = value / g if g else 0
    if ratio <= 0.7:
        return "WITHIN_GUIDELINE", g
    elif ratio <= 1.0:
        return "NEAR_GUIDELINE", g
    elif ratio <= 2.0:
        return "ABOVE_GUIDELINE", g
    else:
        return "CRITICAL", g
