# AirSensePro Pi Agent

Sensor reader daemon for the Raspberry Pi hardware station. Reads BME280,
ENS160, SGP40, ADS1115 (MQ-135, MQ-7, MQ-2, HCHO) over I2C and posts
readings to the AirSensePro backend every few seconds.

## Quick start (on the Pi)

```bash
cd pi-agent
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env: set API_BASE_URL, DEVICE_ID, DEVICE_API_KEY

# Register this device with the backend first:
curl -X POST http://<backend>:8000/api/devices/register \
  -H "Content-Type: application/json" \
  -d '{"device_id": "pi-sensor-01", "name": "Living Room"}'
# Copy the returned API key into .env

python main.py
```

## Mock mode (laptop testing)

```bash
MOCK_MODE=true python main.py
```

No hardware needed — generates realistic fake readings.

## MQ sensor calibration

**After 24-48 hours of burn-in**, place the station in clean air and run:

```bash
python calibrate.py --minutes 5
```

This writes `calibration.json` with the R0 baseline for each MQ sensor.

## Systemd service (auto-start on boot)

```bash
sudo cp AirSensePro-agent.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable AirSensePro-agent
sudo systemctl start AirSensePro-agent

# View logs
journalctl -u AirSensePro-agent -f
```

## Files

| File | Purpose |
|---|---|
| `main.py` | Main loop: read → POST → buffer if offline |
| `sensors.py` | Hardware sensor drivers (CircuitPython) |
| `mq.py` | MQ-135/MQ-7/MQ-2 voltage → ppm math |
| `mock_sensors.py` | Fake sensor data for laptop testing |
| `calibrate.py` | Clean-air R0 calibration for MQ sensors |
| `config.py` | Settings from .env |
| `AirSensePro-agent.service` | systemd unit file |
