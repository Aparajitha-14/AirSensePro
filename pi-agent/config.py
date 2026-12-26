"""
AirSensePro Pi Agent — Configuration.

Reads settings from environment variables or a .env file in the same directory.
All MQ sensor calibration constants and voltage divider ratios live here so they
are easy to tune without touching sensor code.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the pi-agent directory
load_dotenv(Path(__file__).parent / ".env")


def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default)


def _float(key: str, default: float = 0.0) -> float:
    return float(os.getenv(key, str(default)))


def _int(key: str, default: int = 0) -> int:
    return int(os.getenv(key, str(default)))


def _bool(key: str, default: bool = False) -> bool:
    return os.getenv(key, str(default)).lower() in ("true", "1", "yes")


# ── Backend connection ──────────────────────────────────────────────
API_BASE_URL = _env("API_BASE_URL", "http://localhost:8000")
DEVICE_ID = _env("DEVICE_ID", "pi-sensor-01")
DEVICE_API_KEY = _env("DEVICE_API_KEY", "changeme")

# ── Sampling ────────────────────────────────────────────────────────
SAMPLE_INTERVAL_SEC = _int("SAMPLE_INTERVAL_SEC", 5)

# ── Mock mode (run on laptop without hardware) ──────────────────────
MOCK_MODE = _bool("MOCK_MODE", False)

# ── MQ sensor calibration ──────────────────────────────────────────
# R0 values determined by calibrate.py in clean air.  These are defaults;
# calibrate.py writes measured values to calibration.json which overrides.
MQ135_R0 = _float("MQ135_R0", 76.63)   # kΩ — typical clean-air R0
MQ7_R0 = _float("MQ7_R0", 27.0)       # kΩ
MQ2_R0 = _float("MQ2_R0", 9.83)       # kΩ

# Load resistor on each MQ sensor board (RL in kΩ).
# Most blue MQ breakout boards ship with a 1 kΩ load resistor.
MQ_RL = _float("MQ_RL", 1.0)  # kΩ

# ── Voltage divider ────────────────────────────────────────────────
# Each MQ / HCHO analog output passes through a resistive voltage divider
# (e.g. 10 kΩ top / 20 kΩ bottom) before reaching the ADS1115 so the ADC
# input never exceeds its VDD (3.3 V).  The ratio is:
#   V_adc = V_sensor * R_bottom / (R_top + R_bottom)
# To recover the real sensor voltage:
#   V_sensor = V_adc / VOLTAGE_DIVIDER_RATIO
VOLTAGE_DIVIDER_RATIO = _float("VOLTAGE_DIVIDER_RATIO", 0.6667)  # 20k/(10k+20k)

# ── ADS1115 channel mapping ────────────────────────────────────────
ADS_MQ135_CHANNEL = _int("ADS_MQ135_CHANNEL", 0)  # A0
ADS_MQ7_CHANNEL = _int("ADS_MQ7_CHANNEL", 1)      # A1
ADS_MQ2_CHANNEL = _int("ADS_MQ2_CHANNEL", 2)      # A2
ADS_HCHO_CHANNEL = _int("ADS_HCHO_CHANNEL", 3)     # A3

# ── Logging ─────────────────────────────────────────────────────────
LOG_FILE = _env("LOG_FILE", "AirSensePro-agent.log")
LOG_LEVEL = _env("LOG_LEVEL", "INFO")

# ── Local buffer (SQLite) for offline resilience ────────────────────
BUFFER_DB_PATH = _env("BUFFER_DB_PATH", str(Path(__file__).parent / "buffer.db"))
BUFFER_FLUSH_BATCH = _int("BUFFER_FLUSH_BATCH", 50)
