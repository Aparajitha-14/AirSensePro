"""
AirSensePro Pi Agent — MQ Gas Sensor Math.

Converts raw analog voltages from MQ-135, MQ-7, MQ-2 (and DFRobot HCHO) into
estimated ppm concentrations using the standard Rs/R0 ratio method.

## How MQ sensors work
Each MQ sensor has a tin-dioxide (SnO2) heating element whose resistance (Rs)
drops in the presence of target gases.  The sensor is wired in a voltage divider
with a load resistor (RL, typically 1 kΩ on blue breakout boards):

    V_sensor = VCC × RL / (Rs + RL)

Solving for Rs:
    Rs = RL × (VCC / V_sensor − 1)

The datasheet provides log-log curves of Rs/R0 vs ppm for each target gas, where
R0 is the sensor resistance measured in clean air.  We approximate each curve as
a straight line in log-log space:

    log10(Rs/R0) = m × log10(ppm) + b
    ppm = 10 ^ ((log10(Rs/R0) − b) / m)

## Constants
The slope (m) and intercept (b) below are read from the respective datasheets'
sensitivity-characteristic graphs.  They are approximate — MQ sensors are NOT
precision instruments; values are indicative and best used for trend detection.
"""
import math
import json
import logging
from pathlib import Path

logger = logging.getLogger("AirSensePro.mq")

# Sensor supply voltage (MQ heaters run on 5 V)
VCC = 5.0

# ── Datasheet log-log curve coefficients ────────────────────────────
# Format: (slope_m, intercept_b, gas_name)
# These approximate the "Rs/R0 vs ppm" curves from each sensor's datasheet.

# MQ-135: sensitive to NH3, benzene, alcohol, smoke.
# Curve for "Air Quality" / CO2-equivalent (general purpose).
# From MQ-135 datasheet graph: ~(−0.42, 0.73) for the CO2/air-quality curve.
MQ135_CURVE = {"m": -0.42, "b": 0.73, "gas": "air_quality"}

# MQ-7: sensitive to CO.
# From MQ-7 datasheet graph: ~(−0.77, 0.68) for the CO curve.
MQ7_CURVE = {"m": -0.77, "b": 0.68, "gas": "CO"}

# MQ-2: sensitive to smoke, LPG, butane, propane, methane, alcohol, hydrogen.
# From MQ-2 datasheet graph: ~(−0.47, 0.58) for the smoke/LPG curve.
MQ2_CURVE = {"m": -0.47, "b": 0.58, "gas": "smoke"}

# ── Clean-air Rs/R0 ratios (from datasheets) ───────────────────────
# Used during calibration: R0 = Rs_clean / CLEAN_AIR_RATIO
MQ135_CLEAN_AIR_RATIO = 3.6
MQ7_CLEAN_AIR_RATIO = 27.0
MQ2_CLEAN_AIR_RATIO = 9.8

# ── HCHO (DFRobot Fermion MEMS) ────────────────────────────────────
# Linear analog output: 0.4 V = 0 ppm, 2.0 V = 5 ppm (from DFRobot docs).
HCHO_V_MIN = 0.4   # volts at 0 ppm
HCHO_V_MAX = 2.0    # volts at 5 ppm
HCHO_PPM_MAX = 5.0


def _load_calibration() -> dict:
    """Load R0 values from calibration.json if it exists."""
    cal_path = Path(__file__).parent / "calibration.json"
    if cal_path.exists():
        try:
            with open(cal_path) as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to load calibration.json: {e}")
    return {}


def _get_r0_values() -> tuple:
    """Return (mq135_r0, mq7_r0, mq2_r0) from calibration file or config defaults."""
    from . import config
    cal = _load_calibration()
    return (
        cal.get("mq135_r0", config.MQ135_R0),
        cal.get("mq7_r0", config.MQ7_R0),
        cal.get("mq2_r0", config.MQ2_R0),
    )


def voltage_to_rs(voltage: float, rl: float = None) -> float | None:
    """
    Convert sensor output voltage to sensor resistance Rs.
    Rs = RL × (VCC / V_sensor − 1)

    Args:
        voltage: corrected sensor output voltage (after voltage divider correction)
        rl: load resistor in kΩ (defaults to config.MQ_RL)
    Returns:
        Rs in kΩ, or None if voltage is invalid
    """
    if voltage is None or voltage <= 0 or voltage >= VCC:
        return None
    if rl is None:
        from . import config
        rl = config.MQ_RL
    return rl * (VCC / voltage - 1.0)


def rs_r0_to_ppm(rs_r0_ratio: float, curve: dict) -> float | None:
    """
    Convert Rs/R0 ratio to ppm using the log-log linear approximation.
    ppm = 10 ^ ((log10(Rs/R0) − b) / m)
    """
    if rs_r0_ratio is None or rs_r0_ratio <= 0:
        return None
    m, b = curve["m"], curve["b"]
    if m == 0:
        return None
    try:
        ppm = math.pow(10, (math.log10(rs_r0_ratio) - b) / m)
        return round(max(0.0, ppm), 3)
    except (ValueError, OverflowError):
        return None


def compute_mq_values(mq135_voltage: float = None,
                      mq7_voltage: float = None,
                      mq2_voltage: float = None) -> dict:
    """
    Compute ppm estimates for MQ-135, MQ-7, MQ-2 from corrected sensor voltages.

    Returns:
        {"mq135_ppm": float|None, "mq7_co_ppm": float|None, "mq2_smoke_ppm": float|None}
    """
    mq135_r0, mq7_r0, mq2_r0 = _get_r0_values()

    result = {}
    for label, voltage, r0, curve in [
        ("mq135_ppm", mq135_voltage, mq135_r0, MQ135_CURVE),
        ("mq7_co_ppm", mq7_voltage, mq7_r0, MQ7_CURVE),
        ("mq2_smoke_ppm", mq2_voltage, mq2_r0, MQ2_CURVE),
    ]:
        rs = voltage_to_rs(voltage)
        if rs is not None and r0 > 0:
            ratio = rs / r0
            result[label] = rs_r0_to_ppm(ratio, curve)
        else:
            result[label] = None

    return result


def compute_hcho(voltage: float) -> float | None:
    """
    Convert DFRobot Fermion MEMS HCHO sensor voltage to mg/m³.
    Linear output: 0.4 V = 0 ppm, 2.0 V = 5 ppm.
    Conversion: HCHO 1 ppm ≈ 1.23 mg/m³ at 25°C.
    """
    if voltage is None or voltage < HCHO_V_MIN:
        return None
    ppm = (voltage - HCHO_V_MIN) / (HCHO_V_MAX - HCHO_V_MIN) * HCHO_PPM_MAX
    ppm = max(0.0, min(HCHO_PPM_MAX, ppm))
    mg_m3 = ppm * 1.23  # HCHO molecular weight conversion at ~25°C
    return round(mg_m3, 4)
