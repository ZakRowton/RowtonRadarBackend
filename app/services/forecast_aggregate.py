"""
Aggregate forecast from Open-Meteo, Open-Meteo/NWS, and OpenWeatherMap where available.
Averages numeric fields; NWS is US-only and uses api.weather.gov (no key).
Open-Meteo: https://open-meteo.com/ — no API key.
"""

from __future__ import annotations

import asyncio
import os
import statistics
from dataclasses import asdict, dataclass
from typing import Any, Optional

import httpx

NWS_USER_AGENT = os.environ.get(
    "NWS_USER_AGENT",
    "WeatherRadar/1.0 (https://github.com/weather; contact: weather@localhost)",
)
OWM_KEY = os.environ.get("OPENWEATHERMAP_API_KEY", "")


@dataclass
class SourceSnapshot:
    name: str
    temperature_f: Optional[float] = None
    wind_mph: Optional[float] = None
    relative_humidity: Optional[float] = None
    short_description: Optional[str] = None
    ok: bool = False
    error: Optional[str] = None


@dataclass
class AggregatedForecast:
    temperature_f: Optional[float]
    wind_mph: Optional[float]
    relative_humidity: Optional[float]
    short_description: str
    provider_count: int
    sources: list[dict[str, Any]]


def _safe_mean(values: list[float]) -> Optional[float]:
    return round(statistics.mean(values), 1) if values else None


async def _open_meteo(client: httpx.AsyncClient, lat: float, lon: float) -> SourceSnapshot:
    s = SourceSnapshot(name="open-meteo")
    try:
        url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            "&current=temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code"
            "&wind_speed_unit=mph&temperature_unit=fahrenheit"
        )
        r = await client.get(url, timeout=15.0)
        r.raise_for_status()
        d = r.json()
        cur = d.get("current") or {}
        t = cur.get("temperature_2m")
        rh = cur.get("relative_humidity_2m")
        w = cur.get("wind_speed_10m")
        if t is not None:
            s.temperature_f = float(t)
        if rh is not None:
            s.relative_humidity = float(rh)
        if w is not None:
            s.wind_mph = float(w)
        s.ok = t is not None
        s.short_description = f"Code {cur.get('weather_code', '—')}"
    except Exception as e:  # noqa: BLE001
        s.error = str(e)
    return s


async def _openweathermap(client: httpx.AsyncClient, lat: float, lon: float) -> SourceSnapshot:
    s = SourceSnapshot(name="openweathermap")
    if not OWM_KEY:
        s.error = "OPENWEATHERMAP_API_KEY not set"
        return s
    try:
        url = (
            f"https://api.openweathermap.org/data/2.5/weather?lat={lat}&lon={lon}"
            f"&appid={OWM_KEY}&units=imperial"
        )
        r = await client.get(url, timeout=15.0)
        r.raise_for_status()
        d = r.json()
        main = d.get("main") or {}
        wind = d.get("wind") or {}
        w = d.get("weather", [{}])
        t = main.get("temp")
        h = main.get("humidity")
        spd = wind.get("speed")
        if t is not None:
            s.temperature_f = float(t)
        if h is not None:
            s.relative_humidity = float(h)
        if spd is not None:
            s.wind_mph = float(spd)
        s.ok = t is not None
        s.short_description = str((w[0] or {}).get("description", "")) if w else None
    except Exception as e:  # noqa: BLE001
        s.error = str(e)
    return s


async def _nws_point_forecast(client: httpx.AsyncClient, lat: float, lon: float) -> SourceSnapshot:
    s = SourceSnapshot(name="nws-weather-gov")
    try:
        headers = {"User-Agent": NWS_USER_AGENT, "Accept": "application/geo+json"}
        pr = await client.get(
            f"https://api.weather.gov/points/{lat},{lon}",
            headers=headers,
            timeout=12.0,
        )
        if pr.status_code != 200:
            s.error = f"NWS points HTTP {pr.status_code}"
            return s
        pdata = pr.json()
        furl = (pdata.get("properties") or {}).get("forecast")
        if not furl:
            s.error = "No NWS forecast URL"
            return s
        fr = await client.get(furl, headers=headers, timeout=12.0)
        fr.raise_for_status()
        fd = fr.json()
        periods = (fd.get("properties") or {}).get("periods") or []
        if not periods:
            s.error = "NWS empty periods"
            return s
        p0 = periods[0]
        temp = p0.get("temperature")
        unit = p0.get("temperatureUnit", "F")
        if temp is not None and unit and unit.upper() == "F":
            s.temperature_f = float(temp)
        elif temp is not None and unit and unit.upper() == "C":
            s.temperature_f = float(temp) * 9.0 / 5.0 + 32.0
        s.short_description = (p0.get("shortForecast") or p0.get("detailedForecast", ""))[:200]
        s.wind_mph = None
        s.relative_humidity = None
        s.ok = s.temperature_f is not None
    except Exception as e:  # noqa: BLE001
        s.error = str(e)
    return s


async def aggregate_forecast(lat: float, lon: float) -> AggregatedForecast:
    if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        raise ValueError("Invalid coordinates")

    async with httpx.AsyncClient(follow_redirects=True) as client:
        # Must await all three: `await a, b, c` only awaits `a` (tuple of coroutines otherwise).
        om, owm, nws = await asyncio.gather(
            _open_meteo(client, lat, lon),
            _openweathermap(client, lat, lon),
            _nws_point_forecast(client, lat, lon),
        )

    sources = [om, owm, nws]
    temps = [s.temperature_f for s in sources if s.temperature_f is not None and s.ok]
    winds = [s.wind_mph for s in sources if s.wind_mph is not None and s.ok]
    rh = [s.relative_humidity for s in sources if s.relative_humidity is not None and s.ok]

    descs = [s.short_description for s in sources if s.ok and s.short_description]
    short = " · ".join(descs) if descs else "Averaged forecast"

    n_ok = sum(1 for s in sources if s.ok)

    return AggregatedForecast(
        temperature_f=_safe_mean(temps) if temps else None,
        wind_mph=_safe_mean(winds) if winds else None,
        relative_humidity=round(statistics.mean(rh), 0) if len(rh) >= 1 else None,
        short_description=short[:500],
        provider_count=n_ok,
        sources=[asdict(x) for x in sources],
    )
