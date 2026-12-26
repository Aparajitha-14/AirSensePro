# AirSensePro AQI Monitoring System

## 1. Purpose

AirSensePro is a full-stack air-quality monitoring and advisory application. It simulates an IoT sensor device, stores readings in a relational database, calculates air-quality and health indicators, forecasts AQI for the next 24 hours, and presents the results in a React dashboard.

The system is designed so that the simulator can later be replaced by Raspberry Pi, GPIO, I2C, or SPI hardware without changing the database, analysis engines, API, or frontend.

## 2. Technology Stack

### Backend

- Python 3
- FastAPI for the HTTP API
- Uvicorn for the development web server
- SQLAlchemy ORM for database access
- SQLite by default; PostgreSQL-compatible URLs are supported through configuration
- Pydantic and Pydantic Settings for validation and configuration
- APScheduler for periodic simulated ingestion
- scikit-learn, pandas, NumPy, and joblib for forecasting
- ReportLab for PDF reports
- openpyxl for Excel reports
- Open-Meteo for optional external geocoding and air-quality data

### Frontend

- React 19
- Vite
- Recharts for trend and forecast visualizations
- Tailwind CSS and project CSS variables for styling
- Fetch-based API wrapper in `frontend/src/api.js`

## 3. High-Level Architecture

```mermaid
flowchart LR
    S[Sensor simulator or future hardware] --> V[Reading validation]
    V --> D[(SQLAlchemy database)]
    D --> A[AQI engine]
    D --> H[Health engine]
    D --> R[Recommendation engine]
    D --> M[ML feature pipeline]
    M --> P[24-hour prediction model]
    A --> F[FastAPI routers]
    H --> F
    R --> F
    P --> F
    F --> X[React dashboard]
    F --> G[PDF or Excel report]
    F --> O[Open-Meteo external lookup]
```

The normal local flow is:

1. The simulator creates a sensor reading.
2. The reading is range-checked and stored in `sensor_readings`.
3. AQI is calculated from the stored pollutant values.
4. API routers aggregate the latest data into dashboard-specific responses.
5. React requests those responses and renders cards, charts, alerts, recommendations, and sensor status.

## 4. Backend Startup Lifecycle

The entry point is `backend/app/main.py`.

When FastAPI starts, its lifespan handler:

1. Creates all SQLAlchemy tables if they do not exist.
2. Ensures the default location exists.
3. Counts readings for that location.
4. Backfills 35 days of readings at 15-minute intervals when fewer than 50 readings exist.
5. Starts APScheduler.
6. Schedules one new simulated reading every five minutes.

The scheduler creates a separate database session for each ingestion cycle and closes it after the operation. During shutdown, the scheduler is stopped.

The backend exposes:

- `GET /` for basic service information
- `GET /api/health` for a health check
- Interactive OpenAPI documentation at `/docs`

## 5. Configuration

Configuration is defined in `backend/app/config.py` and loaded from `backend/.env` when present.

Important defaults:

| Setting | Default |
|---|---|
| Database | `backend/data/aqi.db` |
| Default location | Avalahalli, Doddabalapura, Bengaluru |
| Latitude | `13.2929583` |
| Longitude | `77.5431463` |
| Model directory | `backend/data/models` |
| External AQI service | Open-Meteo Air Quality API |
| Geocoding service | Open-Meteo Geocoding API |
| SMTP | Disabled until `SMTP_HOST` is configured |

The frontend reads `VITE_API_BASE_URL` from `frontend/.env`. If it is absent, it uses `http://localhost:8000`.

## 6. Database Design

SQLAlchemy models are defined in `backend/app/models.py`.

### `locations`

Stores local or externally discovered places:

- `id`
- `location_name`
- `latitude`
- `longitude`
- `source` such as `local_sensor` or `external_api`
- `sensor_available`

### `sensor_readings`

Stores timestamped environmental readings:

- Device and location identifiers
- Timestamp
- Temperature, humidity, and pressure
- PM1, PM2.5, and PM10
- CO, TVOC, eCO2, VOC index, and HCHO
- MQ135 and MQ2 raw values
- Computed AQI

### `aqi_predictions`

Stores generated forecasts, including the forecast time, predicted AQI, predicted particulate values, risk level, and model version.

### `health_recommendations`

Stores recommendation text by AQI range and target group. The current recommendation engine primarily uses configured static guidance.

### `sensor_status`

Stores the state and last-seen timestamp for each simulated sensor. Status values are `ONLINE`, `OFFLINE`, or `ERROR`.

### `alerts`

Stores real-time and prediction alerts, including parameter, message, severity, creation time, and acknowledgement state.

### `report_requests`

Tracks report email, location, requested format, status, and generated file path.

## 7. Sensor Simulation and Ingestion

The implementation is in `backend/app/simulator/sensor_simulator.py`.

### Generated values

`generate_reading()` produces plausible correlated values for:

- PM1, PM2.5, and PM10
- Temperature and humidity
- Pressure
- CO
- TVOC, eCO2, and VOC index
- HCHO
- MQ135 and MQ2 values

