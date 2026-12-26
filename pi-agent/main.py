#!/usr/bin/env python3
"""
AirSensePro Pi Agent — Main Loop.

Reads all sensors at SAMPLE_INTERVAL_SEC intervals, builds a JSON payload,
and POSTs it to the backend.  If the backend is unreachable, readings are
buffered in a local SQLite database and flushed (oldest first, in batches)
when the connection returns.

Usage:
    python main.py          # real hardware
    MOCK_MODE=true python main.py   # laptop testing

Graceful shutdown on Ctrl+C / SIGTERM.
"""
import json
import logging
import signal
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

# ── Logging setup ───────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    API_BASE_URL, DEVICE_ID, DEVICE_API_KEY, SAMPLE_INTERVAL_SEC,
    MOCK_MODE, BUFFER_DB_PATH, BUFFER_FLUSH_BATCH, LOG_FILE, LOG_LEVEL,
)

log_level = getattr(logging, LOG_LEVEL.upper(), logging.INFO)
logging.basicConfig(
    level=log_level,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(Path(__file__).parent / LOG_FILE, encoding="utf-8"),
    ],
)
logger = logging.getLogger("AirSensePro.agent")

# ── Graceful shutdown ───────────────────────────────────────────────
_running = True


def _shutdown(signum, frame):
    global _running
    logger.info(f"Received signal {signum}, shutting down gracefully...")
    _running = False


signal.signal(signal.SIGINT, _shutdown)
signal.signal(signal.SIGTERM, _shutdown)

# ── Local SQLite buffer ─────────────────────────────────────────────


def _init_buffer_db():
    conn = sqlite3.connect(BUFFER_DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS buffered_readings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)
    conn.commit()
    return conn


def _buffer_reading(conn: sqlite3.Connection, payload: dict):
    conn.execute(
        "INSERT INTO buffered_readings (payload, created_at) VALUES (?, ?)",
        (json.dumps(payload), datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    count = conn.execute("SELECT COUNT(*) FROM buffered_readings").fetchone()[0]
    logger.info(f"Reading buffered locally ({count} pending)")


def _flush_buffer(conn: sqlite3.Connection):
    """Try to send buffered readings to the backend, oldest first."""
    rows = conn.execute(
        "SELECT id, payload FROM buffered_readings ORDER BY id ASC LIMIT ?",
        (BUFFER_FLUSH_BATCH,),
    ).fetchall()

    if not rows:
        return

    logger.info(f"Flushing {len(rows)} buffered readings...")
    sent_ids = []
    batch_payloads = []

    for row_id, payload_str in rows:
        batch_payloads.append(json.loads(payload_str))
        sent_ids.append(row_id)

    try:
        resp = requests.post(
            f"{API_BASE_URL}/api/devices/{DEVICE_ID}/readings",
            json={"readings": batch_payloads},
            headers={"X-Device-Key": DEVICE_API_KEY, "Content-Type": "application/json"},
            timeout=15,
        )
        if resp.status_code in (200, 201):
            placeholders = ",".join("?" * len(sent_ids))
            conn.execute(f"DELETE FROM buffered_readings WHERE id IN ({placeholders})", sent_ids)
            conn.commit()
            logger.info(f"Flushed {len(sent_ids)} buffered readings successfully")
        else:
            logger.warning(f"Buffer flush failed: HTTP {resp.status_code} — {resp.text[:200]}")
    except requests.RequestException as e:
        logger.warning(f"Buffer flush failed (backend unreachable): {e}")


# ── Sensor reading ──────────────────────────────────────────────────


def _read_sensors() -> dict:
    if MOCK_MODE:
        from mock_sensors import read_all_sensors
        return read_all_sensors()
    else:
        from sensors import read_all_sensors
        return read_all_sensors()


def _build_payload(sensor_data: dict) -> dict:
    """Build the JSON payload to POST to the backend."""
    return {
        "device_id": DEVICE_ID,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **sensor_data,
    }


def _post_reading(payload: dict) -> bool:
    """POST a single reading to the backend. Returns True on success."""
    try:
        resp = requests.post(
            f"{API_BASE_URL}/api/devices/{DEVICE_ID}/readings",
            json=payload,
            headers={"X-Device-Key": DEVICE_API_KEY, "Content-Type": "application/json"},
            timeout=10,
        )
        if resp.status_code in (200, 201):
            logger.info(f"Reading sent — {resp.json().get('indoor_aqi', '?')} indoor AQI")
            return True
        else:
            logger.warning(f"Backend rejected reading: HTTP {resp.status_code} — {resp.text[:200]}")
            return False
    except requests.RequestException as e:
        logger.warning(f"Backend unreachable: {e}")
        return False


# ── Main loop ───────────────────────────────────────────────────────


def main():
    logger.info("=" * 50)
    logger.info("  AirSensePro Pi Agent starting")
    logger.info(f"  Device:   {DEVICE_ID}")
    logger.info(f"  Backend:  {API_BASE_URL}")
    logger.info(f"  Interval: {SAMPLE_INTERVAL_SEC}s")
    logger.info(f"  Mock:     {MOCK_MODE}")
    logger.info("=" * 50)

    buf_conn = _init_buffer_db()

    while _running:
        try:
            sensor_data = _read_sensors()
            payload = _build_payload(sensor_data)

            success = _post_reading(payload)
            if not success:
                _buffer_reading(buf_conn, payload)
            else:
                # Connection is up — try to flush any buffered readings
                _flush_buffer(buf_conn)

        except Exception as e:
            logger.error(f"Unexpected error in main loop: {e}", exc_info=True)

        # Sleep in small increments so Ctrl+C is responsive
        deadline = time.time() + SAMPLE_INTERVAL_SEC
        while _running and time.time() < deadline:
            time.sleep(0.25)

    buf_conn.close()
    logger.info("Agent stopped.")


if __name__ == "__main__":
    main()
