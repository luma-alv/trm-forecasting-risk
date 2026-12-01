"""HTTP API over the production forecast.

Serving depends only on ``trm_forecast.predict``: it never trains, evaluates or imports the
sandbox. Run with ``uv run uvicorn api:app --app-dir 03-serving``.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException

from trm_forecast.predict import forecast

MAX_HORIZON = 10

app = FastAPI(title="TRM Forecast API", version="0.2.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/forecast")
def get_forecast(horizon: int = MAX_HORIZON) -> dict:
    """Forecast for the next ``horizon`` Colombian business days (1 to 10)."""
    if not 1 <= horizon <= MAX_HORIZON:
        raise HTTPException(400, f"horizon must be between 1 and {MAX_HORIZON}")
    try:
        result = forecast(horizons=range(1, horizon + 1))
    except FileNotFoundError as exc:
        raise HTTPException(503, "TRM data is not available on the server") from exc
    return {
        "origin": result["origin"].iloc[0].date().isoformat(),
        "model": result["model"].iloc[0],
        "forecast": [
            {
                "horizon": int(row.horizon),
                "date": row.target_date.date().isoformat(),
                "trm": row.forecast,
            }
            for row in result.itertuples()
        ],
    }
