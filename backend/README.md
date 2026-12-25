# Forecast API

Start `uvicorn backend.main:app` from the project root. The startup hook loads and validates `models/station_profile.json` once. A missing or malformed profile prevents startup. `METRO_MODEL_PATH` can point to another compatible JSON file.

| Endpoint | Purpose |
|---|---|
| GET /health | Loaded model status, station count and historical data file presence |
| GET /api/stations | Historical hourly average and volume category for each station |
| POST /api/predict/single | Station, ISO date and local hour → estimate, relative boarding level and calibrated range |
| POST /api/predict/forecast | Station and ISO date → 24 hours of entries and estimated exits, peak and daily total |

The API preserves legacy observation fields for older clients. Historical weekly profiles use station, weekday and hour only. An explicitly supplied midnight observation overrides that hour of the day forecast. Exit counts are a separate training-period historical estimate. Reported evaluation metrics concern boardings.

The public dashboard applies a same-origin script policy. Interactive API docs use external documentation assets. Rate limits are keyed by client address using process-local storage. Logs keep internal exceptions server-side.
