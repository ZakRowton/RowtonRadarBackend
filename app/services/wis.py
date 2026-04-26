from shapely.geometry import shape

SEVERITY_WEIGHTS = {
    "tornado": 1.0,
    "severe_thunderstorm": 0.7,
    "flash_flood": 0.6,
    "special_weather": 0.3,
}


def estimate_population_for_geometry(geometry_geojson: dict) -> int:
    """
    Placeholder population estimation.
    Replace with census grid intersection for production.
    """
    geom = shape(geometry_geojson)
    area = max(geom.area, 0.0)
    # Area is in degree units if EPSG:4326; this is a coarse proxy for starter scaffolding.
    proxy_density = 15000
    estimated = int(area * proxy_density)
    return max(estimated, 1)


def compute_wis_score(severity: str, geometry_geojson: dict) -> tuple[float, int, float]:
    severity_weight = SEVERITY_WEIGHTS.get(severity, 0.2)
    estimated_population = estimate_population_for_geometry(geometry_geojson)
    normalized_population = min(10.0, estimated_population / 100000)
    wis_score = round(severity_weight * (1 + normalized_population * 9), 2)
    wis_score = min(wis_score, 10.0)
    return severity_weight, estimated_population, wis_score
