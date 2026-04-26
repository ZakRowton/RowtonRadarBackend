from typing import Any, Dict, List, Literal

from pydantic import BaseModel, Field


class S3EventRecord(BaseModel):
    bucket: str
    key: str
    product: str = Field(default="reflectivity")
    radar_site: str | None = None
    timestamp: str | None = None


class S3IngestRequest(BaseModel):
    records: List[S3EventRecord]


class IngestResponse(BaseModel):
    accepted: int
    queued: int
    detail: str


class RadarFrame(BaseModel):
    product: str
    timestamp: str
    tile_url_template: str


class RadarFramesResponse(BaseModel):
    product: str
    frames: List[RadarFrame]


class RainViewerFrameInfo(BaseModel):
    """One RainViewer frame from /public/weather-maps.json (path + time)."""

    time_unix: int
    path: str
    source: Literal["past", "nowcast"]


class RainViewerFramesListResponse(BaseModel):
    """Merged past + nowcast, oldest first."""

    generated_at: str
    frame_count: int
    frames: List[RainViewerFrameInfo]


class WisScoreRequest(BaseModel):
    severity: Literal["tornado", "severe_thunderstorm", "flash_flood", "special_weather"]
    geometry: Dict[str, Any]


class WisScoreResponse(BaseModel):
    severity_weight: float
    estimated_population: int
    wis_score: float
