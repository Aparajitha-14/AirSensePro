"""
Serial Bridge — reads sensor data from the Arduino/ESP serial port,
parses the text output, and POSTs it to the AirSensePro backend API so it
appears in the Live Device tab in real time.

Usage:
    python serial_bridge.py                    # auto-detect serial port
    python serial_bridge.py --port COM5        # Windows
    python serial_bridge.py --port /dev/cu.usbserial-110  # Mac/Linux

The script auto-registers the device on first run and saves the API key
to serial_bridge.json for subsequent runs.
"""
import argparse
import json
import logging
import os
import re
import sys
import time
from pathlib import Path

import requests
import serial
import serial.tools.list_ports

# ── Configuration ────────────────────────────────────────────────────

CONFIG_FILE = Path(__file__).parent / "serial_bridge.json"
DEFAULT_BAUD = 115200
DEFAULT_DEVICE_ID = "live-sensor-01"
DEFAULT_DEVICE_NAME = "Live Hardware Sensor"
DEFAULT_BACKEND_URL = "http://localhost:8000"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("serial_bridge")


# ── Serial port auto-detection ───────────────────────────────────────

def find_serial_port():
    """Auto-detect the most likely USB serial port."""
    ports = list(serial.tools.list_ports.comports())
    if not ports:
        return None

    # Prefer USB serial ports
    usb_ports = [p for p in ports if "USB" in p.description.upper()
                 or "CH340" in p.description.upper()
                 or "CP210" in p.description.upper()
                 or "FTDI" in p.description.upper()
                 or "ACM" in p.device.upper()
                 or "usbserial" in p.device.lower()
                 or "usbmodem" in p.device.lower()
                 or "COM" in p.device.upper()]

    if usb_ports:
        return usb_ports[0].device

    # Fallback: first non-bluetooth port
    for p in ports:
        if "bluetooth" not in p.device.lower():
            return p.device

    return ports[0].device if ports else None


# ── Config persistence ───────────────────────────────────────────────

def load_config():
    if CONFIG_FILE.exists():
        return json.loads(CONFIG_FILE.read_text())
    return {}


def save_config(cfg):
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2))


# ── Device registration ─────────────────────────────────────────────

def register_device(backend_url, device_id, device_name):
    """Register device with backend and return API key."""
    url = f"{backend_url}/api/devices/register"
    try:
        resp = requests.post(url, json={
            "device_id": device_id,
            "name": device_name,
        }, timeout=10)
        if resp.status_code == 409:
            log.warning(f"Device '{device_id}' already registered. "
                        f"If you lost the API key, delete serial_bridge.json "
                        f"and re-register with a new device_id.")
            return None
        resp.raise_for_status()
        data = resp.json()
        log.info(f"Device registered: {device_id}")
        log.info(f"API Key: {data['api_key']}")
        return data["api_key"]
    except requests.RequestException as e:
        log.error(f"Failed to register device: {e}")
        return None


def ensure_device(backend_url, device_id, device_name):
    """Ensure device is registered and return API key."""
    cfg = load_config()
    if cfg.get("api_key") and cfg.get("device_id") == device_id:
        return cfg["api_key"]

    api_key = register_device(backend_url, device_id, device_name)
    if api_key:
        cfg["device_id"] = device_id
        cfg["api_key"] = api_key
        cfg["backend_url"] = backend_url
        save_config(cfg)
    return api_key


# ── Serial data parser ──────────────────────────────────────────────

def parse_serial_block(lines):
    """
    Parse a block of serial output into a sensor reading dict.

    Expected format:
        Temperature : 26.000 C | Humidity : 74.000 % | Dew point : 21.004 C
        ENS160      : AQI-UBA 2 (Good) | TVOC 150.339 ppb | eCO2 687.744 ppm | Index 57.549
        SGP40       : VOC Index 100 (average)
        NH3 (MQ-135): 0.007 ppm | 4.565 ug/m3 | Index 1.141
        MQ-2        : LPG 0.000 ppm | Smoke 0.000 ppm
        CO (MQ-7)   : 0.601 ppm | 0.685 mg/m3 | Index 34.269
        HCHO        : 0.015 ppm | 15.224 ppb | 18.621 ug/m3
        >>> AQI = 57.549 (Satisfactory)
    """
    reading = {}

    for line in lines:
        line = line.strip()
        if not line or line.startswith("---"):
            continue

        # Temperature / Humidity / Dew point
        if line.startswith("Temperature"):
            m = re.search(r"Temperature\s*:\s*([\d.]+)\s*C", line)
            if m:
                reading["temperature"] = float(m.group(1))
            m = re.search(r"Humidity\s*:\s*([\d.]+)\s*%", line)
            if m:
                reading["humidity"] = float(m.group(1))

        # ENS160: AQI-UBA, TVOC, eCO2, Index
        elif line.startswith("ENS160"):
            m = re.search(r"AQI-UBA\s+(\d+)", line)
            if m:
                reading["aqi_uba"] = int(m.group(1))
            m = re.search(r"TVOC\s+([\d.]+)\s*ppb", line)
            if m:
                reading["tvoc"] = float(m.group(1))
            m = re.search(r"eCO2?\s+([\d.]+)\s*ppm", line, re.IGNORECASE)
            if m:
                reading["eco2"] = float(m.group(1))

        # SGP40: VOC Index
        elif line.startswith("SGP40"):
            m = re.search(r"VOC\s+Index\s+([\d.]+)", line)
            if m:
                reading["voc_index"] = float(m.group(1))

        # NH3 (MQ-135)
        elif "MQ-135" in line or "MQ135" in line:
            m = re.search(r"([\d.]+)\s*ppm", line)
            if m:
                reading["mq135_ppm"] = float(m.group(1))

        # MQ-2: LPG and Smoke
        elif line.startswith("MQ-2") or line.startswith("MQ2"):
            m = re.search(r"Smoke\s+([\d.]+)\s*ppm", line)
            if m:
                reading["mq2_smoke_ppm"] = float(m.group(1))

        # CO (MQ-7)
        elif "MQ-7" in line or "MQ7" in line:
            m = re.search(r"([\d.]+)\s*ppm", line)
            if m:
                reading["mq7_co_ppm"] = float(m.group(1))

        # HCHO
        elif line.startswith("HCHO"):
            # Try ug/m3 first (more precise), convert to mg/m³
            m = re.search(r"([\d.]+)\s*ug/m3", line)
            if m:
                reading["hcho"] = float(m.group(1)) / 1000.0  # ug/m³ → mg/m³
            else:
                # Fallback: ppm value
                m = re.search(r"([\d.]+)\s*ppm", line)
                if m:
                    # Approximate conversion: ppm × 1.23 ≈ mg/m³ for HCHO
                    reading["hcho"] = float(m.group(1)) * 1.23

    return reading if reading else None


