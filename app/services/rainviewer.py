import time
from typing import List

import httpx

from app.models import RainViewerFrameInfo

_WEATHER_MAPS_URL = "https://api.rainviewer.com/public/weather-maps.json"
_CACHE: dict[str, object] = {"at": 0.0, "data": None}
_TTL_SEC = 45.0


async def fetch_merged_radar_frames() -> List[RainViewerFrameInfo]:
    now = time.time()
    if _CACHE.get("data") and (now - float(_CACHE.get("at", 0))) < _TTL_SEC:
        return _CACHE["data"]  # type: ignore[return-value]

    try:
        async with httpx.AsyncClient(timeout=12) as client:
            res = await client.get(_WEATHER_MAPS_URL)
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Weather maps fetch failed: {exc}") from exc
    if res.status_code >= 400:
        raise RuntimeError("Weather maps unavailable")
    j = res.json()
    radar = (j or {}).get("radar") or {}
    past = radar.get("past") or []
    nowcast = radar.get("nowcast") or []

    merged: list[RainViewerFrameInfo] = []
    for item in past:
        if not isinstance(item, dict) or "time" not in item or "path" not in item:
            continue
        merged.append(
            RainViewerFrameInfo(
                time_unix=int(item["time"]),
                path=str(item["path"]).lstrip("/"),
                source="past",
            )
        )
    for item in nowcast:
        if not isinstance(item, dict) or "time" not in item or "path" not in item:
            continue
        merged.append(
            RainViewerFrameInfo(
                time_unix=int(item["time"]),
                path=str(item["path"]).lstrip("/"),
                source="nowcast",
            )
        )
    merged.sort(key=lambda f: f.time_unix)
    seen: set[tuple[int, str]] = set()
    unique: list[RainViewerFrameInfo] = []
    for f in merged:
        k = (f.time_unix, f.path)
        if k in seen:
            continue
        seen.add(k)
        unique.append(f)
    _CACHE["at"] = now
    _CACHE["data"] = unique
    return unique
