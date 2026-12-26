# AirSensePro — AI-Powered Real-Time Air Quality Monitoring, Health Advisory & 24-Hour AQI Prediction System

A full-stack implementation of the SRS: simulated IoT sensor layer → FastAPI backend
(AQI engine, health score engine, recommendation engine) → ML 24-hour AQI forecasting
→ React dashboard → PDF/Excel report generation with email delivery.

```
aqi-project/
├── backend/     FastAPI + SQLAlchemy + scikit-learn (Sections 5-61 of the SRS)
├── frontend/    React + Vite + Tailwind + Recharts dashboard
├── pi-agent/    Raspberry Pi sensor reader daemon (posts to backend)
└── docs/        Hardware wiring guide + Pi setup guide
```

## Why simulated sensors?

No physical Raspberry Pi / BME280 / PMS5003 / ENS160 / MQ135 / MQ7 / MQ2 / HCHO rig is
attached in this environment. `backend/app/simulator/sensor_simulator.py` generates
physically-plausible, time-correlated synthetic readings (diurnal traffic-linked PM
pattern, weather-linked temperature/humidity, correlated gas-sensor noise) and pushes
them through the **same validation, storage, AQI/health engines, ML pipeline, and API**
a real deployment would use. **This is the only file you'd replace to wire up real
GPIO/I2C/SPI hardware** — nothing downstream changes.

## Quick start

On a Mac or Linux, one command installs and starts the backend and the dashboard:

```bash
bash start.sh
```

It needs Python 3.10 to 3.12 and Node.js 20.19 or newer. To start the parts yourself:

### 1. Backend

```bash
cd backend
python3 -m venv venv && source venv/bin/activate   # optional but recommended
pip install -r requirements.txt --break-system-packages   # or omit the flag inside a venv

cp .env.example .env   # edit if you want Postgres/SMTP/etc.

python seed_data.py    # creates DB, backfills 35 days of simulated history, trains ML models
uvicorn app.main:app --reload --port 8000
```

