# AirSensePro Pi Setup Guide

Step-by-step instructions for setting up the Raspberry Pi sensor station.

## Prerequisites

- Raspberry Pi 3B+, 4, or Zero 2W
- Raspberry Pi OS (Bookworm or later recommended)
- All sensors wired per [HARDWARE_GUIDE.md](./HARDWARE_GUIDE.md)
- The AirSensePro backend running and accessible from the Pi's network

## 1. Enable I2C

```bash
sudo raspi-config
# Navigate to: Interface Options → I2C → Enable
# Reboot if prompted
sudo reboot
```

## 2. Verify I2C Devices

Install I2C tools and scan the bus:

```bash
sudo apt update && sudo apt install -y i2c-tools python3-venv
i2cdetect -y 1
```

Expected output (all 4 sensors detected):

```
     0  1  2  3  4  5  6  7  8  9  a  b  c  d  e  f
00:                         -- -- -- -- -- -- -- --
10: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
20: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
30: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
40: -- -- -- -- -- -- -- -- 48 -- -- -- -- -- -- --
50: -- -- -- 53 -- -- -- -- -- 59 -- -- -- -- -- --
60: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
70: -- -- -- -- -- -- 76 --
```

| Address | Device |
|---|---|
| 0x48 | ADS1115 |
| 0x53 | ENS160 |
| 0x59 | SGP40 |
| 0x76 | BME280 |

If a device is missing, check wiring and power connections.

## 3. Install the Pi Agent

```bash
# Clone or copy the pi-agent folder to the Pi
cd ~/AirSensePro/pi-agent

# Create a virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

## 4. Configure

```bash
cp .env.example .env
nano .env
```

Set at minimum:
- `API_BASE_URL` — the backend server URL (e.g., `http://192.168.1.100:8000`)
- `DEVICE_ID` — a unique name for this Pi (e.g., `pi-sensor-01`)
- `DEVICE_API_KEY` — obtained from device registration (next step)

## 5. Register the Device

From any machine that can reach the backend:

```bash
curl -X POST http://<backend>:8000/api/devices/register \
  -H "Content-Type: application/json" \
  -d '{"device_id": "pi-sensor-01", "name": "Living Room", "location": "Home"}'
```

The response contains the API key — **save it immediately**, it cannot be
retrieved again:

```json
{
  "device_id": "pi-sensor-01",
  "api_key": "abc123...",
  "message": "Save this API key — it cannot be retrieved again."
}
```

Paste the key into `.env` as `DEVICE_API_KEY`.

## 6. MQ Sensor Calibration

**Important**: MQ sensors need 24-48 hours of continuous power (burn-in)
before calibration. Do NOT calibrate immediately after first power-on.

After burn-in, place the station in clean outdoor air and run:

```bash
source venv/bin/activate
python calibrate.py --minutes 5
```

This writes `calibration.json` with the R0 baseline for each MQ sensor.
The agent reads this file automatically on startup.

## 7. Test in Mock Mode (Optional)

To test the full pipeline on the Pi (or on a laptop) without real sensors:

```bash
MOCK_MODE=true python main.py
```

You should see readings being posted to the backend every 5 seconds:

```
2024-01-15 10:30:05 [INFO] AirSensePro.agent: Reading sent — 42.5 indoor AQI
```

Check the Live Device tab in the frontend to confirm data appears.

## 8. Run with Real Sensors

```bash
source venv/bin/activate
python main.py
```

## 9. Enable Systemd Service (Auto-Start on Boot)

```bash
# Edit the service file if your paths differ from /home/pi/AirSensePro/pi-agent
sudo cp AirSensePro-agent.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable AirSensePro-agent
sudo systemctl start AirSensePro-agent
```

Check status:

```bash
sudo systemctl status AirSensePro-agent
```

## 10. View Logs

```bash
# Systemd journal
journalctl -u AirSensePro-agent -f

# Or the agent's own log file
tail -f ~/AirSensePro/pi-agent/AirSensePro-agent.log
```

## Troubleshooting

| Problem | Solution |
|---|---|
| `i2cdetect` shows no devices | Check wiring, ensure I2C is enabled |
| `i2cdetect` shows some devices missing | Check power (3.3V for I2C sensors, 5V for MQ heaters) |
| "Backend unreachable" in logs | Check `API_BASE_URL` in `.env`, verify network connectivity |
| "Invalid device API key" | Re-register the device or check `DEVICE_API_KEY` in `.env` |
| MQ readings are wildly unstable | Wait for the 24-48h burn-in, then re-calibrate |
| Agent crashes on startup | Check `pip install -r requirements.txt` completed without errors |
| Permission denied on I2C | Add your user to the `i2c` group: `sudo usermod -aG i2c $USER` |
