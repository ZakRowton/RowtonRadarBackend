import httpx

NWS_ALERTS_URL = "https://api.weather.gov/alerts/active"


async def fetch_active_alerts_geojson() -> dict:
    headers = {"User-Agent": "WeatherRadar/1.0 (weather ops platform)"}
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(NWS_ALERTS_URL, headers=headers)
        response.raise_for_status()
        return response.json()
