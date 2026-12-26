"""
External API Integration (Sections 36-38).

For locations without a physical sensor, resolves the place name via
Open-Meteo's free geocoding API and fetches live air-quality + weather
data from Open-Meteo's Air Quality API. No API key is required, so this
works out of the box; swap in a different provider (IQAir, WAQI, Google
Air Quality) by changing only this file.
"""
import httpx
from collections import defaultdict
from datetime import date, timedelta
from ..config import settings
from ..aqi_engine import calculate_aqi


async def suggest_places(query: str, count: int = 7):
    """Type-ahead results for the search box (matches prefixes from 3 letters)."""
    async with httpx.AsyncClient(timeout=6) as client:
        resp = await client.get(settings.external_geocode_api_base,
                                params={"name": query, "count": count, "language": "en"})
        resp.raise_for_status()
        results = resp.json().get("results") or []
    fields = ("id", "name", "admin1", "country", "latitude", "longitude", "population", "feature_code")
    return [{f: r.get(f) for f in fields} for r in results]


async def geocode_location(query: str):
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(settings.external_geocode_api_base, params={"name": query, "count": 1})
        resp.raise_for_status()
        data = resp.json()
        results = data.get("results")
        if not results:
            return None
        r = results[0]
        return {
            "name": f"{r['name']}, {r.get('admin1', r.get('country', ''))}".strip(", "),
            "latitude": r["latitude"], "longitude": r["longitude"],
        }


async def fetch_external_air_quality(latitude: float, longitude: float):
    params = {
        "latitude": latitude, "longitude": longitude,
        "current": "pm2_5,pm10,carbon_monoxide,ozone,nitrogen_dioxide,sulphur_dioxide",
        "timezone": "auto",
    }
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(settings.external_aqi_api_base, params=params)
        resp.raise_for_status()
        data = resp.json()

    current = data.get("current", {})
    pm25 = current.get("pm2_5")
    pm10 = current.get("pm10")
    co_ug_m3 = current.get("carbon_monoxide")  # µg/m³ from this API
    co_ppm = (co_ug_m3 / 1145) if co_ug_m3 is not None else None  # rough µg/m³ -> ppm conversion

    aqi_result = calculate_aqi(pm25=pm25, pm10=pm10, co=co_ppm)

    return {
        "pm25": pm25, "pm10": pm10, "co": co_ppm,
        "ozone": current.get("ozone"), "no2": current.get("nitrogen_dioxide"),
        "so2": current.get("sulphur_dioxide"),
        "computed_aqi": aqi_result.aqi,
        "source": "External API (Open-Meteo)",
        "raw_time": current.get("time"),
    }


async def fetch_external_weather(latitude: float, longitude: float):
    params = {
        "latitude": latitude, "longitude": longitude,
        "current": "temperature_2m,relative_humidity_2m,surface_pressure,wind_speed_10m",
        "timezone": "auto",
    }
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(settings.external_weather_api_base, params=params)
        resp.raise_for_status()
        current = resp.json().get("current", {})

    return {
        "temperature": current.get("temperature_2m"),
        "humidity": current.get("relative_humidity_2m"),
        "pressure": current.get("surface_pressure"),
        "wind_speed": current.get("wind_speed_10m"),
        "weather_time": current.get("time"),
    }


async def fetch_weekly_aqi(latitude: float, longitude: float):
    params = {
        "latitude": latitude, "longitude": longitude,
        "hourly": "pm2_5,pm10",
        "forecast_days": 7,
        "timezone": "auto",
    }
    async with httpx.AsyncClient(timeout=15) as client:
        resp = await client.get(settings.external_aqi_api_base, params=params)
        resp.raise_for_status()
        hourly = resp.json().get("hourly", {})

    daily_values = defaultdict(lambda: {"pm25": [], "pm10": []})
    for timestamp, pm25, pm10 in zip(
        hourly.get("time", []), hourly.get("pm2_5", []), hourly.get("pm10", [])
    ):
        day = timestamp.split("T", 1)[0]
        if pm25 is not None:
            daily_values[day]["pm25"].append(pm25)
        if pm10 is not None:
            daily_values[day]["pm10"].append(pm10)

    points = []
    for day in sorted(daily_values):
        values = daily_values[day]
        pm25 = sum(values["pm25"]) / len(values["pm25"]) if values["pm25"] else None
        pm10 = sum(values["pm10"]) / len(values["pm10"]) if values["pm10"] else None
        points.append({"date": day, "aqi": calculate_aqi(pm25=pm25, pm10=pm10, co=None).aqi})

    # Open-Meteo can return a shorter air-quality horizon for some locations.
    # Keep the comparison shape stable while identifying the extrapolated tail.
    if points:
        last_date = date.fromisoformat(points[-1]["date"])
        while len(points) < 7:
            last_date += timedelta(days=1)
            points.append({"date": last_date.isoformat(), "aqi": points[-1]["aqi"], "estimated": True})
    return points
