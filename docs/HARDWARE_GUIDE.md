# AirSensePro Hardware Wiring Guide

Complete wiring reference for the Raspberry Pi air quality sensor station.

## Components

| Component | Measures | Interface | I2C Address |
|---|---|---|---|
| BME280 (GY-BME280) | Temperature, humidity, pressure | I2C | 0x76 or 0x77 |
| ENS160 | eCO2, TVOC, AQI-UBA (1-5) | I2C | 0x52 or 0x53 |
| SGP40 (7Semi breakout) | VOC Index (0-500) | I2C | 0x59 |
| ADS1115 (16-bit ADC) | Reads analog sensors (4 channels) | I2C | 0x48 |
| MQ-135 | Air quality / NH3, benzene, smoke | Analog → ADS1115 A0 | — |
| MQ-7 | CO | Analog → ADS1115 A1 | — |
| MQ-2 | Smoke, LPG, butane, H2 | Analog → ADS1115 A2 | — |
| DFRobot Fermion MEMS HCHO | Formaldehyde | Analog → ADS1115 A3 | — |

## Raspberry Pi Pin Reference

```
             3V3  (1) (2)  5V
   GPIO2/SDA (3) (4)  5V
   GPIO3/SCL (5) (6)  GND
       GPIO4 (7) (8)  GPIO14
         GND (9) (10) GPIO15
            ...
```

Only pins 1-6 are used for this project.

## Wiring Table: I2C Sensors → Raspberry Pi

All I2C sensors share the same bus (SDA + SCL lines).

| Sensor Pin | → Pi Pin | Wire |
|---|---|---|
| BME280 VIN | Pin 1 (3.3V) | Red |
| BME280 GND | Pin 6 (GND) | Black |
| BME280 SDA | Pin 3 (GPIO2 / SDA) | Blue |
| BME280 SCL | Pin 5 (GPIO3 / SCL) | Yellow |
| ENS160 VIN | Pin 1 (3.3V) | Red |
| ENS160 GND | Pin 6 (GND) | Black |
| ENS160 SDA | Pin 3 (GPIO2 / SDA) | Blue |
| ENS160 SCL | Pin 5 (GPIO3 / SCL) | Yellow |
| SGP40 VIN | Pin 1 (3.3V) | Red |
| SGP40 GND | Pin 6 (GND) | Black |
| SGP40 SDA | Pin 3 (GPIO2 / SDA) | Blue |
| SGP40 SCL | Pin 5 (GPIO3 / SCL) | Yellow |
| ADS1115 VDD | Pin 1 (3.3V) | Red |
| ADS1115 GND | Pin 6 (GND) | Black |
| ADS1115 SDA | Pin 3 (GPIO2 / SDA) | Blue |
| ADS1115 SCL | Pin 5 (GPIO3 / SCL) | Yellow |

## Wiring Table: MQ Sensors + HCHO → ADS1115

MQ sensors need **5V for the heater** but their analog output must go
through a **voltage divider** before reaching the ADS1115 (which runs at
3.3V). Without the divider, the sensor output can exceed the ADC's VDD
and damage it.

### Voltage Divider Circuit (per MQ / HCHO sensor)

```
Sensor AOUT ──── R_top (10kΩ) ───┬─── ADS1115 input (A0-A3)
                                  │
                            R_bottom (20kΩ)
                                  │
                                 GND
```

Division ratio: `V_adc = V_sensor × 20k / (10k + 20k) = V_sensor × 0.6667`

This keeps the ADC input below 3.3V even when the sensor outputs 5V.

### MQ Sensor Power & Signal Wiring