# ── POST reading to backend ──────────────────────────────────────────

def post_reading(backend_url, device_id, api_key, reading):
    """Post a parsed reading to the backend API."""
    url = f"{backend_url}/api/devices/{device_id}/readings"
    try:
        resp = requests.post(url, json=reading, headers={
            "Content-Type": "application/json",
            "X-Device-Key": api_key,
        }, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        aqi = data.get("indoor_aqi", "?")
        log.info(f"Posted reading → Indoor AQI: {aqi}")
        return True
    except requests.RequestException as e:
        log.error(f"Failed to post reading: {e}")
        return False


# ── Main loop ────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Serial Bridge for AirSensePro Live Device")
    parser.add_argument("--port", default=None, help="Serial port (e.g. COM5 or /dev/cu.usbserial-110)")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD, help="Baud rate (default: 115200)")
    parser.add_argument("--backend", default=DEFAULT_BACKEND_URL, help="Backend URL (default: http://localhost:8000)")
    parser.add_argument("--device-id", default=DEFAULT_DEVICE_ID, help="Device ID for registration")
    parser.add_argument("--device-name", default=DEFAULT_DEVICE_NAME, help="Device name for registration")
    args = parser.parse_args()

    # Determine serial port
    port = args.port
    if not port:
        port = find_serial_port()
        if not port:
            log.error("No serial port found. Connect the hardware and try again, "
                      "or specify --port manually.")
            print("\nAvailable ports:")
            for p in serial.tools.list_ports.comports():
                print(f"  {p.device}: {p.description}")
            sys.exit(1)
        log.info(f"Auto-detected serial port: {port}")

    # Ensure device is registered
    api_key = ensure_device(args.backend, args.device_id, args.device_name)
    if not api_key:
        log.error("Cannot proceed without API key. Check backend is running.")
        sys.exit(1)

    log.info(f"Connecting to {port} at {args.baud} baud...")
    log.info(f"Backend: {args.backend}")
    log.info(f"Device: {args.device_id}")
    log.info("Press Ctrl+C to stop.\n")

    # Open serial port
    try:
        ser = serial.Serial(port, args.baud, timeout=2)
    except serial.SerialException as e:
        log.error(f"Cannot open serial port {port}: {e}")
        sys.exit(1)

    block_lines = []
    reading_count = 0

    try:
        while True:
            try:
                raw = ser.readline()
                if not raw:
                    continue

                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue

                # Detect block separator (line of dashes or ">>> AQI")
                if line.startswith("---") or line.startswith("==="):
                    # End of block — parse and post
                    if block_lines:
                        reading = parse_serial_block(block_lines)
                        if reading:
                            reading_count += 1
                            log.info(f"[#{reading_count}] Parsed: temp={reading.get('temperature')}°C "
                                     f"hum={reading.get('humidity')}% "
                                     f"co={reading.get('mq7_co_ppm')}ppm "
                                     f"tvoc={reading.get('tvoc')}ppb "
                                     f"eco2={reading.get('eco2')}ppm "
                                     f"hcho={reading.get('hcho', 0):.4f}mg/m³")
                            post_reading(args.backend, args.device_id, api_key, reading)
                        block_lines = []
                    continue

                # Also trigger on ">>> AQI" line — include it in block then parse
                if line.startswith(">>> AQI") or line.startswith(">>>AQI"):
                    block_lines.append(line)
                    # Parse the complete block
                    reading = parse_serial_block(block_lines)
                    if reading:
                        reading_count += 1
                        log.info(f"[#{reading_count}] Parsed: temp={reading.get('temperature')}°C "
                                 f"hum={reading.get('humidity')}% "
                                 f"co={reading.get('mq7_co_ppm')}ppm "
                                 f"tvoc={reading.get('tvoc')}ppb "
                                 f"eco2={reading.get('eco2')}ppm "
                                 f"hcho={reading.get('hcho', 0):.4f}mg/m³")
                        post_reading(args.backend, args.device_id, api_key, reading)
                    block_lines = []
                    continue

                # Accumulate lines
                block_lines.append(line)

            except serial.SerialException as e:
                log.error(f"Serial error: {e}")
                log.info("Attempting to reconnect in 5 seconds...")
                time.sleep(5)
                try:
                    ser.close()
                    ser = serial.Serial(port, args.baud, timeout=2)
                    log.info("Reconnected.")
                except Exception:
                    pass

    except KeyboardInterrupt:
        log.info("\nStopping serial bridge...")
    finally:
        ser.close()
        log.info("Serial port closed.")


if __name__ == "__main__":
    main()