API docs: http://localhost:8000/docs
On startup, the backend also schedules a simulated sensor reading every 5 minutes
(mirrors Section 14's configurable sampling), so the dashboard keeps moving even
without re-running `seed_data.py`.

### 2. Frontend

```bash
cd frontend
npm install
cp .env.example .env   # points VITE_API_BASE_URL at your backend
npm run dev
```

Open http://localhost:5173

### Free APIs included

- **Open-Meteo Geocoding API** resolves the destination entered in the search box.
- **Open-Meteo Air Quality API** supplies PM2.5, PM10, CO and other pollutant readings.
- **Open-Meteo Weather API** supplies temperature, humidity, pressure and wind context.
- **Google Maps directions link** opens the exact searched destination from the user's current location. AQI-based route comparison requires a Google Routes API key.

The external-location result combines AQI, health recommendations and weather context in one view. Other useful extensions are saved route history, pollutant alerts, downloadable reports, and AQI-aware route comparison after Google Routes API is enabled.

### 3. (Optional) Point at a real cloud database

Set `DATABASE_URL` in `backend/.env` to a PostgreSQL/Supabase connection string —
no application code changes needed, since all access goes through the SQLAlchemy
models in `backend/app/models.py`. Defaults to a local SQLite file so the whole
stack runs with zero external services.

### 4. (Optional) Enable real email delivery

For a free transactional-email option, create a Brevo account, generate an API key, verify a sender email, and set `EMAIL_PROVIDER=brevo`, `BREVO_API_KEY`, `SMTP_FROM` to the verified sender, and `EMAIL_FROM_NAME` in `backend/.env`. The address entered in the report form is used as the recipient, and the generated PDF or Excel file is attached.

Gmail SMTP is also supported by setting `EMAIL_PROVIDER=smtp`, `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USERNAME`, `SMTP_FROM`, and a Google App Password in `SMTP_PASSWORD`.
Until configured, report requests still generate and are downloadable via the API —
the email step just logs instead of sending (see `backend/app/services/email_service.py`).

The design of the email is in `backend/app/services/email_template.py`. Times in it use `TIMEZONE` (default `Asia/Kolkata`).

## What maps to what in the SRS

| SRS Section | Implementation |
|---|---|
| 5-15 Hardware / sensors / validation | `backend/app/simulator/sensor_simulator.py` |
| 16-18 Cloud DB / structure / data flow | `backend/app/models.py`, `backend/app/database.py` |
| 19 AQI Calculation | `backend/app/aqi_engine.py` (US EPA breakpoint methodology) |
| 20 WHO Guideline Integration | `backend/app/thresholds.py` |
| 21-27 Dashboard / Environmental Status / Health Score / Insights | `backend/app/routers/current.py`, `backend/app/aggregator.py`, `frontend/src/components/*` |
| 28 30-Day Trends | `backend/app/routers/trends.py`, `frontend/src/components/Trend30Day.jsx` |
| 29-33, 52-54 ML Prediction | `backend/app/ml/*`, `backend/app/routers/predictions.py` |
| 34-35 Alerts | `backend/app/routers/alerts.py`, `predictions.py`'s alert field |
| 36-38 Multi-Location / External API | `backend/app/services/external_api.py` (Open-Meteo, no API key needed), `backend/app/routers/location.py` |
| 39-41 Reports / Email | `backend/app/services/report_service.py`, `email_service.py`, `routers/reports.py` |
| 42-44 Web App / Dashboard / Visualization | `frontend/src/*` |
| 45-46 Backend / ML API | `backend/app/main.py`, `routers/*` |
| 55-58 Logs / Error handling / Buffering / Privacy | Python `logging` throughout; graceful fallbacks in `ml/predict.py` and `email_service.py` |

## Notes on the ML model

`train.py` builds an hourly-aggregated, lag-and-time-featured training table and
compares Linear Regression, Random Forest, and Gradient Boosting (a scikit-learn
XGBoost-style booster — swap in the `xgboost`/`lightgbm` packages directly if you
want the exact libraries named in the SRS's suggested stack; the training/evaluation
harness is written to make that a one-line change). The best model by MAE is
persisted and used for all 24-hour forecasts; `predict.py` falls back to a simple
diurnal heuristic if no model has been trained yet, per Section 56's "ML failure"
error-handling requirement.

Per Section 54: this bootstraps on generated data. Point the training pipeline at
your real sensor's accumulated `sensor_readings` once you have real hardware
history, and re-run `python -m app.ml.train` (or `seed_data.py`) to retrain.

## How hardware data reaches the dashboard

```
Arduino / ESP --USB serial, 115200 baud--> dashboard tab ----+
                                       (or serial_bridge.py) +--> POST /api/devices/{id}/readings   (port 8000, X-Device-Key)
Raspberry Pi sensors ----------------------> pi-agent -------+             |
                                                                           +--> database
                                                                           +--> ws://<host>:8000/ws/devices/{id} --> dashboard
```

Everything uses one port, 8000. The dashboard opens on a device when one is
reporting. If the stream drops it asks `GET /api/devices/{id}/current` every 5 s
until it reconnects. A device counts as offline after 30 s without a reading.

- **Add a device** in the dashboard is the easy way. The browser reads the board
  itself (Web Serial, in Chrome, Edge and Firefox on a computer) and connects again
  by itself later. The tab has to stay open. The page has to be on https or localhost.
  The code is in `frontend/src/usbDevice.js` and `serialText.js`.
- **Bridge on the same computer** (`serial_bridge/start_bridge.sh` or `.bat`):
  for running without a browser. It registers itself on the first run. Only one
  program can use the board, so stop the bridge before using "Add a device".
- **Pi or bridge on another computer**: start the backend with
  `uvicorn app.main:app --host 0.0.0.0 --port 8000` and use that computer's IP
  address in `API_BASE_URL` (Pi) or `--backend` (bridge).

The menu also lists **Station**. Its readings are simulated (see above), it is not
connected to the hardware.

### Running on Vercel

`vercel.json` deploys the backend and the dashboard as two services of one project.
Set the project's framework preset to **Services** and connect a Postgres database, so
that `DATABASE_URL` is set. Local files do not last there: reports are stored in the
database, and the dashboard asks for new readings every 5 s instead of using the stream.
A device can only get a new key on the computer the backend runs on, so on Vercel a
device added in one browser needs a different name in another.

### Indoor AQI (gas-based) — important limitation

The hardware station has **no PM2.5/PM10 sensor**. A device page
computes and clearly labels an **Indoor AQI (gas-based)** that is the maximum
of these sub-indices:

1. **CO** — standard US EPA breakpoints (same as `aqi_engine.py`)
2. **ENS160 AQI-UBA** — on-chip AQI (1-5) mapped to 0-500 scale
3. **TVOC** — breakpoints at 250/500/1000/2000 ppb
4. **eCO₂** — breakpoints at 600/1000/1500/2500 ppm
5. **VOC Index** (SGP40) — breakpoints at 100/200/300/400
6. **HCHO** — breakpoints at 0.03/0.1/0.3/0.6 mg/m³

The composite formula is documented in `backend/app/services/device_aqi.py`.
The page says so next to its readings.

### Quick start (device without hardware)

```bash
# 1. Start the backend (creates the new device_readings table automatically)
cd backend && uvicorn app.main:app --reload --port 8000

# 2. Register a device
curl -X POST http://localhost:8000/api/devices/register \
  -H "Content-Type: application/json" \
  -d '{"device_id": "pi-sensor-01", "name": "Living Room"}'
# Save the returned API key!

# 3. Run the Pi agent in mock mode (laptop testing)
cd pi-agent
pip install requests python-dotenv
MOCK_MODE=true DEVICE_API_KEY=<key> python main.py

# 4. Open the frontend, it starts on the device
cd frontend && npm run dev
```

### Hardware documentation

- [docs/HARDWARE_GUIDE.md](docs/HARDWARE_GUIDE.md) — wiring tables, ASCII
  diagram, voltage divider design, common mistakes
- [docs/PI_SETUP.md](docs/PI_SETUP.md) — enable I2C, install, calibrate,
  register device, systemd service
