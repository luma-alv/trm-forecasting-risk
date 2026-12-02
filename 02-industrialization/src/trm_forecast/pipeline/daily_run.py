"""Daily batch: download the data, simulate the next business days and write the forecast file.

``python -m trm_forecast.pipeline.daily_run`` runs once; with ``--every-day`` it keeps running and
repeats every day at ``serving.run_at_hour`` (Colombian time), which is how the Docker ``batch``
service uses it. One run:

1. Downloads every TRM certification from datos.gov.co (``ceyp-9c7c``, no key) and builds the TRM
   in force on each Colombian business day; the last one is the origin.
2. Simulates ``trajectories.n_paths`` joint paths for the next ``max(evaluation.horizons)``
   business days with the driftless EWMA filtered historical simulation, the path model chosen
   in notebooks 1_3 and 1_5 (``models.trajectories``).
3. Describes the TRM's recent move and, if ``FRED_API_KEY`` is set, the FRED drivers of
   ``serving.drivers`` (``features.insights``). A FRED failure never blocks the forecast:
   ``drivers_status`` says what happened.
4. Computes the indicative forward for each simulated day (``models.forward``) from the IBR
   overnight (SUAMECA, no key) and the Fed funds rate (FRED). Like the drivers, a failure only
   sets ``forward.status``.
5. Writes one JSON file at ``serving.forecast_path`` (replaced atomically), the only thing
   ``predict`` and the API read.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from trm_forecast.data.calendar import colombian_business_days
from trm_forecast.data.fred import (
    download_fred_series,
    load_fred_api_key,
    normalize_fred_observations,
    raw_frame,
)
from trm_forecast.data.ingestion import (
    IngestionError,
    TRMSourceConfig,
    download_trm,
    normalize_download,
)
from trm_forecast.data.suameca import download_suameca_series
from trm_forecast.data.target import business_day_trm, trm_daily_from_certifications
from trm_forecast.data.validation import DataValidationError
from trm_forecast.features.insights import driver_summaries, trm_summary
from trm_forecast.models.forward import forward_levels
from trm_forecast.models.registry import default_spec
from trm_forecast.models.registry import simulate_levels as registry_simulate
from trm_forecast.paths import load_config, project_root

MODEL_NAME = "paths_ewma"
# enough calendar days to contain the next 10 Colombian business days
CALENDAR_SPAN_DAYS = 31
# ceyp-9c7c field with the last day a certification is in force
VALID_UNTIL_FIELD = "vigenciahasta"
# decimals kept for simulated TRM levels (COP per USD) in the forecast file
LEVEL_DECIMALS = 2


def load_business_day_trm(config: dict, root: Path) -> pd.DataFrame:
    """TRM in force per Colombian business day, from every certification since the start date."""
    source = config["data"]["source"]
    source_config = TRMSourceConfig(
        endpoint=source["endpoint"],
        source_name=source["source_name"],
        timeout_seconds=source["timeout_seconds"],
        date_field=source["date_field"],
        value_field=source["value_field"],
        page_size=source["page_size"],
        # the last certification's vigenciahasta says until when the latest TRM is in force
        extra_params={
            "$select": f"{source['date_field']},{source['value_field']},{VALID_UNTIL_FIELD}"
        },
    )
    download = download_trm(start_date=config["serving"]["trm_start_date"], config=source_config)
    certified = normalize_download(download, source_config)
    output = root / config["serving"]["certified_trm_path"]
    output.parent.mkdir(parents=True, exist_ok=True)
    certified.to_csv(output, index=False)
    last_day = max(pd.Timestamp(record[VALID_UNTIL_FIELD]) for record in download.records)
    return business_day_trm(trm_daily_from_certifications(certified, last_day))


def simulate_levels(trm: pd.Series, config: dict) -> np.ndarray:
    """Array (n_paths, horizon) of simulated TRM levels after the last date of ``trm``.

    The default champion (``trajectories``) through ``models.registry``, the same simulation the
    AWS steps run, so both routes publish identical paths.
    """
    settings = config["trajectories"]
    spec = default_spec(config, config["lake"]["default_model_version"])
    horizon = max(config["evaluation"]["horizons"])
    return registry_simulate(trm, spec, horizon, settings["n_paths"], settings["seed"])


def next_business_days(origin: pd.Timestamp, count: int) -> list[pd.Timestamp]:
    """The ``count`` Colombian business days after ``origin``."""
    following = colombian_business_days(
        origin + pd.Timedelta(days=1), origin + pd.Timedelta(days=CALENDAR_SPAN_DAYS)
    )
    if count > len(following):
        raise ValueError("horizon beyond the supported calendar span")
    return list(following[:count])


def load_drivers(config: dict, root: Path, origin: pd.Timestamp) -> tuple[dict, str]:
    """FRED drivers by id and a status: ``ok``, ``missing_key`` or ``error``."""
    try:
        api_key = load_fred_api_key(root / ".env")
    except IngestionError:
        return {}, "missing_key"
    start = origin - pd.Timedelta(days=config["serving"]["driver_history_days"])
    drivers = {}
    try:
        for series_id in config["serving"]["drivers"]:
            download = download_fred_series(series_id, api_key, start_date=start.date())
            frame = normalize_fred_observations(raw_frame(download))
            drivers[series_id] = frame.set_index("date")["value"]
    except (IngestionError, DataValidationError, OSError):
        return {}, "error"
    return drivers, "ok"


def latest_rate(series: pd.Series, origin: pd.Timestamp, max_age_days: int) -> tuple[float, str]:
    """Last non-missing value observed up to ``origin`` and its date; too old raises."""
    known = series.loc[:origin].dropna()
    if known.empty or (origin - known.index[-1]).days > max_age_days:
        raise DataValidationError("no recent enough rate for the forward")
    return float(known.iloc[-1]), known.index[-1].date().isoformat()


def load_forward(
    config: dict, root: Path, origin: pd.Timestamp, spot: float, dates: list[pd.Timestamp]
) -> dict:
    """Indicative forward per settlement day, with the rates used and a status."""
    settings = config["serving"]["forward"]
    try:
        api_key = load_fred_api_key(root / ".env")
    except IngestionError:
        return {"status": "missing_key"}
    try:
        cop = download_suameca_series(
            settings["suameca_endpoint"], settings["cop_rate_series"], settings["timeout_seconds"]
        )
        start = origin - pd.Timedelta(days=settings["max_rate_age_days"] * 3)
        download = download_fred_series(
            settings["usd_rate_series"], api_key, start_date=start.date()
        )
        usd = normalize_fred_observations(raw_frame(download)).set_index("date")["value"]
    except (IngestionError, DataValidationError, OSError, ValueError):
        return {"status": "error"}
    return forward_from_rates(config, origin, spot, dates, cop, usd)


def forward_from_rates(
    config: dict,
    origin: pd.Timestamp,
    spot: float,
    dates: list[pd.Timestamp],
    cop: pd.Series,
    usd: pd.Series,
) -> dict:
    """Indicative forward per settlement day from the IBR and Fed funds series known at origin."""
    settings = config["serving"]["forward"]
    try:
        cop_rate, cop_date = latest_rate(cop, origin, settings["max_rate_age_days"])
        usd_rate, usd_date = latest_rate(usd, origin, settings["max_rate_age_days"])
    except DataValidationError:
        return {"status": "error"}
    levels = forward_levels(spot, origin, dates, cop_rate, usd_rate, settings["basis_days"])
    return {
        "status": "ok",
        "cop_rate_pct": cop_rate,
        "cop_rate_date": cop_date,
        "usd_rate_pct": usd_rate,
        "usd_rate_date": usd_date,
        "levels": [round(level, LEVEL_DECIMALS) for level in levels],
    }


def assemble_forecast(
    config: dict,
    trm: pd.Series,
    levels: np.ndarray,
    dates: list[pd.Timestamp],
    forward: dict,
    drivers: dict,
    drivers_status: str,
    model: str = MODEL_NAME,
) -> dict:
    """The forecast file the API serves, from the TRM, the simulated levels and the context.

    Parameters
    ----------
    trm:
        TRM per Colombian business day up to the origin (its last date).
    levels:
        Simulated TRM levels, one row per path and one column per date in ``dates``.
    forward, drivers, drivers_status:
        Outputs of the forward and FRED loaders (empty or an error status when unavailable).
    model:
        Name and version of the model that produced ``levels``.
    """
    serving = config["serving"]
    window = serving["insight_window_days"]
    history = trm.iloc[-serving["history_business_days"] :]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model,
        "origin": trm.index[-1].date().isoformat(),
        "origin_trm": float(trm.iloc[-1]),
        "n_paths": int(levels.shape[0]),
        "dates": [day.date().isoformat() for day in dates],
        "quantiles": {
            f"{level:g}": np.quantile(levels, level, axis=0).round(LEVEL_DECIMALS).tolist()
            for level in serving["quantiles"]
        },
        "history": [
            {"date": day.date().isoformat(), "trm": float(value)} for day, value in history.items()
        ],
        "trm_summary": trm_summary(
            trm,
            window,
            config["diagnostics"]["ewma_decay"],
            config["diagnostics"]["trading_days_per_year"],
        ),
        "forward": forward,
        "drivers_status": drivers_status,
        "drivers": driver_summaries(
            trm,
            drivers,
            config["fred"]["log_return_series"],
            window,
            serving["correlation_days"],
        ),
        "paths": levels.round(LEVEL_DECIMALS).tolist(),
    }


def build_forecast(config: dict, root: Path) -> dict:
    """Everything the API serves, from data downloaded now."""
    trm = load_business_day_trm(config, root)["trm"]
    origin = trm.index[-1]
    levels = simulate_levels(trm, config)
    dates = next_business_days(origin, levels.shape[1])
    drivers, drivers_status = load_drivers(config, root, origin)
    forward = load_forward(config, root, origin, float(trm.iloc[-1]), dates)
    return assemble_forecast(config, trm, levels, dates, forward, drivers, drivers_status)


def run(root: Path | None = None) -> dict:
    """Build the forecast and replace ``serving.forecast_path`` with it."""
    base = root if root is not None else project_root()
    config = load_config(base)
    forecast = build_forecast(config, base)
    output = base / config["serving"]["forecast_path"]
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".tmp")
    temporary.write_text(json.dumps(forecast), encoding="utf-8")
    # the API never sees a half-written file
    os.replace(temporary, output)
    return forecast


def seconds_until(hour: int, utc_offset_hours: int, now: datetime | None = None) -> float:
    """Seconds from ``now`` to the next ``hour``:00 at a fixed UTC offset (Colombia has no DST)."""
    zone = timezone(timedelta(hours=utc_offset_hours))
    current = (now or datetime.now(timezone.utc)).astimezone(zone)
    target = current.replace(hour=hour, minute=0, second=0, microsecond=0)
    if target <= current:
        target += timedelta(days=1)
    return (target - current).total_seconds()


def run_and_report() -> None:
    try:
        forecast = run()
    except (IngestionError, DataValidationError, OSError, ValueError) as exc:
        print(f"daily run failed: {type(exc).__name__}: {exc}", flush=True)
        return
    print(
        f"forecast written: origin {forecast['origin']}, TRM {forecast['origin_trm']:.2f}, "
        f"{forecast['n_paths']} paths, drivers {forecast['drivers_status']}, "
        f"forward {forecast['forward']['status']}",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the daily TRM forecast file")
    parser.add_argument(
        "--every-day", action="store_true", help="run now and then daily at serving.run_at_hour"
    )
    args = parser.parse_args()
    run_and_report()
    if not args.every_day:
        return
    serving = load_config(project_root())["serving"]
    while True:
        wait = seconds_until(serving["run_at_hour"], serving["utc_offset_hours"])
        print(f"next run in {wait / 3600:.1f} h", flush=True)
        time.sleep(wait)
        run_and_report()


if __name__ == "__main__":
    main()
