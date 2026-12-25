import logging

from fastapi import APIRouter, HTTPException, Request, status
from backend.core.security import limiter
from backend.schemas import (
    SinglePredictionRequest, SinglePredictionResponse,
    ForecastRequest, ForecastResponse
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/predict", tags=["Forecasting"])

@router.post("/single", response_model=SinglePredictionResponse)
@limiter.limit("30/minute")
def predict_single_hour(request: Request, body: SinglePredictionRequest):
    """
    Predict passenger boarding volume for a single station, date, and hour.
    Returns congestion level, confidence interval, and peak-hour flag.
    """
    predictor = request.app.state.predictor
    if body.station not in predictor.station_avg_map:
        raise HTTPException(status_code=400, detail="Unknown station. Use GET /api/stations for valid names.")
    try:
        result = predictor.predict_single(
            station=body.station,
            date_str=str(body.date),
            hour=body.hour,
            exit_count=body.exit_count,
            lag_1h=body.lag_1h,
            lag_2h=body.lag_2h,
            lag_24h=body.lag_24h,
            lag_3h=body.lag_3h
        )
        return result
    except Exception:
        logger.exception("Prediction failed")
        raise HTTPException(status_code=500, detail="Prediction failed. Please try again later.")


@router.post("/forecast", response_model=ForecastResponse)
@limiter.limit("15/minute")
def predict_daily_forecast(request: Request, body: ForecastRequest):
    """
    Generate 24 hourly boarding estimates for a station.
    The weekly profile uses local weekday and hour. An observed midnight count overrides hour zero.
    """
    predictor = request.app.state.predictor
    if body.station not in predictor.station_avg_map:
        raise HTTPException(status_code=400, detail="Unknown station. Use GET /api/stations for valid names.")
    try:
        result = predictor.predict_24h_forecast(
            station=body.station,
            date_str=str(body.date),
            seed_midnight=body.seed_midnight,
            seed_11pm_prev=body.seed_11pm_prev,
            seed_10pm_prev=body.seed_10pm_prev,
            seed_9pm_prev=body.seed_9pm_prev
        )
        return result
    except Exception:
        logger.exception("Forecast failed")
        raise HTTPException(status_code=500, detail="Forecast failed. Please try again later.")

