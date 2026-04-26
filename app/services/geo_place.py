"""Resolve city, state, and county for map viewport center via NWS (US only)."""

from __future__ import annotations

import os
from typing import Any, Optional

import httpx

NWS_USER_AGENT = os.environ.get(
    "NWS_USER_AGENT",
    "WeatherRadar/1.0 (https://github.com/weather; contact: weather@localhost)",
)


async def resolve_viewport_place(client: httpx.AsyncClient, lat: float, lon: float) -> dict[str, Any]:
    if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        raise ValueError("Invalid coordinates")

    headers = {"User-Agent": NWS_USER_AGENT, "Accept": "application/geo+json, application/ld+json"}
    pr = await client.get(
        f"https://api.weather.gov/points/{lat},{lon}",
        headers=headers,
        timeout=12.0,
    )
    if pr.status_code == 404:
        return {"ok": False, "error": "outside_nws", "lat": lat, "lon": lon}

    pr.raise_for_status()
    props = pr.json().get("properties") or {}

    rel = props.get("relativeLocation") or {}
    rp = (rel.get("properties") or {}) if isinstance(rel, dict) else {}
    city: Optional[str] = rp.get("city") if isinstance(rp.get("city"), str) else None
    state: Optional[str] = rp.get("state") if isinstance(rp.get("state"), str) else None

    county_name: Optional[str] = None
    c_url = props.get("county")
    if isinstance(c_url, str) and c_url.startswith("http"):
        cr = await client.get(c_url, headers=headers, timeout=10.0)
        if cr.status_code == 200:
            cprops = cr.json().get("properties") or {}
            raw = cprops.get("name")
            if isinstance(raw, str):
                county_name = raw

    return {
        "ok": True,
        "city": city,
        "state": state,
        "county": county_name,
        "lat": lat,
        "lon": lon,
    }
