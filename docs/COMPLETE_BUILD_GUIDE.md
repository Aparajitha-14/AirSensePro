# AirSensePro Air Quality Monitor — Complete Build & Setup Guide

Everything you need to build the hardware, wire it, install software, and get
real-time air quality data flowing from a Raspberry Pi to the AirSensePro dashboard.

---

## Table of Contents

1. [What You Are Building](#1-what-you-are-building)
2. [Shopping List](#2-shopping-list)
3. [System Architecture](#3-system-architecture)
4. [Raspberry Pi Pinout Reference](#4-raspberry-pi-pinout-reference)
5. [Step-by-Step Wiring](#5-step-by-step-wiring)
6. [Full Wiring Diagram (ASCII)](#6-full-wiring-diagram-ascii)
7. [Voltage Divider — Why & How](#7-voltage-divider--why--how)
8. [Software Architecture — What Runs Where](#8-software-architecture--what-runs-where)
9. [STEP 1 — Set Up the Backend (Your Laptop/Server)](#9-step-1--set-up-the-backend-your-laptopserver)
10. [STEP 2 — Set Up the Frontend (Your Laptop/Server)](#10-step-2--set-up-the-frontend-your-laptopserver)
11. [STEP 3 — Test Without Hardware (Mock Mode)](#11-step-3--test-without-hardware-mock-mode)
12. [STEP 4 — Set Up the Raspberry Pi](#12-step-4--set-up-the-raspberry-pi)
13. [STEP 5 — MQ Sensor Burn-In & Calibration](#13-step-5--mq-sensor-burn-in--calibration)
14. [STEP 6 — Run the Pi Agent with Real Sensors](#14-step-6--run-the-pi-agent-with-real-sensors)
15. [STEP 7 — Auto-Start on Boot (systemd)](#15-step-7--auto-start-on-boot-systemd)
16. [How the Indoor AQI Is Calculated](#16-how-the-indoor-aqi-is-calculated)
17. [How the Software Code Works](#17-how-the-software-code-works)
18. [API Endpoints Reference](#18-api-endpoints-reference)
19. [The Frontend Dashboard](#19-the-frontend-dashboard)
20. [Troubleshooting](#20-troubleshooting)
21. [File Map — Every File and What It Does](#21-file-map--every-file-and-what-it-does)
22. [Quick Command Reference](#22-quick-command-reference)

---

## 1. What You Are Building

A real-time indoor air quality monitoring station that:

- Reads temperature, humidity, pressure, CO, TVOC, eCO2, VOC Index,
  formaldehyde (HCHO), and general air quality from 8 sensors
- Sends readings to a FastAPI backend every 5 seconds
- Computes an **Indoor AQI (gas-based)** and a health score in real time
- Shows everything on a React dashboard with live updating charts
- Predicts air quality 24 hours ahead using machine learning
- Buffers data locally if the network goes down (no data lost)

**Important**: This station has **no PM2.5/PM10 sensor**. The dashboard clearly
labels the AQI as "Indoor AQI (gas-based)" and shows PM cards as "Sensor not
installed."

---

## 2. Shopping List

### Raspberry Pi

| Item | Notes |
|---|---|
| Raspberry Pi 3B+, 4, or Zero 2W | Any of these work |
| MicroSD card (16 GB+) | With Raspberry Pi OS installed |
| USB-C or Micro-USB power supply | **3A minimum** (the MQ sensors draw power) |
| Ethernet cable or Wi-Fi | Must reach your backend server |

### Sensors (8 total)

| # | Sensor | What It Measures | Buy As | Approx Price |
|---|---|---|---|---|
| 1 | **BME280** (GY-BME280 breakout) | Temperature, humidity, pressure | I2C breakout board | $3-5 |
| 2 | **ENS160** | eCO2, TVOC, AQI rating (1-5) | I2C breakout board | $8-12 |
| 3 | **SGP40** (7Semi breakout) | VOC Index (0-500) | I2C breakout board | $8-10 |
| 4 | **ADS1115** (16-bit 4-channel ADC) | Converts analog → digital | I2C breakout board | $3-5 |
| 5 | **MQ-135** | Air quality (NH3, benzene, smoke) | Blue breakout board (with AOUT) | $2-3 |
| 6 | **MQ-7** | Carbon monoxide (CO) | Blue breakout board (with AOUT) | $2-3 |
| 7 | **MQ-2** | Smoke, LPG, butane, hydrogen | Blue breakout board (with AOUT) | $2-3 |
| 8 | **DFRobot Fermion MEMS HCHO** | Formaldehyde | DFRobot breakout | $15-20 |

### Passive Components (for voltage dividers)

| Item | Quantity | Why |
|---|---|---|
| 10 kΩ resistors | 4 | Voltage divider top resistor (one per analog sensor) |
| 20 kΩ resistors | 4 | Voltage divider bottom resistor (one per analog sensor) |
| Breadboard | 1 | For prototyping |
| Jumper wires (M-F and M-M) | ~30 | Connections |

**Total cost**: ~$50-70 USD (excluding the Pi itself)

---

## 3. System Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     YOUR LAPTOP / SERVER                        │
│                                                                 │
│  ┌─────────────────────┐      ┌──────────────────────────────┐ │
│  │  Backend (FastAPI)   │      │  Frontend (React + Vite)     │ │
│  │  Port 8000           │◄────►│  Port 5173                   │ │
│  │                      │      │                              │ │
│  │  - SQLite database   │      │  Tab 1: Overview (simulated) │ │
│  │  - Indoor AQI engine │      │  Tab 2: Live Device (real!)  │ │
│  │  - Health score      │      │                              │ │
│  │  - ML prediction     │      │  WebSocket for live updates  │ │
│  │  - WebSocket server  │      └──────────────────────────────┘ │
│  └──────────▲───────────┘                                       │
│             │ HTTP POST + WebSocket                              │
└─────────────┼───────────────────────────────────────────────────┘
              │ Wi-Fi / Ethernet
┌─────────────┼───────────────────────────────────────────────────┐
│             │          RASPBERRY PI                              │
│  ┌──────────▼───────────┐                                       │
│  │  Pi Agent (Python)   │                                       │
│  │  pi-agent/main.py    │                                       │
│  │                      │                                       │
│  │  Every 5 seconds:    │                                       │
│  │  1. Read all sensors │                                       │
│  │  2. Build JSON       │                                       │
│  │  3. POST to backend  │                                       │
│  │  4. Buffer if offline│                                       │
│  └──────────▲───────────┘                                       │
│             │ I2C bus                                            │
│  ┌──────────┴───────────────────────────────────────────────┐   │
│  │  BME280  │  ENS160  │  SGP40  │  ADS1115 ──► MQ-135     │   │
│  │  (temp,  │  (eCO2,  │  (VOC   │  (ADC)   ──► MQ-7       │   │
│  │  humid,  │  TVOC,   │  Index) │          ──► MQ-2       │   │
│  │  press)  │  AQI-UBA)│         │          ──► HCHO       │   │
│  └──────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

---

## 4. Raspberry Pi Pinout Reference

You only need **6 pins** on the Pi. Here they are on the GPIO header:

```
                    Raspberry Pi GPIO Header
                    (looking at the board, USB ports at bottom)

              Left column          Right column
              ───────────          ────────────
Pin 1  ●──── 3.3V Power ────●     ●──── 5V Power ─────● Pin 2
Pin 3  ●──── GPIO2 (SDA) ───●     ●──── 5V Power ─────● Pin 4
Pin 5  ●──── GPIO3 (SCL) ───●     ●──── Ground ───────● Pin 6
Pin 7  ●──── GPIO4 ─────────●     ●──── GPIO14 ───────● Pin 8
Pin 9  ●──── Ground ────────●     ●──── GPIO15 ───────● Pin 10
              ...                        ...
```

### Pins used in this project

| Physical Pin | Function | What connects here |
|---|---|---|
| **Pin 1** | 3.3V Power | BME280, ENS160, SGP40, ADS1115 (VCC/VIN) |
| **Pin 2** | 5V Power | MQ-135, MQ-7, MQ-2, HCHO sensor (heater power) |
| **Pin 3** | GPIO2 / SDA | All I2C sensors — data line |
| **Pin 5** | GPIO3 / SCL | All I2C sensors — clock line |
| **Pin 6** | Ground | All sensors — ground |
| **Pin 4** | 5V Power | Extra 5V if you need a second connection |

---

## 5. Step-by-Step Wiring

### PART A: I2C Sensors (BME280, ENS160, SGP40, ADS1115)

These 4 sensors all share the **same I2C bus** (same 4 wires). Each sensor has
a unique address so the Pi can talk to each one individually.

| I2C Address | Sensor | You verify with |
|---|---|---|
| 0x76 | BME280 | `i2cdetect -y 1` |
| 0x53 | ENS160 | `i2cdetect -y 1` |
| 0x59 | SGP40 | `i2cdetect -y 1` |
| 0x48 | ADS1115 | `i2cdetect -y 1`|

**Wire each of the 4 I2C sensors the same way:**

| Sensor Pin | Connect To | Wire Color (suggestion) |
|---|---|---|
| VIN / VCC | Pi **Pin 1** (3.3V) | Red |
| GND | Pi **Pin 6** (GND) | Black |
| SDA | Pi **Pin 3** (GPIO2 / SDA) | Blue |
| SCL | Pi **Pin 5** (GPIO3 / SCL) | Yellow |

All 4 sensors' SDA pins go to the **same** Pi Pin 3.
All 4 sensors' SCL pins go to the **same** Pi Pin 5.
This is how I2C works — shared bus, different addresses.

```
Pi Pin 1 (3.3V) ──────┬────────┬────────┬────────┐
                       │        │        │        │
                     BME280   ENS160   SGP40   ADS1115
                     VIN      VIN      VIN     VDD

Pi Pin 3 (SDA) ───────┬────────┬────────┬────────┐
                       │        │        │        │
                     BME280   ENS160   SGP40   ADS1115
                     SDA      SDA      SDA     SDA

Pi Pin 5 (SCL) ───────┬────────┬────────┬────────┐
                       │        │        │        │
                     BME280   ENS160   SGP40   ADS1115
                     SCL      SCL      SCL     SCL

Pi Pin 6 (GND) ───────┬────────┬────────┬────────┐
                       │        │        │        │
                     BME280   ENS160   SGP40   ADS1115
                     GND      GND      GND     GND
```

### PART B: Analog Sensors (MQ-135, MQ-7, MQ-2, HCHO) → ADS1115

These 4 sensors output an **analog voltage** that the ADS1115 ADC converts to
a digital reading the Pi can understand.

**Power**: MQ sensors need **5V** for their heater. Connect VCC to Pi **Pin 2** (5V).

**Signal**: Each sensor's AOUT (analog output) goes through a **voltage divider**
(see Section 7) before connecting to the ADS1115.

| Sensor | VCC → | GND → | AOUT → (via divider) | ADS1115 Channel |
|---|---|---|---|---|
| MQ-135 | Pi Pin 2 (5V) | Pi Pin 6 (GND) | ADS1115 **A0** | Channel 0 |
| MQ-7 | Pi Pin 2 (5V) | Pi Pin 6 (GND) | ADS1115 **A1** | Channel 1 |
| MQ-2 | Pi Pin 2 (5V) | Pi Pin 6 (GND) | ADS1115 **A2** | Channel 2 |
| HCHO | Pi Pin 2 (5V) | Pi Pin 6 (GND) | ADS1115 **A3** | Channel 3 |

---

## 6. Full Wiring Diagram (ASCII)

```
                         RASPBERRY PI
                    ┌─────────────────────┐
           3.3V ───│ Pin 1          Pin 2 │─── 5V
      SDA/GPIO2 ───│ Pin 3          Pin 4 │─── 5V
      SCL/GPIO3 ───│ Pin 5          Pin 6 │─── GND
                    └─────────────────────┘
                         │   │   │   │
     ┌───────────────────┘   │   │   └───────────────────┐
     │         ┌─────────────┘   └──────────┐            │
     │         │                            │            │
  3.3V Bus   SDA Bus                     SCL Bus       GND Bus
     │         │                            │            │
     ├── BME280 VIN    BME280 SDA     BME280 SCL   BME280 GND
     ├── ENS160 VIN    ENS160 SDA     ENS160 SCL   ENS160 GND
     ├── SGP40  VIN    SGP40  SDA     SGP40  SCL   SGP40  GND
     └── ADS1115 VDD   ADS1115 SDA    ADS1115 SCL  ADS1115 GND
                         (0x76)         (0x53)   (0x59)   (0x48)

  5V Bus (Pin 2 + Pin 4)               GND Bus (Pin 6)
     │                                      │
     ├── MQ-135 VCC ─── MQ-135 GND ─────────┤
     ├── MQ-7   VCC ─── MQ-7   GND ─────────┤
     ├── MQ-2   VCC ─── MQ-2   GND ─────────┤
     └── HCHO   VCC ─── HCHO   GND ─────────┘

  MQ-135 AOUT ──┤10kΩ├──┬── ADS1115 A0
                        │
                      ┤20kΩ├
                        │
                       GND

  MQ-7   AOUT ──┤10kΩ├──┬── ADS1115 A1
                        │
                      ┤20kΩ├
                        │
                       GND

  MQ-2   AOUT ──┤10kΩ├──┬── ADS1115 A2
                        │
                      ┤20kΩ├
                        │
                       GND

  HCHO   AOUT ──┤10kΩ├──┬── ADS1115 A3
                        │
                      ┤20kΩ├
                        │
                       GND
```

---

## 7. Voltage Divider — Why & How

### Why you need it

MQ sensors output 0-5V. The ADS1115 ADC runs on 3.3V. If you feed 5V into
the ADS1115, **you will damage it**. The voltage divider scales 5V down to
~3.3V safely.

### How it works

```
Sensor AOUT ────── R_top (10 kΩ) ──────┬────── To ADS1115 input
                                        │
                                  R_bottom (20 kΩ)
                                        │
                                       GND
```

**The math:**
```
V_adc = V_sensor × R_bottom / (R_top + R_bottom)
V_adc = V_sensor × 20,000 / (10,000 + 20,000)
V_adc = V_sensor × 0.6667
```

So if the sensor outputs 5V → ADC sees 3.33V (safe!)
If the sensor outputs 3V → ADC sees 2.0V

**The software automatically corrects for this** — it divides the ADC reading
by 0.6667 to recover the real sensor voltage. This is configured in `.env`:
```
VOLTAGE_DIVIDER_RATIO=0.6667
```

### Build one voltage divider per sensor (4 total)

You need 4 identical voltage dividers on your breadboard — one for each
analog sensor (MQ-135, MQ-7, MQ-2, HCHO).

```
Breadboard layout (one divider):

  Sensor AOUT wire ──→ [  10kΩ resistor  ] ──→ junction point ──→ ADS1115 An wire
                                                      │
                                               [  20kΩ resistor  ]
                                                      │
                                                  GND rail ──→ Pi Pin 6
```

---

## 8. Software Architecture — What Runs Where

### Three machines, three codebases

| Where | What | Code Location |
|---|---|---|
| **Your laptop/server** | Backend (FastAPI) — receives data, computes AQI, serves API | `backend/` |
| **Your laptop/server** | Frontend (React) — the dashboard you see in your browser | `frontend/` |
| **Raspberry Pi** | Pi Agent — reads sensors, posts data to backend | `pi-agent/` |

### How data flows

```
1. Pi Agent reads all 8 sensors over I2C
2. Pi Agent builds a JSON payload with all readings + timestamp
3. Pi Agent POSTs the JSON to:  POST http://<backend>:8000/api/devices/{id}/readings
4. Backend computes Indoor AQI from the readings
5. Backend stores the reading in SQLite database
6. Backend broadcasts the reading via WebSocket to all connected browsers
7. Frontend receives the WebSocket message and updates the dashboard live
```

### Code that runs on the Pi

| File | What it does | When you run it |
|---|---|---|
| `pi-agent/main.py` | Main loop: read sensors → POST to backend → repeat every 5s | Always (the main program) |
| `pi-agent/sensors.py` | Talks to BME280, ENS160, SGP40, ADS1115 via I2C | Called by main.py |
| `pi-agent/mq.py` | Converts MQ sensor voltages to ppm gas concentrations | Called by sensors.py |
| `pi-agent/mock_sensors.py` | Generates fake sensor data (for laptop testing) | Called by main.py when MOCK_MODE=true |
| `pi-agent/calibrate.py` | Measures MQ sensor R0 baseline in clean air | Run once after 24-48h burn-in |
| `pi-agent/config.py` | Reads settings from .env file | Imported by everything |

### Code that runs on your laptop/server

| File | What it does |
|---|---|
| `backend/app/main.py` | FastAPI entry point — starts the web server |
| `backend/app/routers/devices.py` | All `/api/devices/...` endpoints + WebSocket |
| `backend/app/services/device_aqi.py` | Indoor AQI formula (gas-based, no PM) |
| `backend/app/models.py` | Database tables (Device, DeviceReading) |
| `backend/app/schemas_device.py` | Input/output validation for device API |
| `backend/app/aqi_engine.py` | US EPA AQI breakpoint math (CO sub-index) |
| `backend/app/health_engine.py` | Health score (0-100) computation |
| `backend/app/thresholds.py` | WHO guideline values for each pollutant |
| `frontend/src/App.jsx` | Tab navigation (Overview / Live Device) |
| `frontend/src/components/LiveDeviceTab.jsx` | The entire Live Device tab |
| `frontend/src/hooks/useDeviceWebSocket.js` | WebSocket connection with auto-reconnect |
| `frontend/src/deviceApi.js` | API calls to device endpoints |

---

## 9. STEP 1 — Set Up the Backend (Your Laptop/Server)

**Prerequisites**: Python 3.10+ installed.

```bash
# 1. Go to the backend folder
cd backend

# 2. Create a virtual environment (recommended)
python3 -m venv venv
source venv/bin/activate        # Linux/Mac
# venv\Scripts\activate         # Windows

# 3. Install all Python packages
pip install -r requirements.txt

# 4. Copy the config template
cp .env.example .env
# Edit .env if needed (defaults work for local development)

# 5. Seed the database with simulated history (for the Overview tab)
python seed_data.py

# 6. Start the backend server
uvicorn app.main:app --reload --port 8000
```

**Verify**: Open http://localhost:8000/docs — you should see the API documentation.

The backend automatically:
- Creates the SQLite database at `backend/data/aqi.db`
- Creates all tables (including the new `devices` and `device_readings` tables)
- Starts the simulator for the Overview tab (every 5 minutes)

### Register your Pi as a device

While the backend is running, open a **new terminal** and run:

```bash
curl -X POST http://localhost:8000/api/devices/register \
  -H "Content-Type: application/json" \
  -d '{"device_id": "pi-sensor-01", "name": "My Room Sensor", "location": "Bedroom"}'
```

You will get a response like:
```json
{
  "device_id": "pi-sensor-01",
  "api_key": "xK9m2Lp7qR4nT8vW1yB5zA3cF6hJ0dE...",
  "message": "Save this API key — it cannot be retrieved again."
}
```

**SAVE THE `api_key` VALUE!** You cannot get it again. You will need it for
the Pi Agent configuration.

---

## 10. STEP 2 — Set Up the Frontend (Your Laptop/Server)

**Prerequisites**: Node.js 18+ installed.

```bash
# 1. Go to the frontend folder
cd frontend

# 2. Install npm packages
npm install

# 3. Copy the config template
cp .env.example .env
# Edit .env if your backend is not on localhost:8000

# 4. Start the dev server
npm run dev
```

**Verify**: Open http://localhost:5173

You will see **two tabs** at the top:
- **Overview** — the existing simulated dashboard (already has data)
- **Live Device** — empty right now (says "No devices registered" or
  "Waiting for first reading")

---

## 11. STEP 3 — Test Without Hardware (Mock Mode)

Before wiring any sensors, test the entire pipeline on your laptop:

```bash
# In a new terminal, from the project root:
cd pi-agent

# Install minimal dependencies (no hardware libs needed)
pip install requests python-dotenv

# Run the agent in mock mode
MOCK_MODE=true \
API_BASE_URL=http://localhost:8000 \
DEVICE_ID=pi-sensor-01 \
DEVICE_API_KEY=xK9m2Lp7qR4nT8vW1yB5zA3cF6hJ0dE... \
SAMPLE_INTERVAL_SEC=3 \
python main.py
```

Replace `DEVICE_API_KEY` with the actual key you saved in Step 1.

You should see:
```
2024-01-15 10:30:00 [INFO] AirSensePro.agent: AirSensePro Pi Agent starting
2024-01-15 10:30:00 [INFO] AirSensePro.agent:   Device:   pi-sensor-01
2024-01-15 10:30:00 [INFO] AirSensePro.agent:   Backend:  http://localhost:8000
2024-01-15 10:30:00 [INFO] AirSensePro.agent:   Mock:     True
2024-01-15 10:30:00 [INFO] AirSensePro.agent: Reading sent — 42.5 indoor AQI
2024-01-15 10:30:03 [INFO] AirSensePro.agent: Reading sent — 43.1 indoor AQI
2024-01-15 10:30:06 [INFO] AirSensePro.agent: Reading sent — 41.8 indoor AQI
```

Now open the frontend at http://localhost:5173 and click the **"Live Device"**
tab. You should see:

- Device selector showing "My Room Sensor (pi-sensor-01)"
- Green "Online" badge
- Big Indoor AQI number updating in real time
- Health score ring
- All sensor cards with mock values
- PM2.5 and PM10 cards showing "Sensor not installed"
- Live chart building up over 30 minutes

Press **Ctrl+C** to stop the mock agent.

---

## 12. STEP 4 — Set Up the Raspberry Pi

### 12.1 Install Raspberry Pi OS

1. Download [Raspberry Pi Imager](https://www.raspberrypi.com/software/)
2. Flash **Raspberry Pi OS (64-bit)** to the MicroSD card
3. During setup, enable SSH and configure Wi-Fi
4. Boot the Pi and SSH into it: `ssh pi@<pi-ip-address>`

### 12.2 Enable I2C

```bash
sudo raspi-config
```

Navigate to: **Interface Options → I2C → Enable**

Reboot:
```bash
sudo reboot
```

### 12.3 Verify Wiring (IMPORTANT — do this after wiring)

```bash
sudo apt update && sudo apt install -y i2c-tools python3-venv
i2cdetect -y 1
```

You should see all 4 I2C addresses:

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

| Address | Sensor | If Missing... |
|---|---|---|
| **48** | ADS1115 | Check VDD (Pin 1 = 3.3V), GND (Pin 6), SDA (Pin 3), SCL (Pin 5) |
| **53** | ENS160 | Check VIN, GND, SDA, SCL. Some boards use 0x52 instead |
| **59** | SGP40 | Check VIN, GND, SDA, SCL |
| **76** | BME280 | Check VIN, GND, SDA, SCL. Some boards use 0x77 instead |

If an address is missing, **stop here and fix the wiring** before continuing.

### 12.4 Install the Pi Agent Software

```bash
# Create the project directory
mkdir -p ~/AirSensePro
cd ~/AirSensePro

# Copy the pi-agent folder from your laptop to the Pi
# (use scp, rsync, USB drive, or git clone)
# Example with scp from your laptop:
# scp -r pi-agent/ pi@<pi-ip>:~/AirSensePro/

# On the Pi:
cd ~/AirSensePro/pi-agent

# Create a Python virtual environment
python3 -m venv venv
source venv/bin/activate

# Install all dependencies (includes CircuitPython hardware libraries)
pip install -r requirements.txt
```

### 12.5 Configure the Pi Agent

```bash
cp .env.example .env
nano .env
```

Set these values:

```env
# Your laptop/server IP where the backend is running
API_BASE_URL=http://192.168.1.100:8000

# Must match what you registered in Step 1
DEVICE_ID=pi-sensor-01

# The API key you saved from Step 1 (IMPORTANT — paste the real key!)
DEVICE_API_KEY=xK9m2Lp7qR4nT8vW1yB5zA3cF6hJ0dE...

# Read sensors every 5 seconds
SAMPLE_INTERVAL_SEC=5

# Set to false for real hardware
MOCK_MODE=false
```

Save and exit (Ctrl+X, then Y, then Enter in nano).

---

## 13. STEP 5 — MQ Sensor Burn-In & Calibration

### Burn-in (24-48 hours — do this FIRST)

MQ sensors have a tin-dioxide heating element that needs to stabilize.

1. Wire everything and power on the Pi
2. The MQ sensors will start heating automatically (they draw power from 5V)
3. **Wait 24-48 hours** with the sensors powered on
4. During this time, readings will be wildly inaccurate — this is normal
5. You can run the Pi Agent during burn-in; the data just won't be useful yet

### Calibrate (after burn-in)

1. Move the sensor station to **clean outdoor air** (or a well-ventilated room
   away from cooking, chemicals, traffic exhaust)
2. Run the calibration script:

```bash
cd ~/AirSensePro/pi-agent
source venv/bin/activate
python calibrate.py --minutes 5
```

You will see:
```
============================================================
  AirSensePro MQ Sensor Calibration
============================================================

  PREREQUISITES:
  1. All MQ sensors must have completed 24-48 hours of
     continuous burn-in (heaters powered on).
  2. The sensor station must be in CLEAN AIR.

  Sampling for 5 minutes (600 readings)...

  [████████████████████████████████████████] 600/600

  MQ135: median Rs = 275.87 kΩ, clean-air ratio = 3.6, R0 = 76.6306 kΩ (598 valid samples)
  MQ7:   median Rs = 729.00 kΩ, clean-air ratio = 27.0, R0 = 27.0000 kΩ (600 valid samples)
  MQ2:   median Rs = 96.33 kΩ, clean-air ratio = 9.8, R0 = 9.8296 kΩ (600 valid samples)

  Calibration saved to /home/pi/AirSensePro/pi-agent/calibration.json
```

The `calibration.json` file is automatically read by the Pi Agent on startup.

---

## 14. STEP 6 — Run the Pi Agent with Real Sensors

```bash
cd ~/AirSensePro/pi-agent
source venv/bin/activate
python main.py
```

You should see:
```
==================================================
  AirSensePro Pi Agent starting
  Device:   pi-sensor-01
  Backend:  http://192.168.1.100:8000
  Interval: 5s
  Mock:     False
==================================================
Reading sent — 38.2 indoor AQI
Reading sent — 39.1 indoor AQI
Reading sent — 37.8 indoor AQI
```

Open the **Live Device** tab in your browser — data should appear in real time!

### What if the backend goes down?

The Pi Agent automatically buffers readings in a local SQLite file
(`buffer.db`). When the backend comes back online, it flushes the buffer
oldest-first so no data is lost.

---

## 15. STEP 7 — Auto-Start on Boot (systemd)

So the Pi Agent starts automatically every time the Pi boots:

```bash
# Edit the service file if your paths differ
nano ~/AirSensePro/pi-agent/AirSensePro-agent.service
# Check that WorkingDirectory and ExecStart paths match your setup

# Install the service
sudo cp ~/AirSensePro/pi-agent/AirSensePro-agent.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable AirSensePro-agent
sudo systemctl start AirSensePro-agent
```

### Manage the service

```bash
# Check status
sudo systemctl status AirSensePro-agent

# View live logs
journalctl -u AirSensePro-agent -f

# Stop the agent
sudo systemctl stop AirSensePro-agent

# Restart the agent
sudo systemctl restart AirSensePro-agent

# Disable auto-start
sudo systemctl disable AirSensePro-agent
```

### The systemd service file (`AirSensePro-agent.service`)

```ini
[Unit]
Description=AirSensePro Air Quality Sensor Agent
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/AirSensePro/pi-agent
ExecStart=/home/pi/AirSensePro/pi-agent/venv/bin/python main.py
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
EnvironmentFile=/home/pi/AirSensePro/pi-agent/.env

[Install]
WantedBy=multi-user.target
```

---

## 16. How the Indoor AQI Is Calculated

Since there is **no PM2.5/PM10 sensor**, the AQI is computed purely from
gas-phase sensors. It is clearly labelled **"Indoor AQI (gas-based)"**.

The code is in `backend/app/services/device_aqi.py`.

### Formula

The Indoor AQI = **maximum** of 6 sub-indices:

| # | Sub-Index | Sensor | Breakpoints |
|---|---|---|---|
| 1 | **CO** | MQ-7 (ppm) | US EPA standard: 0-4.4→0-50, 4.5-9.4→51-100, 9.5-12.4→101-150, 12.5-15.4→151-200, 15.5-30.4→201-300, 30.5-50.4→301-500 |
| 2 | **ENS160 AQI-UBA** | ENS160 (1-5 scale) | 1→25, 2→75, 3→125, 4→200, 5→400 |
| 3 | **TVOC** | ENS160 (ppb) | 0-250→0-50, 251-500→51-100, 501-1000→101-200, 1001-2000→201-300, 2001+→301-500 |
| 4 | **eCO2** | ENS160 (ppm) | 400-600→0-50, 601-1000→51-100, 1001-1500→101-150, 1501-2500→151-300, 2501+→301-500 |
| 5 | **VOC Index** | SGP40 (0-500) | 0-100→0-50, 101-200→51-100, 201-300→101-200, 301-400→201-300, 401+→301-500 |
| 6 | **HCHO** | DFRobot (mg/m³) | 0-0.03→0-50, 0.031-0.1→51-100, 0.101-0.3→101-200, 0.301-0.6→201-300, 0.601+→301-500 |

The sub-index producing the highest value becomes the **dominant pollutant**
displayed on the dashboard.

### Indoor Health Score (0-100)

Similar to the existing health engine but with PM weights redistributed:

| Component | Weight |
|---|---|
| Indoor AQI | 35% |
| CO | 15% |
| VOC (SGP40) | 15% |
| TVOC (ENS160) | 10% |
| eCO2 | 10% |
| HCHO | 10% |
| Thermal comfort | 5% |

---

## 17. How the Software Code Works

### Pi Agent — Sensor Reading Flow

```
main.py  →  starts the loop
             │
             ├── if MOCK_MODE: calls mock_sensors.read_all_sensors()
             │                 (generates fake data, no hardware needed)
             │
             └── if real mode: calls sensors.read_all_sensors()
                                │
                                ├── read_bme280()  →  temperature, humidity, pressure
                                │   (I2C address 0x76, uses adafruit-circuitpython-bme280)
                                │
                                ├── read_ens160(temp, humidity)  →  eCO2, TVOC, AQI-UBA
                                │   (I2C address 0x53, passes BME280 readings for compensation)
                                │
                                ├── read_sgp40(temp, humidity)  →  VOC Index
                                │   (I2C address 0x59, passes BME280 readings for compensation)
                                │
                                └── read_ads1115_voltages()  →  4 raw voltages
                                    │
                                    ├── Correct voltages for voltage divider (÷ 0.6667)
                                    │
                                    ├── mq.compute_mq_values()
                                    │   ├── voltage_to_rs() → sensor resistance Rs
                                    │   ├── Rs / R0 → resistance ratio
                                    │   └── rs_r0_to_ppm() → gas concentration in ppm
                                    │       (uses log-log curve from datasheet)
                                    │
                                    └── mq.compute_hcho()
                                        └── linear conversion: 0.4V=0ppm, 2.0V=5ppm → mg/m³
```

### Backend — Data Ingestion Flow

```
POST /api/devices/{id}/readings  (from Pi Agent)
  │
  ├── Verify X-Device-Key header (sha256 hash match)
  │
  ├── calculate_indoor_aqi()  →  compute all 6 sub-indices, take max
  │
  ├── Create DeviceReading row in SQLite (device_readings table)
  │
  ├── Update device.last_seen_at
  │
  └── ws_manager.broadcast()  →  push to all WebSocket clients
                                   │
                                   └── Frontend receives JSON, updates dashboard
```

### MQ Sensor Math — How voltage becomes ppm

```
Step 1: Read raw ADC voltage from ADS1115
        Example: 1.2V

Step 2: Correct for voltage divider
        V_sensor = 1.2 / 0.6667 = 1.8V

Step 3: Calculate sensor resistance (Rs)
        Rs = RL × (VCC / V_sensor - 1)
        Rs = 1.0 × (5.0 / 1.8 - 1) = 1.778 kΩ

Step 4: Divide by clean-air baseline (R0)
        Rs/R0 = 1.778 / 27.0 = 0.0659  (for MQ-7 CO)

Step 5: Apply datasheet log-log curve
        ppm = 10 ^ ((log10(Rs/R0) - b) / m)
        ppm = 10 ^ ((log10(0.0659) - 0.68) / -0.77)
        ppm = 10 ^ ((-1.181 - 0.68) / -0.77)
        ppm = 10 ^ (2.417) = 261 ppm CO

Note: MQ sensors are NOT precision instruments. These values are
approximate and best used for trend detection and relative comparison.
```

---

## 18. API Endpoints Reference

### Device Endpoints (new — for Live Device tab)

| Method | URL | Auth | Description |
|---|---|---|---|
| `POST` | `/api/devices/register` | None | Register a new device, returns API key |
| `POST` | `/api/devices/{id}/readings` | X-Device-Key header | Submit a sensor reading (single or batch) |
| `GET` | `/api/devices` | None | List all devices with online/offline status |
| `GET` | `/api/devices/{id}/current` | None | Latest reading + Indoor AQI + health score + recommendations |
| `GET` | `/api/devices/{id}/history?range=24h` | None | Historical readings (1h, 24h, 7d, 30d) |
| `GET` | `/api/devices/{id}/predict` | None | 24h Indoor AQI forecast |
| `WS` | `/ws/devices/{id}` | None | Real-time WebSocket stream |

### Existing Endpoints (unchanged — for Overview tab)

| Method | URL | Description |
|---|---|---|
| `GET` | `/api/current-aqi` | Current AQI from simulator |
| `GET` | `/api/health-score` | Health score from simulator |
| `GET` | `/api/insights` | AI-generated insights |
| `GET` | `/api/recommendations` | Health recommendations |
| `GET` | `/api/history` | Historical readings |
| `GET` | `/api/trends` | 30-day trends |
| `GET` | `/api/predictions` | 24h AQI prediction |
| `GET` | `/api/sensors` | Sensor statuses |
| `GET` | `/api/alerts` | Active alerts |
| `POST` | `/api/report` | Generate PDF/Excel report |

---

## 19. The Frontend Dashboard

### Tab 1: Overview (existing — simulated data)

The original dashboard showing simulated sensor data, trends, predictions,
alerts, reports, and external location search. **Completely unchanged.**

### Tab 2: Live Device (new — real sensor data)

| Section | What it shows |
|---|---|
| **Device Selector** | Dropdown to choose which Pi to view, online/offline badge, "last reading X sec ago" |
| **Indoor AQI Card** | Big number, category badge, dominant pollutant, advice |
| **Health Score Ring** | 0-100 ring chart |
| **Sensor Cards** | CO, MQ-135, MQ-2, HCHO, TVOC, eCO2, VOC Index, ENS160 AQI-UBA, temp, humidity, pressure |
| **PM2.5 / PM10 Cards** | "Sensor not installed" (greyed out) |
| **Live Chart** | Last 30 minutes of Indoor AQI, updated via WebSocket |
| **History Chart** | 1h / 24h / 7d / 30d toggle |
| **24h Prediction** | Forecast chart, or "Collecting data" progress bar if < 3 days of data |
| **MQ Warm-Up Banner** | Yellow warning if MQ sensors are not sending data (warming up / not calibrated) |

---

## 20. Troubleshooting

| Problem | Solution |
|---|---|
| **`i2cdetect` shows no devices** | I2C not enabled. Run `sudo raspi-config` → Interface Options → I2C → Enable. Reboot. |
| **Some I2C addresses missing** | Check wiring. 3.3V sensors (BME280, ENS160, SGP40, ADS1115) → Pin 1. GND → Pin 6. SDA → Pin 3. SCL → Pin 5. |
| **MQ sensor reads 0 or nonsense** | Needs 24-48h burn-in first. After burn-in, run `python calibrate.py`. |
| **"Backend unreachable" in Pi Agent log** | Check `API_BASE_URL` in `.env`. Run `curl http://<ip>:8000/api/health` from the Pi. |
| **"Invalid device API key"** | The key in `.env` doesn't match. Re-register the device and get a new key. |
| **"Device not found"** | The `DEVICE_ID` in `.env` doesn't match what you registered. They must be identical. |
| **Live Device tab says "No devices registered"** | Register a device first (see Step 1). |
| **Live Device tab says "Waiting for first reading"** | The Pi Agent isn't running or can't reach the backend. Check Pi Agent logs. |
| **Dashboard shows old data / not updating** | WebSocket may have disconnected. Refresh the page. Check Pi Agent is running. |
| **Pi brownouts / reboots** | Power supply too weak. Use a 3A+ USB power supply for the Pi + sensors. |
| **Permission denied on I2C** | Run `sudo usermod -aG i2c $USER` then log out and back in. |
| **ADS1115 reads 0V on all channels** | Voltage divider not connected, or ADDR pin floating. Ensure ADDR → GND for address 0x48. |
| **Overview tab broken** | It shouldn't be — the Overview tab code is completely separate. Check if the backend is running. |

---

## 21. File Map — Every File and What It Does

```
aqi-project/
│
├── backend/                          # Runs on your laptop/server
│   ├── app/
│   │   ├── main.py                   # FastAPI entry point, starts server
│   │   ├── config.py                 # All backend settings (from .env)
│   │   ├── database.py               # SQLAlchemy engine, session factory
│   │   ├── models.py                 # Database tables (Location, SensorReading,
│   │   │                             #   Device, DeviceReading, etc.)
│   │   ├── schemas.py                # Pydantic schemas (existing endpoints)
│   │   ├── schemas_device.py         # Pydantic schemas (device endpoints)
│   │   ├── aqi_engine.py             # US EPA AQI breakpoints (PM2.5, PM10, CO)
│   │   ├── health_engine.py          # Health score 0-100 (original, with PM)
│   │   ├── recommendation_engine.py  # AQI-based health advice
│   │   ├── thresholds.py             # WHO guideline values, AQI categories
│   │   ├── aggregator.py             # Builds dashboard snapshots
│   │   ├── routers/
│   │   │   ├── devices.py            # NEW — all /api/devices/* + WebSocket
│   │   │   ├── current.py            # /api/current-aqi, /api/health-score
│   │   │   ├── history.py            # /api/history
│   │   │   ├── trends.py             # /api/trends
│   │   │   ├── predictions.py        # /api/predictions
│   │   │   ├── sensors.py            # /api/sensors
│   │   │   ├── alerts.py             # /api/alerts
│   │   │   ├── location.py           # /api/location (external search)
│   │   │   └── reports.py            # /api/report (PDF/Excel)
│   │   ├── services/
│   │   │   ├── device_aqi.py         # NEW — Indoor AQI formula + indoor health score
│   │   │   ├── external_api.py       # Open-Meteo API calls
│   │   │   ├── report_service.py     # PDF/Excel generation
│   │   │   └── email_service.py      # SMTP/Brevo email
│   │   ├── ml/
│   │   │   ├── features.py           # Feature engineering for ML
│   │   │   ├── train.py              # Model training pipeline
│   │   │   └── predict.py            # 24h forecast inference
│   │   └── simulator/
│   │       └── sensor_simulator.py   # Generates fake data (Overview tab only)
│   ├── data/
│   │   ├── aqi.db                    # SQLite database (auto-created)
│   │   └── models/
│   │       └── aqi_model.joblib      # Trained ML model
│   ├── requirements.txt              # Python dependencies
│   ├── seed_data.py                  # Backfills 35 days of simulated data
│   └── .env.example                  # Configuration template
│
├── frontend/                         # Runs on your laptop (browser)
│   ├── src/
│   │   ├── App.jsx                   # Tab navigation (Overview / Live Device)
│   │   ├── Dashboard.jsx             # Overview tab (existing, unchanged)
│   │   ├── api.js                    # API wrapper (existing endpoints)
│   │   ├── deviceApi.js              # NEW — API wrapper (device endpoints)
│   │   ├── helpers.js                # Color/format utility functions
│   │   ├── hooks/
│   │   │   └── useDeviceWebSocket.js # NEW — WebSocket hook + poll fallback
│   │   ├── components/
│   │   │   ├── LiveDeviceTab.jsx     # NEW — entire Live Device tab
│   │   │   ├── CurrentAqiCard.jsx    # AQI card (Overview tab)
│   │   │   ├── HealthScoreCard.jsx   # Health ring (Overview tab)
│   │   │   ├── EnvironmentalStatusGrid.jsx
│   │   │   ├── Prediction24h.jsx     # 24h chart (Overview tab)
│   │   │   ├── Trend30Day.jsx        # 30-day trend (Overview tab)
│   │   │   └── ... (other existing components)
│   │   ├── index.css                 # Design tokens, dark theme
│   │   └── main.jsx                  # React entry point
│   ├── package.json                  # npm dependencies
│   └── .env.example                  # Configuration template
│
├── pi-agent/                         # Runs on the Raspberry Pi
│   ├── main.py                       # Main loop: read → POST → buffer
│   ├── sensors.py                    # I2C sensor drivers (CircuitPython)
│   ├── mq.py                        # MQ gas sensor voltage → ppm math
│   ├── mock_sensors.py              # Fake sensors (laptop testing)
│   ├── calibrate.py                 # MQ clean-air R0 calibration
│   ├── config.py                    # Settings from .env
│   ├── AirSensePro-agent.service         # systemd auto-start unit file
│   ├── requirements.txt             # Python dependencies (incl. CircuitPython)
│   ├── .env.example                 # Configuration template
│   └── README.md                    # Quick start for the Pi
│
├── docs/
│   ├── COMPLETE_BUILD_GUIDE.md      # THIS FILE — everything in one place
│   ├── HARDWARE_GUIDE.md            # Wiring reference
│   └── PI_SETUP.md                  # Pi software setup
│
├── README.md                        # Project overview
└── IMPLEMENTATION.md                # Technical implementation details
```

---

## 22. Quick Command Reference

### Backend (your laptop/server)

```bash
# Start the backend
cd backend && uvicorn app.main:app --reload --port 8000

# Register a device
curl -X POST http://localhost:8000/api/devices/register \
  -H "Content-Type: application/json" \
  -d '{"device_id": "pi-sensor-01", "name": "My Room"}'

# Check device status
curl http://localhost:8000/api/devices

# Get current reading for a device
curl http://localhost:8000/api/devices/pi-sensor-01/current

# View all API docs
open http://localhost:8000/docs
```

### Frontend (your laptop)

```bash
# Start the frontend
cd frontend && npm run dev

# Open in browser
open http://localhost:5173
```

### Pi Agent (Raspberry Pi)

```bash
# Test with mock data (no hardware needed)
cd pi-agent
MOCK_MODE=true DEVICE_API_KEY=<key> python main.py

# Run with real sensors
cd pi-agent && source venv/bin/activate && python main.py

# Calibrate MQ sensors (after 24-48h burn-in, in clean air)
python calibrate.py --minutes 5

# Check I2C devices
i2cdetect -y 1

# Install as systemd service
sudo cp AirSensePro-agent.service /etc/systemd/system/
sudo systemctl enable AirSensePro-agent
sudo systemctl start AirSensePro-agent

# View systemd logs
journalctl -u AirSensePro-agent -f

# View agent log file
tail -f ~/AirSensePro/pi-agent/AirSensePro-agent.log
```

---

**You're done!** Your Raspberry Pi sensor station is now sending real-time air
quality data to the AirSensePro dashboard. The Overview tab continues to show
simulated data, and the Live Device tab shows your real sensor readings.
