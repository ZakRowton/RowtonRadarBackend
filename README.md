# RowtonRadarBackend

FastAPI backend for radar and forecast aggregation endpoints.

## Environment

Copy `.env.example` to `.env` and set values:

- `OPENWEATHERMAP_API_KEY`: optional; enables OpenWeatherMap in aggregated forecast.
- `NWS_USER_AGENT`: recommended identifier for api.weather.gov requests.

## Local Docker Run

```bash
cp .env.example .env
docker compose up --build -d
```

Backend will be available at `http://localhost:8000`.

## Hostinger One-Click Docker Deployment

1. Push this repo to GitHub.
2. In Hostinger Docker Manager, create a new app from this repository.
3. Select `docker-compose.yml` from repo root.
4. Add env vars from `.env.example` in Hostinger (or upload a `.env` file).
5. Deploy.

## Useful Commands

```bash
python -m venv .venv
. .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```