The particulate baseline varies by time of day. Morning and evening traffic periods produce higher pollution, while temperature and humidity vary with the simulated environment. Noise is added while preserving realistic relationships between related sensors.

### Validation

`validate_reading()` checks value ranges and basic sensor sanity. Invalid data is rejected before it reaches the database.

### Ingestion

`ingest_reading()` performs the complete write path:

1. Generate a reading.
2. Validate it.
3. Calculate its AQI.
4. Store it in `SensorReading`.
5. Commit it to the database.
6. Refresh the status of the eight simulated sensors.

The status refresh includes BME280, SGP40, ENS160, MQ135, MQ7, MQ2, HCHO, and PM_SENSOR. The simulator intentionally introduces a small amount of offline behavior to exercise the status UI.

`backfill_history()` generates 35 days of 15-minute data for initial charts, insights, and model training.

## 8. AQI Calculation

The AQI engine is isolated in `backend/app/aqi_engine.py` so the standard can be replaced without changing other layers.

The current implementation uses US EPA-style piecewise-linear breakpoints for:

- PM2.5
- PM10
- CO

For a concentration $C$ inside a breakpoint interval, the sub-index is calculated as:

$$
I = \frac{I_{high} - I_{low}}{C_{high} - C_{low}}(C - C_{low}) + I_{low}
$$

The overall AQI is the maximum available pollutant sub-index. The pollutant producing that maximum is returned as the dominant pollutant. Missing pollutant values are excluded, allowing the system to continue operating when one sensor is unavailable. If all supported pollutants are missing, AQI is `0.0` and the dominant pollutant is `N/A`.

The ENS160 on-chip AQI is not used as the project AQI. Its TVOC and eCO2 telemetry is stored separately.

## 9. Thresholds and Health Analysis

### AQI categories

`backend/app/thresholds.py` maps AQI values to categories such as Good, Moderate, Unhealthy for Sensitive Groups, Unhealthy, Very Unhealthy, and Hazardous. It also supplies display colors and guideline states.

### Guideline comparison

Environmental parameters are compared with WHO 2021 guideline values and project indoor-air reference thresholds. Each parameter can be classified as:

- `WITHIN_GUIDELINE`
- `NEAR_GUIDELINE`
- `ABOVE_GUIDELINE`
- `CRITICAL`

### Health score

`backend/app/health_engine.py` calculates a project-defined environmental score from 0 to 100. It is not a medical diagnosis or clinical score.

The current weighting is:

| Component | Weight |
|---|---:|
| AQI | 45% |
| PM2.5 | 15% |
| PM10 | 10% |
| CO | 10% |
| VOC | 10% |
| HCHO | 5% |
| Thermal comfort | 5% |

The engine returns the total score, component scores, and an interpretation such as Excellent, Moderate, Poor, or Critical.

### Recommendations and insights

`recommendation_engine.py` maps AQI risk to general advice and respiratory tips for groups such as sensitive people, children, older adults, asthma sufferers, and people with COPD.

`aggregator.py` compares the latest reading with morning and recent 24-hour readings to generate dashboard insights, for example changes in PM2.5 or the most elevated parameter.

## 10. Machine Learning Forecasting

The ML code is in `backend/app/ml/`.

### Feature construction

1. Raw readings are loaded from the database.
2. `readings_to_hourly()` aggregates them into hourly means.
3. `add_time_features()` adds hour, day, weekday, month, and weekend indicators.
4. `add_lag_features()` adds AQI and PM2.5 values from 1, 2, 3, and 24 hours earlier.
5. `build_training_table()` expands the data into forecast horizons from 1 through 24 hours.

### Training

`train.py` compares:

- Linear Regression
- Random Forest Regressor
- Gradient Boosting Regressor

The split is chronological: the first 80% is training data and the final 20% is evaluation data. This avoids using future observations to predict the past. Models are compared using MAE, RMSE, and R-squared. The model with the best MAE is saved as:

`backend/data/models/aqi_model.joblib`

Training metrics and metadata are saved in `training_report.json`.

### Prediction

`predict.py` loads the persisted model, creates future hourly time features, combines them with recent lag history, and generates 24 predictions. Forecast rows are persisted in `aqi_predictions`.

If no trained model is available, the code falls back to a diurnal heuristic forecast so the API remains usable during model failure or first-time setup.

## 11. REST API

