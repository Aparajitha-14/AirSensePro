"""What the report files and the report email share: colours, words and numbers."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from ..config import settings
from ..thresholds import readable

BRAND = "AirSensePro"
ASSETS = Path(__file__).resolve().parent.parent / "assets"

GROUND, PANEL, TILE, RULE = "#dddee0", "#ffffff", "#f3f4f6", "#e3e5e9"
INK, INK_2, NAVY, VIOLET = "#0a1429", "#566072", "#0b1430", "#5b21f5"

# category -> (key, colour, soft tint used behind text)
LEVELS = {
    "Good": ("good", "#1fb573", "#97dbbd"),
    "Moderate": ("moderate", "#f0b400", "#f8dc88"),
    "Unhealthy for Sensitive Groups": ("sensitive", "#fb7f24", "#fdc298"),
    "Unhealthy": ("unhealthy", "#ee3f46", "#f7a4a7"),
    "Very Unhealthy": ("very", "#9147ff", "#cba7ff"),
    "Hazardous": ("hazardous", "#96143f", "#dba9b9"),
}
STATUSES = {
    "WITHIN_GUIDELINE": ("Within limit", "#1fb573"),
    "NEAR_GUIDELINE": ("Near limit", "#f0b400"),
    "ABOVE_GUIDELINE": ("Above limit", "#fb7f24"),
    "CRITICAL": ("Critical", "#ee3f46"),
}
NO_LIMIT = ("No limit set", "#9aa3b2")


def local_time(value) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ZoneInfo(settings.timezone))


def hour(value) -> str:
    dt = local_time(value)
    return dt.strftime("%I %p").lstrip("0").lower() if dt else "-"


def date_and_time(value) -> str:
    dt = local_time(value)
    return f"{dt.day} {dt:%b %Y}, {dt.strftime('%I:%M %p').lstrip('0').lower()}"


def number(value) -> str:
    return "-" if value is None else readable(value)


def headline(category: str, place: str, indoor: bool) -> str:
    where = "indoor air" if indoor else "air"
    if category == "Unhealthy for Sensitive Groups":
        return f"{where.capitalize()} is unhealthy for sensitive groups" + ("" if indoor else f" in {place}")
    return f"{category} {where}".capitalize() + ("" if indoor else f" in {place}")


def summarise(context: dict) -> dict:
    """Everything the email and the files say about a report, worked out once."""
    params = [p for p in context.get("parameters", []) if p.get("value") is not None]
    limited = [p for p in params if p.get("guideline_value")]
    limited.sort(key=lambda p: p["value"] / p["guideline_value"], reverse=True)
    measured = local_time(context.get("measured_at") or context["generated_at"])
    # A device can be offline when its report is requested. Its last reading is
    # still worth sending, but not as "now", and not as the base of a forecast.
    recent = datetime.now(timezone.utc) - measured < timedelta(hours=1)
    preds = (context.get("predictions") or []) if recent else []
    advice = (context.get("recommendations") or []) if recent else []
    within = sum(p["status"] in ("WITHIN_GUIDELINE", "NEAR_GUIDELINE") for p in limited)
    over = len(limited) - within
    indoor = context.get("indoor", False)
    worst = max(preds, key=lambda p: p["predicted_aqi"]) if preds else None
    best = min(preds, key=lambda p: p["predicted_aqi"]) if preds else None
    return {
        "aqi": round(context["current_aqi"] or 0),
        "aqi_label": ("Indoor AQI" if indoor else "AQI now") if recent else "Last measured AQI",
        "title": headline(context["category"], context["place"], indoor),
        "lead": (advice[0] if advice else "") if recent else "This sensor is not reporting. These are its last readings.",
        "advice": advice,
        "limited": limited,
        "others": [p for p in params if not p.get("guideline_value")],
        "within": within,
        "readings_title": ("Every reading is within its limit" if over == 0 else
                           f'{over} of {len(limited)} readings {"is above its" if over == 1 else "are above their"} limit'),
        "preds": preds,
        "worst": worst,
        "best": best,
        "forecast_line": (f'Worst at {hour(worst["forecast_timestamp"])} with AQI {round(worst["predicted_aqi"])}. '
                          f'Cleanest at {hour(best["forecast_timestamp"])} with AQI {round(best["predicted_aqi"])}.') if preds else "",
        "measured": measured,
        "recent": recent,
    }
