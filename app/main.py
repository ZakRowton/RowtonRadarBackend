import time
import httpx
from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware

from datetime import UTC, datetime

from app.models import (
    IngestResponse,
    RadarFramesResponse,
    RainViewerFramesListResponse,
    S3IngestRequest,
    WisScoreRequest,
    WisScoreResponse,
)
from app.services.alerts import fetch_active_alerts_geojson
from app.services.nexrad import queue_nexrad_ingest
from app.services.rainviewer import fetch_merged_radar_frames
from app.services.tiles import build_recent_frames, generate_tile_png
from app.services.wis import compute_wis_score
from app.services.forecast_aggregate import aggregate_forecast
from app.services.forecast_panel import build_forecast_panel
from app.services.geo_place import resolve_viewport_place

app = FastAPI(title="WeatherRadar Backend", version="0.1.0")

# Cache Mesonet tms.json (saves a cross-origin round-trip and reduces cold-start latency for the app).
_tms_cache: dict[str, object] = {"saved_at": 0.0, "payload": None}
_TMS_TTL_SEC = 90.0

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/ingest/nexrad/s3-event", response_model=IngestResponse)
def ingest_nexrad_s3_event(payload: S3IngestRequest) -> IngestResponse:
    if not payload.records:
        raise HTTPException(status_code=400, detail="records cannot be empty")

    for record in payload.records:
        queue_nexrad_ingest(record)

    return IngestResponse(
        accepted=len(payload.records),
        queued=len(payload.records),
        detail="Records accepted and queued for processing.",
    )


@app.get("/tiles/{product}/{timestamp}/{z}/{x}/{y}.png")
def get_tile(product: str, timestamp: str, z: int, x: int, y: int) -> Response:
    if product not in {"reflectivity", "velocity"}:
        raise HTTPException(status_code=404, detail="Unknown product")
    png = generate_tile_png(product, timestamp, z, x, y)
    return Response(content=png, media_type="image/png")


@app.get("/alerts/active")
async def alerts_active() -> dict:
    return await fetch_active_alerts_geojson()


@app.get("/forecast/aggregated")
async def forecast_aggregated(lat: float, lon: float) -> dict:
    """
    Averaged snapshot: NWS (US, no key) + OpenWeatherMap when OPENWEATHERMAP_API_KEY is set.
    """
    try:
        out = await aggregate_forecast(lat, lon)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {
        "temperature_f": out.temperature_f,
        "wind_mph": out.wind_mph,
        "relative_humidity": out.relative_humidity,
        "short_description": out.short_description,
        "provider_count": out.provider_count,
        "sources": out.sources,
    }


@app.get("/forecast/panel")
async def forecast_panel(lat: float, lon: float) -> dict:
    """10-day + hourly + sun times + conditions (NWS US grid; OWM adds pressure when configured)."""
    try:
        async with httpx.AsyncClient(follow_redirects=True) as client:
            return await build_forecast_panel(client, lat, lon)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.get("/geo/viewport-place")
async def viewport_place(lat: float, lon: float) -> dict:
    """City, state, county for map center (NWS points + county zone; US coverage)."""
    try:
        async with httpx.AsyncClient(follow_redirects=True) as client:
            return await resolve_viewport_place(client, lat, lon)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/wis/score", response_model=WisScoreResponse)
def wis_score(payload: WisScoreRequest) -> WisScoreResponse:
    severity_weight, estimated_population, wis_score_value = compute_wis_score(
        severity=payload.severity,
        geometry_geojson=payload.geometry,
    )
    return WisScoreResponse(
        severity_weight=severity_weight,
        estimated_population=estimated_population,
        wis_score=wis_score_value,
    )


@app.get("/radar/frames/{product}", response_model=RadarFramesResponse)
def radar_frames(product: str) -> RadarFramesResponse:
    if product not in {"reflectivity", "velocity"}:
        raise HTTPException(status_code=404, detail="Unknown product")
    return RadarFramesResponse(product=product, frames=build_recent_frames(product))


@app.get("/radar/rainviewer-frames", response_model=RainViewerFramesListResponse)
async def radar_rainviewer_frames() -> RainViewerFramesListResponse:
    """
    Past + nowcast from RainViewer weather-maps.json, merged, oldest first.
    """
    try:
        frames = await fetch_merged_radar_frames()
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    return RainViewerFramesListResponse(
        generated_at=datetime.now(tz=UTC).isoformat(),
        frame_count=len(frames),
        frames=frames,
    )


@app.get("/radar/mesonet-tms")
async def mesonet_tms() -> dict:
    now = time.time()
    cached = _tms_cache.get("payload")
    if cached and (now - float(_tms_cache.get("saved_at", 0))) < _TMS_TTL_SEC:
        return dict(cached)  # type: ignore[arg-type]
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            res = await client.get("https://mesonet.agron.iastate.edu/json/tms.json")
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"TMS fetch failed: {exc}") from exc
    if res.status_code >= 400:
        raise HTTPException(status_code=res.status_code, detail="TMS unavailable")
    data = res.json()
    _tms_cache["saved_at"] = now
    _tms_cache["payload"] = data
    return data


@app.get("/proxy/rainviewer/{tile_path:path}")
async def proxy_rainviewer_tile(tile_path: str) -> Response:
    """
    Same-origin proxy for RainViewer tiles to avoid browser ORB/CORS blocking.
    """
    safe_path = tile_path.lstrip("/")
    if ".." in safe_path:
        raise HTTPException(status_code=400, detail="Invalid tile path")
    upstream_url = f"https://tilecache.rainviewer.com/{safe_path}"

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            upstream = await client.get(upstream_url)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Upstream fetch failed: {exc}") from exc

    if upstream.status_code >= 400:
        raise HTTPException(status_code=upstream.status_code, detail="Upstream tile unavailable")

    content_type = upstream.headers.get("content-type", "image/png")
    cache_control = upstream.headers.get("cache-control", "public, max-age=60")
    return Response(
        content=upstream.content,
        media_type=content_type,
        headers={"Cache-Control": cache_control},
    )


@app.get("/proxy/mesonet/layer/{layername:path}/{z}/{x}/{y}.png")
async def proxy_mesonet_layer_tile(layername: str, z: int, x: int, y: int) -> Response:
    upstream_url = (
        "https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/"
        f"{layername}/{z}/{x}/{y}.png"
    )
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            upstream = await client.get(upstream_url)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Upstream fetch failed: {exc}") from exc

    if upstream.status_code >= 400:
        raise HTTPException(status_code=upstream.status_code, detail="Upstream tile unavailable")

    return Response(
        content=upstream.content,
        media_type=upstream.headers.get("content-type", "image/png"),
        headers={"Cache-Control": upstream.headers.get("cache-control", "public, max-age=60")},
    )
