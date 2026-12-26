"""
Indoor AQI Calculation for Live Device readings.

Since the hardware station has NO PM2.5/PM10 sensor, the "Indoor AQI" is
computed purely from gas-phase sensors.  This is clearly labelled
"Indoor AQI (gas-based)" in the UI.

## Composite Indoor AQI Formula
────────────────────────────────
The indoor AQI is the MAXIMUM of these sub-indices:

1. **CO sub-index**: uses the standard US EPA breakpoints from aqi_engine.py
   applied to the MQ-7 CO reading (ppm).

2. **ENS160 AQI-UBA scaled**: the ENS160's on-chip AQI (1-5) is linearly
   mapped to a 0-500 AQI scale:
     1 → 25 (Good), 2 → 75 (Moderate), 3 → 125 (USG), 4 → 200 (Unhealthy), 5 → 400 (Hazardous)

3. **TVOC sub-index**: based on thresholds.py WHO_GUIDELINES["tvoc"] = 500 ppb.
     tvoc ≤ 250 ppb → 0-50 (Good)
     250–500        → 51-100 (Moderate)
     500–1000       → 101-200 (Unhealthy)
     1000–2000      → 201-300 (Very Unhealthy)
     >2000          → 301-500 (Hazardous)

4. **eCO2 sub-index**: based on thresholds.py WHO_GUIDELINES["eco2"] = 1000 ppm.
     eco2 ≤ 600  → 0-50
     600–1000    → 51-100
     1000–1500   → 101-150
     1500–2500   → 151-300
     >2500       → 301-500

5. **VOC Index sub-index** (Sensirion SGP40, 0-500 scale):
     voc_index ≤ 100 → 0-50
     100–200         → 51-100
     200–300         → 101-200
     300–400         → 201-300
     >400            → 301-500

6. **HCHO sub-index**: based on thresholds.py WHO_GUIDELINES["hcho"] = 0.1 mg/m³.
     hcho ≤ 0.03  → 0-50
     0.03–0.1     → 51-100
     0.1–0.3      → 101-200
     0.3–0.6      → 201-300
     >0.6         → 301-500

The overall Indoor AQI = max(all non-None sub-indices).
The dominant contributor is the sub-index that produced the max.
"""
from ..aqi_engine import _linear_aqi, CO_BREAKPOINTS


# ── Sub-index breakpoint tables ─────────────────────────────────────
# Format: (C_low, C_high, I_low, I_high)

TVOC_BREAKPOINTS = [
    (0, 250, 0, 50), (251, 500, 51, 100), (501, 1000, 101, 200),
    (1001, 2000, 201, 300), (2001, 5000, 301, 500),
]

ECO2_BREAKPOINTS = [
    (400, 600, 0, 50), (601, 1000, 51, 100), (1001, 1500, 101, 150),
    (1501, 2500, 151, 300), (2501, 5000, 301, 500),
]

VOC_INDEX_BREAKPOINTS = [
    (0, 100, 0, 50), (101, 200, 51, 100), (201, 300, 101, 200),
    (301, 400, 201, 300), (401, 500, 301, 500),
]

HCHO_BREAKPOINTS = [
    (0.0, 0.03, 0, 50), (0.031, 0.1, 51, 100), (0.101, 0.3, 101, 200),
    (0.301, 0.6, 201, 300), (0.601, 2.0, 301, 500),
]

# ENS160 AQI-UBA (1-5) mapped to AQI scale
ENS160_AQI_MAP = {1: 25, 2: 75, 3: 125, 4: 200, 5: 400}


