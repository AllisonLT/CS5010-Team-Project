"""Local-only ML inference HTTP interface for Smart Cold Storage Monitor."""
from __future__ import annotations

from functools import lru_cache
import logging

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
import math

from cold_storage_ml.inference import ForecastRequest, ForecastService, artifact_root
from cold_storage_ml.alert_policy import AlertRegistry
from cold_storage_ml.audit import AuditedRoute, audit_lifespan
from cold_storage_ml.shelf_life import ShelfLifeRequest, estimate_shelf_life
from cold_storage_ml.quality_inference import (
    QualityInputError, QualityModelUnavailable, QualityPredictionError,
    QualityRequest, QualityService, quality_artifact_path,
)
from cold_storage_ml.remaining_life_inference import (
    RemainingLifeRequest, RemainingLifeService, remaining_life_artifact_path,
)
from cold_storage_ml.product_inference import (
    ProductInputError, ProductModelUnavailable, ProductPredictionError,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="Smart Cold Storage Monitor ML", version="0.1.0", lifespan=audit_lifespan)
audited = APIRouter(route_class=AuditedRoute)
alerts = AlertRegistry(clear_after=3)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if getattr(request.scope.get("route"), "name", None) not in ("predict_quality", "predict_remaining_life"):
        return await request_validation_exception_handler(request, exc)
    # Do not echo histories or non-JSON NaN/Infinity values in product-model errors.
    return JSONResponse(status_code=422, content={"detail": [
        {key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()
    ]})


class HealthResponse(BaseModel):
    status: str
    service: str


@app.get("/api/v1/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="ml")


@lru_cache(maxsize=1)
def get_service() -> ForecastService:
    return ForecastService(artifact_root())


def _predict(payload: ForecastRequest) -> dict:
    try:
        return get_service().forecast(payload)
    except (FileNotFoundError, OSError) as exc:
        raise HTTPException(status_code=503, detail="Forecast artifacts unavailable") from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class CurrentTemperatureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sensor_id: str = Field(min_length=1)
    temperature: float
    threshold: float

    @field_validator("temperature", "threshold")
    @classmethod
    def finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Temperature and threshold must be finite")
        return value


@audited.post("/api/v1/alerts/current")
def current_alert(payload: CurrentTemperatureRequest, request: Request) -> dict:
    """Stateless immediate threshold check: works even if models are unavailable."""
    active = payload.temperature >= payload.threshold
    request.state.audit_details = {"sensorId": payload.sensor_id[:128], "thresholdC": payload.threshold}
    if active:
        request.state.audit_warning = {"level": "current_violation"}
    return {"sensor_id": payload.sensor_id, "temperature": payload.temperature,
            "threshold": payload.threshold, "currently_above_threshold": active,
            "severity": "current_violation" if active else "clear"}


@app.get("/api/v1/ready")
def ready() -> dict:
    try:
        get_service()
    except (FileNotFoundError, OSError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=503, detail="Forecast artifacts are not ready") from exc
    return {"status": "ready", "horizons_minutes": [15, 30, 60]}


def _forecast_audit_details(payload: ForecastRequest) -> dict:
    return {"sensorId": payload.sensor_id[:128], "thresholdC": payload.threshold,
            "horizonsMinutes": payload.horizons_minutes}


@audited.post("/api/v1/predictions/temperature")
def predict_temperature(payload: ForecastRequest, request: Request) -> dict:
    """Stateless prediction; safe for repeated historical simulations."""
    request.state.audit_details = _forecast_audit_details(payload)
    forecast = _predict(payload)
    crossings = [p["horizon_minutes"] for p in forecast["predictions"] if p["predicted_threshold_crossing"]]
    if forecast["currently_above_threshold"] or crossings:
        request.state.audit_warning = {"currentlyAboveThreshold": forecast["currently_above_threshold"],
                                       "crossingHorizonsMinutes": crossings}
    return forecast


@audited.post("/api/v1/alerts/evaluate")
def evaluate_alert(payload: ForecastRequest, request: Request) -> dict:
    """Stateful local demonstration; backend should persist real alerts."""
    request.state.audit_details = _forecast_audit_details(payload)
    if set(payload.horizons_minutes) != {15, 30, 60}:
        raise HTTPException(status_code=422, detail="Alert evaluation requires all three horizons")
    forecast = _predict(payload)
    try:
        status = alerts.process(forecast)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if status["event"] in {"raised", "escalated"}:
        request.state.audit_warning = {"level": status["severity"], "event": status["event"]}
    return {"forecast": forecast, "alert": status}


@audited.post("/api/v1/predictions/shelf-life")
def predict_shelf_life(payload: ShelfLifeRequest, request: Request) -> dict:
    request.state.audit_details = {
        "category": payload.category,
        "historyStart": payload.history[0].timestamp,
        "historyEnd": payload.history[-1].timestamp,
    }
    try:
        return estimate_shelf_life(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@lru_cache(maxsize=1)
def get_quality_service() -> QualityService:
    return QualityService(quality_artifact_path())


def _available_quality_service() -> QualityService:
    try:
        return get_quality_service()
    except QualityModelUnavailable as exc:
        logger.exception("Quality artifact is not ready")
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/quality/ready")
def quality_ready() -> dict:
    return _available_quality_service().capabilities()


@audited.post("/api/v1/predictions/quality")
def predict_quality(payload: QualityRequest, request: Request) -> dict:
    request.state.audit_details = {
        "productType": payload.product_id, "historyMinutes": len(payload.history),
        "predictionTask": "quality_classification",
    }
    service = _available_quality_service()
    try:
        result = service.predict(payload)
    except QualityInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except QualityPredictionError as exc:
        logger.exception("Quality estimator failed")
        raise HTTPException(status_code=500, detail="Quality model could not produce a valid prediction") from exc
    request.state.audit_details.update({
        "qualityClass": result["quality_class"], "modelVersion": result["model"]["version"],
        "flags": result["flags"],
    })
    return result


@lru_cache(maxsize=1)
def get_remaining_life_service() -> RemainingLifeService:
    return RemainingLifeService(remaining_life_artifact_path())


def _available_remaining_life_service() -> RemainingLifeService:
    try:
        return get_remaining_life_service()
    except ProductModelUnavailable as exc:
        logger.exception("Remaining-time artifact is not ready")
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/v1/remaining-life/ready")
def remaining_life_ready() -> dict:
    return _available_remaining_life_service().capabilities()


@audited.post("/api/v1/predictions/remaining-life")
def predict_remaining_life(payload: RemainingLifeRequest, request: Request) -> dict:
    request.state.audit_details = {
        "productType": payload.product_id, "historyMinutes": len(payload.history),
        "predictionTask": "beef_time_to_spoiled_label",
    }
    service = _available_remaining_life_service()
    try:
        result = service.predict(payload)
    except ProductInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ProductPredictionError as exc:
        logger.exception("Remaining-time estimator failed")
        raise HTTPException(status_code=500, detail="Remaining-time model could not produce a valid prediction") from exc
    request.state.audit_details.update({
        "estimatedHoursToSpoiledLabel": result["estimated_hours_to_spoiled_label"],
        "modelVersion": result["model"]["version"], "flags": result["flags"],
    })
    return result


app.include_router(audited)
