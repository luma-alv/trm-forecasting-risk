"""The production forecast that 03-serving exposes.

``forecast`` is the only function serving needs. Today it is persistence (the random walk): the
TRM of the last business day is the forecast for each of the next ``horizons`` Colombian business
days. When notebook 1_5 promotes a model, its inference code is copied into this package and
``forecast`` calls it; the output columns stay the same.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pandas as pd

from trm_forecast.data.banrep import load_banrep_trm
from trm_forecast.data.calendar import colombian_business_days
from trm_forecast.data.target import business_day_trm
from trm_forecast.paths import load_config, project_root

MODEL_NAME = "persistence"
# enough calendar days to contain the next 10 Colombian business days
CALENDAR_SPAN_DAYS = 31


def persistence_forecast(target: pd.DataFrame, horizons: Sequence[int]) -> pd.DataFrame:
    """One row per horizon from the last origin of ``target`` (output of ``business_day_trm``).

    Columns: ``origin``, ``horizon``, ``target_date`` (the h-th next Colombian business day),
    ``forecast`` and ``model``.
    """
    if not horizons or min(horizons) < 1:
        raise ValueError("horizons must be positive")
    if target.empty:
        raise ValueError("target is empty")
    origin = target.index[-1]
    following = colombian_business_days(
        origin + pd.Timedelta(days=1), origin + pd.Timedelta(days=CALENDAR_SPAN_DAYS)
    )
    if max(horizons) > len(following):
        raise ValueError("horizon beyond the supported calendar span")
    level = float(target["trm"].iloc[-1])
    return pd.DataFrame(
        {
            "origin": origin,
            "horizon": list(horizons),
            "target_date": [following[h - 1] for h in horizons],
            "forecast": level,
            "model": MODEL_NAME,
        }
    )


def forecast(horizons: Sequence[int] | None = None, root: Path | None = None) -> pd.DataFrame:
    """Forecast from the latest TRM on disk, using the paths and horizons of the configuration."""
    base = root if root is not None else project_root()
    config = load_config(base)
    requested = tuple(horizons or config["evaluation"]["horizons"])
    trm_daily = load_banrep_trm(base / config["banrep"]["trm_daily_path"])
    return persistence_forecast(business_day_trm(trm_daily), requested)
