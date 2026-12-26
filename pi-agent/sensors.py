"""
AirSensePro Pi Agent — Hardware Sensor Drivers.

One function per sensor, each wrapped in try/except so a single sensor
failure never crashes the agent.  Returns None for any field it cannot read.

Required CircuitPython libraries (installed via pip):
  adafruit-blinka, adafruit-circuitpython-bme280,
  adafruit-circuitpython-ens160, adafruit-circuitpython-sgp40,
  adafruit-circuitpython-ads1x15
"""
import logging

logger = logging.getLogger("AirSensePro.sensors")

# ── Lazy hardware imports (fail gracefully on laptops) ──────────────
_board = None
_busio = None
_i2c = None


def _get_i2c():
    """Return a shared I2C bus object, created once."""
    global _board, _busio, _i2c
    if _i2c is None:
        import board
        import busio
        _board = board
        _busio = busio
        _i2c = busio.I2C(board.SCL, board.SDA)
    return _i2c


# ── BME280 — Temperature, Humidity, Pressure ────────────────────────

def read_bme280() -> dict:
    """Returns {"temperature": °C, "humidity": %RH, "pressure": hPa} or Nones."""
    try:
        from adafruit_bme280 import basic as adafruit_bme280
        i2c = _get_i2c()
        sensor = adafruit_bme280.Adafruit_BME280_I2C(i2c, address=0x76)
        return {
            "temperature": round(sensor.temperature, 2),
            "humidity": round(sensor.relative_humidity, 2),
            "pressure": round(sensor.pressure, 2),
        }
    except Exception as e:
        logger.warning(f"BME280 read failed: {e}")
        return {"temperature": None, "humidity": None, "pressure": None}


# ── ENS160 — eCO2, TVOC, AQI-UBA ───────────────────────────────────

def read_ens160(temperature: float = None, humidity: float = None) -> dict:
    """
    Returns {"eco2": ppm, "tvoc": ppb, "aqi_uba": 1-5} or Nones.
    Pass BME280 temperature/humidity for on-chip compensation.
    """
    try:
        from adafruit_ens160 import ENS160
        i2c = _get_i2c()
        sensor = ENS160(i2c, address=0x53)
        # Apply temperature/humidity compensation if available
        if temperature is not None:
            sensor.temperature_compensation = temperature
        if humidity is not None:
            sensor.humidity_compensation = humidity
        return {
            "eco2": sensor.eCO2,
            "tvoc": sensor.TVOC,
            "aqi_uba": sensor.AQI,
        }
    except Exception as e:
        logger.warning(f"ENS160 read failed: {e}")
        return {"eco2": None, "tvoc": None, "aqi_uba": None}


# ── SGP40 — VOC Index (Sensirion) ──────────────────────────────────

def read_sgp40(temperature: float = None, humidity: float = None) -> dict:
    """
    Returns {"voc_index": 0-500} or None.
    Pass BME280 temperature/humidity for accurate compensation.
    """
    try:
        from adafruit_sgp40 import SGP40
        i2c = _get_i2c()
        sensor = SGP40(i2c)
        if temperature is not None and humidity is not None:
            voc_index = sensor.measure_index(temperature=temperature, relative_humidity=humidity)
        else:
            voc_index = sensor.measure_index()
        return {"voc_index": voc_index}
    except Exception as e:
        logger.warning(f"SGP40 read failed: {e}")
        return {"voc_index": None}


# ── ADS1115 — 4-channel 16-bit ADC for analog sensors ──────────────

def read_ads1115_voltages() -> dict:
    """
    Read raw voltages from all 4 ADS1115 channels.
    Returns {"a0_voltage": V, "a1_voltage": V, "a2_voltage": V, "a3_voltage": V}.
    Uses GAIN_ONE (±4.096 V full scale).
    """
    try:
        import adafruit_ads1x15.ads1115 as ADS
        from adafruit_ads1x15.analog_in import AnalogIn
        i2c = _get_i2c()
        ads = ADS.ADS1115(i2c, address=0x48, gain=1)  # GAIN_ONE = ±4.096V
        channels = {}
        for ch_idx in range(4):
            try:
                chan = AnalogIn(ads, ch_idx)
                channels[f"a{ch_idx}_voltage"] = round(chan.voltage, 5)
            except Exception as e:
                logger.warning(f"ADS1115 channel A{ch_idx} failed: {e}")
                channels[f"a{ch_idx}_voltage"] = None
        return channels
    except Exception as e:
        logger.warning(f"ADS1115 init failed: {e}")
        return {f"a{i}_voltage": None for i in range(4)}


def read_all_sensors() -> dict:
    """
    Read every sensor and return a flat dict with all fields.
    Any sensor that fails returns None for its fields — the rest keep working.
    """
    from . import config

    # BME280 first (needed for compensation)
    bme = read_bme280()

    # Pass BME280 readings to ENS160 and SGP40 for compensation
    ens = read_ens160(temperature=bme["temperature"], humidity=bme["humidity"])
    sgp = read_sgp40(temperature=bme["temperature"], humidity=bme["humidity"])

    # ADS1115 raw voltages
    adc = read_ads1115_voltages()

    # Correct ADC voltages for voltage divider to get real sensor voltages
    ratio = config.VOLTAGE_DIVIDER_RATIO
    corrected = {}
    for key in ["a0_voltage", "a1_voltage", "a2_voltage", "a3_voltage"]:
        raw = adc[key]
        corrected[key] = round(raw / ratio, 5) if raw is not None and ratio > 0 else None

    # MQ / HCHO processing (done in mq.py)
    from .mq import compute_mq_values, compute_hcho

    mq_vals = compute_mq_values(
        mq135_voltage=corrected.get("a0_voltage"),
        mq7_voltage=corrected.get("a1_voltage"),
        mq2_voltage=corrected.get("a2_voltage"),
    )
    hcho_val = compute_hcho(corrected.get("a3_voltage"))

    return {
        # BME280
        "temperature": bme["temperature"],
        "humidity": bme["humidity"],
        "pressure": bme["pressure"],
        # ENS160
        "eco2": ens["eco2"],
        "tvoc": ens["tvoc"],
        "aqi_uba": ens["aqi_uba"],
        # SGP40
        "voc_index": sgp["voc_index"],
        # MQ sensors (ppm estimates)
        "mq135_ppm": mq_vals["mq135_ppm"],
        "mq7_co_ppm": mq_vals["mq7_co_ppm"],
        "mq2_smoke_ppm": mq_vals["mq2_smoke_ppm"],
        # HCHO
        "hcho": hcho_val,
        # Raw ADC voltages (for debugging)
        "adc_a0_raw": adc["a0_voltage"],
        "adc_a1_raw": adc["a1_voltage"],
        "adc_a2_raw": adc["a2_voltage"],
        "adc_a3_raw": adc["a3_voltage"],
        # Corrected sensor voltages (after voltage divider correction)
        "mq135_voltage": corrected.get("a0_voltage"),
        "mq7_voltage": corrected.get("a1_voltage"),
        "mq2_voltage": corrected.get("a2_voltage"),
        "hcho_voltage": corrected.get("a3_voltage"),
    }
