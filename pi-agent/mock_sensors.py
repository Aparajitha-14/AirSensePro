"""
AirSensePro Pi Agent — Mock Sensor Data Generator.

When MOCK_MODE=true, this module generates realistic fake sensor values with
the same output shape as the real sensors.py, so the full pipeline (agent →
backend → frontend) can be tested on a laptop without any hardware.

Values simulate a typical indoor environment with gentle random drift.
"""
import math
import random
import time
from datetime import datetime, timezone


class MockSensorState:
    """Maintains state across readings for smooth, realistic drift."""

    def __init__(self):
        self._base_temp = 24.0 + random.uniform(-2, 2)
        self._base_humidity = 55.0 + random.uniform(-10, 10)
        self._base_co = 0.6
        self._base_tvoc = 150.0
        self._step = 0

    def read_all_sensors(self) -> dict:
        """Generate a complete mock reading matching the real sensors output shape."""
        self._step += 1
        now = time.time()

        # Diurnal variation
        hour = datetime.now(timezone.utc).hour + datetime.now(timezone.utc).minute / 60
        diurnal = math.sin((hour - 6) / 24 * 2 * math.pi)

        # Temperature: 20-30°C with diurnal drift
        temp = self._base_temp + 3 * diurnal + random.gauss(0, 0.3)
        temp = round(max(15, min(40, temp)), 2)

        # Humidity: inversely correlated with temperature
        humidity = self._base_humidity - 2 * diurnal + random.gauss(0, 1.5)
        humidity = round(max(20, min(90, humidity)), 2)

        # Pressure: slow drift
        pressure = round(1013.25 + 3 * math.sin(now / 7200) + random.gauss(0, 0.5), 2)

        # ENS160
        tvoc = max(20, round(self._base_tvoc + 80 * abs(diurnal) + random.gauss(0, 20), 1))
        eco2 = max(400, round(450 + tvoc * 1.5 + random.gauss(0, 30), 1))
        aqi_uba = min(5, max(1, int(1 + tvoc / 200)))

        # SGP40 VOC Index
        voc_index = max(0, min(500, round(80 + tvoc * 0.5 + random.gauss(0, 10), 1)))

        # MQ sensors — realistic indoor ppm levels
        mq7_co = max(0.1, round(self._base_co + 0.3 * abs(diurnal) + random.gauss(0, 0.1), 3))
        mq135_ppm = max(0.5, round(10 + tvoc * 0.02 + random.gauss(0, 2), 3))
        mq2_smoke = max(0.1, round(2 + random.gauss(0, 0.5), 3))

        # HCHO (mg/m³) — typical indoor: 0.01 - 0.15 mg/m³
        hcho = max(0.005, round(0.03 + 0.02 * abs(diurnal) + random.gauss(0, 0.005), 4))

        # Simulate raw ADC voltages (what the ADS1115 would see after voltage divider)
        adc_a0 = round(random.uniform(0.3, 1.5), 5)
        adc_a1 = round(random.uniform(0.5, 2.0), 5)
        adc_a2 = round(random.uniform(0.2, 1.0), 5)
        adc_a3 = round(0.4 + hcho / 1.23 * (2.0 - 0.4) / 5.0, 5)  # reverse HCHO formula

        return {
            # BME280
            "temperature": temp,
            "humidity": humidity,
            "pressure": pressure,
            # ENS160
            "eco2": eco2,
            "tvoc": tvoc,
            "aqi_uba": aqi_uba,
            # SGP40
            "voc_index": voc_index,
            # MQ sensors (ppm estimates)
            "mq135_ppm": mq135_ppm,
            "mq7_co_ppm": mq7_co,
            "mq2_smoke_ppm": mq2_smoke,
            # HCHO
            "hcho": hcho,
            # Raw ADC voltages
            "adc_a0_raw": adc_a0,
            "adc_a1_raw": adc_a1,
            "adc_a2_raw": adc_a2,
            "adc_a3_raw": adc_a3,
            # Corrected sensor voltages
            "mq135_voltage": round(adc_a0 / 0.6667, 5),
            "mq7_voltage": round(adc_a1 / 0.6667, 5),
            "mq2_voltage": round(adc_a2 / 0.6667, 5),
            "hcho_voltage": round(adc_a3 / 0.6667, 5),
        }


# Singleton for the mock state
_mock_state = None


def read_all_sensors() -> dict:
    """Drop-in replacement for sensors.read_all_sensors() in mock mode."""
    global _mock_state
    if _mock_state is None:
        _mock_state = MockSensorState()
    return _mock_state.read_all_sensors()