| Sensor Pin | → Connection | Notes |
|---|---|---|
| **MQ-135** | | |
| MQ-135 VCC | Pin 2 (5V) | Heater needs 5V |
| MQ-135 GND | Pin 6 (GND) | |
| MQ-135 AOUT | → 10kΩ R_top → ADS1115 A0 | Via voltage divider |
| **MQ-7** | | |
| MQ-7 VCC | Pin 2 (5V) | Heater needs 5V |
| MQ-7 GND | Pin 6 (GND) | |
| MQ-7 AOUT | → 10kΩ R_top → ADS1115 A1 | Via voltage divider |
| **MQ-2** | | |
| MQ-2 VCC | Pin 2 (5V) | Heater needs 5V |
| MQ-2 GND | Pin 6 (GND) | |
| MQ-2 AOUT | → 10kΩ R_top → ADS1115 A2 | Via voltage divider |
| **HCHO** | | |
| HCHO VCC | Pin 2 (5V) | Check DFRobot docs (some accept 3.3V) |
| HCHO GND | Pin 6 (GND) | |
| HCHO AOUT | → 10kΩ R_top → ADS1115 A3 | Via voltage divider |

## ASCII Wiring Diagram

```
                    Raspberry Pi
                 ┌──────────────────┐
        3.3V ── │ Pin 1        Pin 2│ ── 5V ──┬──┬──┬──┐
    SDA/GPIO2 ──│ Pin 3        Pin 4│          │  │  │  │
    SCL/GPIO3 ──│ Pin 5        Pin 6│ ── GND  │  │  │  │
                └──────────────────┘          │  │  │  │
                                              │  │  │  │
  I2C Bus (shared SDA + SCL)                  │  │  │  │
  ┌────────┬────────┬────────┬────────┐       │  │  │  │
  │ BME280 │ ENS160 │ SGP40  │ADS1115 │       │  │  │  │
  │ 0x76   │ 0x53   │ 0x59   │ 0x48   │       │  │  │  │
  └────────┴────────┴────────┴───┬────┘       │  │  │  │
                                 │             │  │  │  │
          ADS1115 Analog Inputs  │             │  │  │  │
          ┌──────────────────────┘             │  │  │  │
          │  A0 ← [÷] ← MQ-135 AOUT     VCC──┘  │  │  │
          │  A1 ← [÷] ← MQ-7   AOUT     VCC─────┘  │  │
          │  A2 ← [÷] ← MQ-2   AOUT     VCC────────┘  │
          │  A3 ← [÷] ← HCHO   AOUT     VCC───────────┘
          │
          [÷] = voltage divider (10kΩ top + 20kΩ bottom)
```

## Shared I2C Bus Notes

- All 4 I2C devices (BME280, ENS160, SGP40, ADS1115) share the **same SDA
  and SCL lines**. This is normal — I2C supports multiple devices on one bus
  as long as each has a unique address.
- The default addresses above (0x76, 0x53, 0x59, 0x48) do not conflict.
  If you have address conflicts, check if your breakout board has an address
  jumper (many BME280 boards let you switch between 0x76 and 0x77).
- Use `i2cdetect -y 1` to verify all 4 devices are visible.
- Keep I2C wires short (< 30 cm) to avoid signal integrity issues. For longer
  runs, use an I2C bus extender.

## MQ Sensor Heater Notes

- MQ sensors contain a small heater element that **must run on 5V** (not 3.3V).
  The heater draws ~150 mA per sensor, so all 3 MQ sensors + HCHO draw ~600 mA
  from the 5V rail.
- The Pi's 5V pin is directly connected to the USB power supply. Make sure your
  power supply can deliver at least **2.5A** (3A recommended with all sensors).
- MQ sensors need a **24-48 hour burn-in** period when first powered. During this
  time, readings will be unstable. After burn-in, run `python calibrate.py`.

## Common Mistakes

1. **No voltage divider on MQ analog outputs** → ADS1115 damage. Always use
   the resistive divider.
2. **Powering MQ heaters from 3.3V** → Sensor won't heat properly, bad readings.
3. **Forgetting the burn-in period** → Wildly inaccurate MQ readings for the
   first 24-48 hours.
4. **I2C address conflicts** → Check jumpers on breakout boards.
5. **Insufficient power supply** → Pi brownouts under sensor load; use a 3A supply.
6. **Long I2C wires** → Communication errors; keep wires under 30 cm.
7. **Not enabling I2C on the Pi** → Run `sudo raspi-config` → Interface Options → I2C → Enable.