def calculate_indoor_aqi(co_ppm=None, aqi_uba=None, tvoc=None,
                         eco2=None, voc_index=None, hcho=None):
    """
    Compute Indoor AQI (gas-based) from available sensor readings.

    Returns:
        dict with keys: indoor_aqi, dominant, sub_indices, label
    """
    sub_indices = {}

    # 1. CO (EPA breakpoints, same as aqi_engine.py)
    co_idx = _linear_aqi(co_ppm, CO_BREAKPOINTS)
    if co_idx is not None:
        sub_indices["CO"] = co_idx

    # 2. ENS160 AQI-UBA
    if aqi_uba is not None and aqi_uba in ENS160_AQI_MAP:
        sub_indices["ENS160 AQI-UBA"] = ENS160_AQI_MAP[aqi_uba]

    # 3. TVOC
    tvoc_idx = _linear_aqi(tvoc, TVOC_BREAKPOINTS)
    if tvoc_idx is not None:
        sub_indices["TVOC"] = tvoc_idx

    # 4. eCO2
    eco2_idx = _linear_aqi(eco2, ECO2_BREAKPOINTS)
    if eco2_idx is not None:
        sub_indices["eCO2"] = eco2_idx

    # 5. VOC Index
    voc_idx = _linear_aqi(voc_index, VOC_INDEX_BREAKPOINTS)
    if voc_idx is not None:
        sub_indices["VOC Index"] = voc_idx

    # 6. HCHO
    hcho_idx = _linear_aqi(hcho, HCHO_BREAKPOINTS)
    if hcho_idx is not None:
        sub_indices["HCHO"] = hcho_idx

    if not sub_indices:
        return {
            "indoor_aqi": 0.0,
            "dominant": "N/A",
            "sub_indices": {},
            "label": "Indoor AQI (gas-based)",
        }

    dominant = max(sub_indices, key=sub_indices.get)
    return {
        "indoor_aqi": round(sub_indices[dominant], 1),
        "dominant": dominant,
        "sub_indices": {k: round(v, 1) for k, v in sub_indices.items()},
        "label": "Indoor AQI (gas-based)",
    }


def calculate_indoor_health_score(indoor_aqi, co_ppm, voc_index, hcho,
                                  tvoc, eco2, temperature, humidity):
    """
    Health score for Indoor / Live Device readings.
    Same 0-100 scale as health_engine.py but with PM weights redistributed
    to gas sensors (since there is no PM sensor).

    Weights (sum = 1.0):
      AQI:              0.35
      CO:               0.15
      VOC (SGP40):      0.15
      TVOC (ENS160):    0.10
      eCO2:             0.10
      HCHO:             0.10
      Thermal comfort:  0.05
    """
    from ..health_engine import _score_from_ratio, _thermal_comfort_score
    from ..thresholds import WHO_GUIDELINES

    aqi_score = max(0.0, 100.0 - (indoor_aqi or 0) / 5.0)
    co_score = _score_from_ratio(
        co_ppm, WHO_GUIDELINES["co"]["value"] / 1.145 if co_ppm is not None else None
    )
    voc_score = _score_from_ratio(voc_index, WHO_GUIDELINES["voc_index"]["value"])
    tvoc_score = _score_from_ratio(tvoc, WHO_GUIDELINES["tvoc"]["value"])
    eco2_score = _score_from_ratio(eco2, WHO_GUIDELINES["eco2"]["value"])
    hcho_score = _score_from_ratio(hcho, WHO_GUIDELINES["hcho"]["value"])
    thermal_score = _thermal_comfort_score(temperature, humidity)

    weights = {
        "aqi": 0.35, "co": 0.15, "voc": 0.15, "tvoc": 0.10,
        "eco2": 0.10, "hcho": 0.10, "thermal_comfort": 0.05,
    }
    components = {
        "aqi": aqi_score, "co": co_score, "voc": voc_score,
        "tvoc": tvoc_score, "eco2": eco2_score, "hcho": hcho_score,
        "thermal_comfort": thermal_score,
    }

    total = sum(components[k] * weights[k] for k in weights)
    total = round(max(0.0, min(100.0, total)), 1)

    if total >= 80:
        status = "Excellent"
    elif total >= 60:
        status = "Moderate"
    elif total >= 40:
        status = "Poor"
    else:
        status = "Critical"

    return {"score": total, "status": status, "components": components}
