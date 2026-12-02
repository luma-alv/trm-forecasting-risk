"""HTTP API over the production forecast.

Serving depends only on ``trm_forecast.predict``: it never trains, downloads or imports the
sandbox. The daily batch writes the forecast file; this API only reads it. Every response is
``{"data": {...}}``; errors are ``{"detail": "..."}`` in Spanish, shown as is by the app.

Run with ``uv run uvicorn api:app --app-dir 03-serving``.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query

from trm_forecast.paths import load_config
from trm_forecast.predict import forecast_summary, load_forecast, settlement_plan

NOT_READY = "El pronóstico de hoy aún no está listo. Intenta de nuevo en unos minutos."

app = FastAPI(title="TRM Forecast API", version="1.0.0")
router = APIRouter(prefix="/api")
config = load_config()
MAX_WINDOW_DAYS = max(config["evaluation"]["horizons"])


def _forecast() -> dict:
    try:
        return load_forecast()
    except FileNotFoundError as exc:
        raise HTTPException(503, NOT_READY) from exc


@router.get("/health")
def health() -> dict:
    return {"data": {"status": "ok"}}


@router.get("/forecast")
def get_forecast() -> dict:
    """TRM history, simulated ranges for the next business days and market insights."""
    return {"data": {"forecast": forecast_summary(_forecast(), config["serving"]["sample_paths"])}}


@router.get("/settlement")
def get_settlement(
    operation: Literal["import", "export"],
    usd_amount: float = Query(gt=0, le=config["serving"]["max_usd_amount"]),
    window_days: int = Query(ge=1, le=MAX_WINDOW_DAYS),
) -> dict:
    """Recommended settlement day and the COP outcome of each day in the window."""
    plan = settlement_plan(
        _forecast(), operation, usd_amount, window_days, config["trajectories"]["min_edge"]
    )
    return {"data": {"settlement": plan}}


app.include_router(router)
