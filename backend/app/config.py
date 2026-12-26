"""
Central configuration for the AQI system backend.
Reads from environment variables (see .env.example) with sane local defaults
so the whole stack runs out-of-the-box for evaluation/demo purposes.
"""
import os
from pathlib import Path
from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent.parent

# Vercel sets this. There the app folder is read-only, only /tmp can be written,
# and several copies of the backend can run at once, so nothing may be kept in
# local files or in memory between requests.
ON_VERCEL = bool(os.environ.get("VERCEL"))


class Settings(BaseSettings):
    database_url: str = f"sqlite:///{BASE_DIR / 'data' / 'aqi.db'}"

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "aqi-system@example.com"
    email_provider: str = "smtp"
    brevo_api_key: str = ""
    brevo_api_base: str = "https://api.brevo.com/v3/smtp/email"
    email_from_name: str = "AirSensePro Reports"

    external_aqi_api_base: str = "https://air-quality-api.open-meteo.com/v1/air-quality"
    external_geocode_api_base: str = "https://geocoding-api.open-meteo.com/v1/search"
    external_weather_api_base: str = "https://api.open-meteo.com/v1/forecast"

    default_location_name: str = "Electronic City"
    default_location_lat: float = 13.2929583
    default_location_lon: float = 77.5431463

    # Used for times written in report emails
    timezone: str = "Asia/Kolkata"

    model_dir: str = str(BASE_DIR / "data" / "models")

    class Config:
        env_file = ".env"
        extra = "ignore"
        protected_namespaces = ("settings_",)


settings = Settings()

# SQLAlchemy only knows the longer name, some providers still hand out the short one
if settings.database_url.startswith("postgres://"):
    settings.database_url = settings.database_url.replace("postgres://", "postgresql://", 1)

if ON_VERCEL:
    if not settings.database_url.startswith("postgresql"):
        raise RuntimeError("DATABASE_URL is missing. On Vercel the backend needs a Postgres database, "
                           "for example Neon from the project's Storage tab.")
    REPORTS_DIR = Path("/tmp/reports")
else:
    (BASE_DIR / "data").mkdir(parents=True, exist_ok=True)
    Path(settings.model_dir).mkdir(parents=True, exist_ok=True)
    REPORTS_DIR = Path(settings.model_dir).parent / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
