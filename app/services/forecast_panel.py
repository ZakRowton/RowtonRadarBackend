"""
Rich forecast panel: NWS grid forecast + hourly (US), optional OpenWeatherMap pressure.
Sunrise/sunset from NWS point astronomicalData (local offset in ISO strings).
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Optional

import httpx

NWS_USER_AGENT = os.environ.get(
    "NWS_USER_AGENT",
    "WeatherRadar/1.0 (https://github.com/weather; contact: weather@localhost)",
)
OWM_KEY = os.environ.get("OPENWEATHERMAP_API_KEY", "")


def _temp_f(period: dict[str, Any]) -> Optional[float]:
    t = period.get("temperature")
    if t is None:
        return None
    unit = str(period.get("temperatureUnit") or "F").upper()
    val = float(t)
    if unit == "C":
        return val * 9.0 / 5.0 + 32.0
    return val


def _humidity_val(h: Any) -> Optional[float]:
    if h is None:
        return None
    if isinstance(h, dict):
        v = h.get("value")
        return float(v) if v is not None else None
    if isinstance(h, (int, float)):
        return float(h)
    return None


async def build_forecast_panel(client: httpx.AsyncClient, lat: float, lon: float) -> dict[str, Any]:
    if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        raise ValueError("Invalid coordinates")

    headers = {"User-Agent": NWS_USER_AGENT, "Accept": "application/geo+json, application/ld+json"}

    pr = await client.get(
        f"https://api.weather.gov/points/{lat},{lon}",
        headers=headers,
        timeout=15.0,
    )
    if pr.status_code == 404:
        raise ValueError("Outside NWS coverage (US locations only).")
    pr.raise_for_status()
    pdata = pr.json()
    props = pdata.get("properties") or {}

    f_url = props.get("forecast")
    fh_url = props.get("forecastHourly")
    if not f_url or not fh_url:
        raise ValueError("NWS response missing forecast URLs")

    rel = props.get("relativeLocation") or {}
    rel_props = (rel.get("properties") or {}) if isinstance(rel, dict) else {}
    city = rel_props.get("city")
    state = rel_props.get("state")
    place = ", ".join(str(x) for x in (city, state) if x) if (city or state) else None

    time_zone = props.get("timeZone") or "UTC"
    astro = props.get("astronomicalData") or {}
    sunrise = astro.get("sunrise")
    sunset = astro.get("sunset")

    fr, fh = await asyncio.gather(
        client.get(f_url, headers=headers, timeout=20.0),
        client.get(fh_url, headers=headers, timeout=20.0),
    )

    if fr.status_code >= 400:
        raise ValueError(f"NWS forecast HTTP {fr.status_code}")
    if fh.status_code >= 400:
        raise ValueError(f"NWS hourly HTTP {fh.status_code}")

    fd = fr.json()
    hd = fh.json()
    f_periods = (fd.get("properties") or {}).get("periods") or []
    h_periods = (hd.get("properties") or {}).get("periods") or []

    daily: list[dict[str, Any]] = []
    for i, p in enumerate(f_periods):
        if not isinstance(p, dict):
            continue
        if not p.get("isDaytime"):
            continue
        high = _temp_f(p)
        low: Optional[float] = None
        if i + 1 < len(f_periods):
            nxt = f_periods[i + 1]
            if isinstance(nxt, dict) and not nxt.get("isDaytime"):
                low = _temp_f(nxt)
        st = str(p.get("startTime") or "")
        daily.append(
            {
                "name": p.get("name"),
                "date": st[:10] if len(st) >= 10 else None,
                "high_f": high,
                "low_f": low,
                "short_forecast": p.get("shortForecast"),
                "wind": p.get("windSpeed"),
            }
        )
        if len(daily) >= 10:
            break

    hourly: list[dict[str, Any]] = []
    for p in h_periods[:48]:
        if not isinstance(p, dict):
            continue
        hourly.append(
            {
                "start_time": p.get("startTime"),
                "temp_f": _temp_f(p),
                "humidity": _humidity_val(p.get("relativeHumidity")),
                "wind": p.get("windSpeed"),
                "short_forecast": p.get("shortForecast"),
            }
        )

    h0 = h_periods[0] if h_periods and isinstance(h_periods[0], dict) else {}
    current_temp = _temp_f(h0) if h0 else None
    current_humidity = _humidity_val(h0.get("relativeHumidity")) if h0 else None
    current_wind = h0.get("windSpeed") if h0 else None

    today_high: Optional[float] = None
    today_low: Optional[float] = None
    if h_periods:
        st0 = str((h_periods[0] or {}).get("startTime") or "")
        if len(st0) >= 10:
            day_key = st0[:10]
            slot_temps: list[float] = []
            for p in h_periods:
                if not isinstance(p, dict):
                    continue
                st = str(p.get("startTime") or "")
                if len(st) >= 10 and st[:10] == day_key:
                    tv = _temp_f(p)
                    if tv is not None:
                        slot_temps.append(tv)
            if slot_temps:
                today_high = max(slot_temps)
                today_low = min(slot_temps)
    if today_high is None and daily:
        today_high = daily[0].get("high_f")
        today_low = daily[0].get("low_f")

    pressure_mb: Optional[float] = None
    pressure_inhg: Optional[float] = None
    owm_desc: Optional[str] = None
    if OWM_KEY:
        try:
            ow = await client.get(
                f"https://api.openweathermap.org/data/2.5/weather?lat={lat}&lon={lon}&appid={OWM_KEY}&units=imperial",
                timeout=12.0,
            )
            if ow.status_code == 200:
                d = ow.json()
                main = d.get("main") or {}
                prs = main.get("pressure")
                if prs is not None:
                    pressure_mb = float(prs)
                    pressure_inhg = round(pressure_mb * 0.029529983071445, 2)
                if current_temp is None and main.get("temp") is not None:
                    current_temp = float(main["temp"])
                if current_humidity is None and main.get("humidity") is not None:
                    current_humidity = float(main["humidity"])
                if current_wind is None:
                    wspd = (d.get("wind") or {}).get("speed")
                    if wspd is not None:
                        current_wind = f"{wspd} mph"
                wx = d.get("weather") or []
                if wx and isinstance(wx[0], dict):
                    owm_desc = str(wx[0].get("description") or "")
        except Exception:
            pass

    f0 = f_periods[0] if f_periods and isinstance(f_periods[0], dict) else {}
    narrative = str(f0.get("shortForecast") or f0.get("detailedForecast") or "").strip() or None

    return {
        "place": place,
        "time_zone": time_zone,
        "sunrise": sunrise,
        "sunset": sunset,
        "current_temp_f": round(current_temp, 1) if current_temp is not None else None,
        "today_high_f": round(today_high, 1) if today_high is not None else None,
        "today_low_f": round(today_low, 1) if today_low is not None else None,
        "humidity": round(current_humidity, 0) if current_humidity is not None else None,
        "wind": current_wind,
        "pressure_mb": pressure_mb,
        "pressure_inhg": pressure_inhg,
        "short_description": narrative or owm_desc or "—",
        "daily": daily,
        "hourly": hourly,
    }