All feature endpoints use the `/api` prefix. The frontend calls them through `frontend/src/api.js`.

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/current-aqi` | Latest reading, AQI, category, and dominant pollutant |
| `GET` | `/api/health-score` | Environmental health score and components |
| `GET` | `/api/insights` | Comparisons and generated daily observations |
| `GET` | `/api/recommendations` | AQI advice and respiratory recommendations |
| `GET` | `/api/history` | Raw historical readings with hours and limit controls |
| `GET` | `/api/trends` | Daily aggregate trend for AQI or a selected parameter |
| `GET` | `/api/predictions` | Next 24 hours of AQI forecast |
| `GET` | `/api/sensors` | Current simulated sensor statuses |
| `GET` | `/api/alerts` | Current threshold and prediction alerts |
| `GET` | `/api/locations` | Known local and external locations |
| `GET` | `/api/location` | Search local locations, then geocode externally |
| `POST` | `/api/report` | Generate a PDF or Excel report |
| `GET` | `/api/report/{report_id}/download` | Download a generated report |

Most location-aware endpoints accept a partial `location` query value. If omitted, the backend selects the first location with sensor data.

The trends endpoint supports AQI, PM2.5, PM10, CO, TVOC, temperature, and humidity. It aggregates readings by day and returns minimum, average, maximum, and trend direction.

The alerts endpoint evaluates the latest reading against AQI, PM, CO, HCHO, and TVOC thresholds, stores generated alert records, and returns the latest 20 alerts.

## 12. External Locations and Data

The location service first checks local sensor-backed locations. If there is no local match, it uses Open-Meteo geocoding and air-quality endpoints.

External results are converted to the same response shape and AQI engine where applicable, but they are not inserted into local sensor history. This prevents external observations from contaminating local trend and ML data.

## 13. Report Generation and Email

`report_service.py` creates files under `backend/data/reports`.

### PDF

The PDF includes:

- Current conditions
- AQI category and health score
- Guideline status for parameters
- Recommendations
- Forecast peak information
- A 24-hour forecast table

### Excel

The workbook contains:

- Summary
- Parameters
- 24h Prediction
- History

The report endpoint records a `ReportRequest`, generates the requested format, and schedules email delivery as a background task. `email_service.py` sends SMTP mail when SMTP settings are configured. Without `SMTP_HOST`, delivery is logged as disabled and the generated file remains available through the download endpoint.

## 14. Frontend Implementation

`frontend/src/main.jsx` mounts the React application. `App.jsx` renders `Dashboard.jsx`.

`Dashboard.jsx` is the orchestration layer. It:

1. Loads current AQI, health score, insights, and recommendations.
2. Loads trends, predictions, alerts, and sensor statuses.
3. Refreshes the live dashboard every 60 seconds.
4. Changes the trend parameter without reloading the entire page.
5. Searches for locations and switches between local sensor data and external search results.
6. Handles loading and error states passed to the display components.

The major components are:

- `SkylineHeader`: branding, current AQI indicator, and location search
- `CurrentAqiCard`: current AQI and immediate advice
- `HealthScoreCard`: score visualization
- `EnvironmentalStatusGrid`: pollutant and environmental parameter states
- `TodaysInsights`: generated observations
- `AlertsPanel`: active alerts
- `Trend30Day`: selectable 30-day Recharts visualization
- `Prediction24h`: 24-hour prediction chart and peak information
- `HealthTips`: general and group-specific recommendations
- `ReportGenerator`: PDF or Excel report request and download
- `SensorStatusStrip`: device status display

The API wrapper centralizes request construction, query-string cleanup, error handling, and report download URL creation. `index.css` defines the visual tokens, panel layout, responsive behavior, and chart styling.

## 15. Local Installation and Run Procedure

### Backend

From the project root:

```bash
cd backend
python -m venv venv
venv\\Scripts\\activate
pip install -r requirements.txt
python seed_data.py
python -m uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000/docs` to inspect and test the API.

### Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

For a production-style frontend build:

```bash
npm run build
npm run preview
```

On Windows systems where PowerShell blocks `npm.ps1`, use `npm.cmd` or run the command from `cmd.exe`.

## 16. Current Runtime Behavior

The local demo starts with simulated Mysuru data. On startup, the backend creates or reuses `backend/data/aqi.db`, trains or uses the model files in `backend/data/models`, and keeps adding readings every five minutes.

The frontend requests live values from the backend rather than containing hard-coded dashboard data. Charts use historical and forecast responses from the API.

## 17. Testing and Verification

The project currently provides practical verification through:

- FastAPI import and application startup
- `/api/health` response
- Interactive `/docs` page
- Browser loading of the React dashboard
- Seed-data creation and ML training
- Frontend production build command

There is no dedicated automated test suite, migration system, Docker configuration, or CI workflow in the repository at present.

## 18. Production Considerations

The current configuration is optimized for local demonstration and development.

Before production deployment, the following should be added or reviewed:

- Restrict CORS instead of allowing every origin.
- Use a managed PostgreSQL database and a migration tool such as Alembic.
- Add authentication and authorization for reports, locations, and administrative operations.
- Add automated unit and integration tests.
- Add process management for Uvicorn and the scheduler.
- Configure HTTPS, secrets management, structured logging, and monitoring.
- Add retention policies for sensor and prediction data.
- Validate external API timeouts, rate limits, and availability.
- Replace the simulator with hardware ingestion and calibrate sensor units.
- Retrain models using real historical readings and monitor forecast error over time.

## 19. Replacement Boundary for Real Hardware

The intended hardware integration point is `backend/app/simulator/sensor_simulator.py`.

A real implementation should preserve the output contract expected by `ingest_reading()`:

1. Return the same sensor field names and units.
2. Run the same validation rules.
3. Compute AQI using the shared AQI engine.
4. Store readings through the existing SQLAlchemy models.
5. Update sensor status and last-seen timestamps.

Keeping that boundary stable allows the dashboard, API, reporting, alerting, and forecasting layers to remain unchanged while the data source changes.