"""
AQI Calculation Engine (Section 19).

Implements the US EPA breakpoint / piecewise-linear AQI methodology --
a documented, widely-used, publicly available standard -- applied to
PM2.5, PM10 and CO (the pollutants this project has reliable sensors for).
The overall AQI is the MAX of the individual pollutant sub-indices, per the
standard EPA approach.

This module intentionally does NOT read the ENS160's on-chip AQI value as
the project AQI (SRS Section 7.2 / 19): the ENS160 output is stored
separately as raw TVOC/eCO2 telemetry only.

The methodology is isolated in this single module and swappable: to change
to CPCB (Indian National AQI) or another standard, replace the breakpoint
tables below -- nothing else in the system needs to change.
"""
from dataclasses import dataclass

# (C_low, C_high, I_low, I_high) breakpoints per US EPA AQI technical spec.
PM25_BREAKPOINTS = [
    (0.0, 12.0, 0, 50), (12.1, 35.4, 51, 100), (35.5, 55.4, 101, 150),
    (55.5, 150.4, 151, 200), (150.5, 250.4, 201, 300), (250.5, 500.4, 301, 500),
]
PM10_BREAKPOINTS = [
    (0, 54, 0, 50), (55, 154, 51, 100), (155, 254, 101, 150),
    (255, 354, 151, 200), (355, 424, 201, 300), (425, 604, 301, 500),
]
# CO breakpoints in ppm (converted from the standard mg/m3-based table where needed)
CO_BREAKPOINTS = [
    (0.0, 4.4, 0, 50), (4.5, 9.4, 51, 100), (9.5, 12.4, 101, 150),
    (12.5, 15.4, 151, 200), (15.5, 30.4, 201, 300), (30.5, 50.4, 301, 500),
]


def _linear_aqi(value: float, breakpoints):
    if value is None:
        return None
    value = max(0.0, value)
    for c_lo, c_hi, i_lo, i_hi in breakpoints:
        if value <= c_hi:
            # Sensors report decimals, the tables step in whole units. A value
            # between two rows (TVOC 250.3 ppb) takes the start of the upper one.
            value = max(value, c_lo)
            return round(((i_hi - i_lo) / (c_hi - c_lo)) * (value - c_lo) + i_lo, 1)
    # above the top of the table -> clamp to hazardous ceiling
    return 500.0


@dataclass
class AQIResult:
    aqi: float
    dominant_pollutant: str
    sub_indices: dict


def calculate_aqi(pm25: float | None, pm10: float | None, co: float | None) -> AQIResult:
    """
    Compute overall AQI as the max sub-index across available pollutants.
    Any pollutant with a missing/None reading is simply excluded, so the
    engine degrades gracefully if a sensor is offline.
    """
    sub_indices = {}
    if pm25 is not None:
        sub_indices["PM2.5"] = _linear_aqi(pm25, PM25_BREAKPOINTS)
    if pm10 is not None:
        sub_indices["PM10"] = _linear_aqi(pm10, PM10_BREAKPOINTS)
    if co is not None:
        sub_indices["CO"] = _linear_aqi(co, CO_BREAKPOINTS)

    sub_indices = {k: v for k, v in sub_indices.items() if v is not None}
    if not sub_indices:
        return AQIResult(aqi=0.0, dominant_pollutant="N/A", sub_indices={})

    dominant = max(sub_indices, key=sub_indices.get)
    return AQIResult(aqi=sub_indices[dominant], dominant_pollutant=dominant, sub_indices=sub_indices)
