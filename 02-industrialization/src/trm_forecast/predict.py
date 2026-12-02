"""The production forecast that 03-serving exposes.

The daily batch (``pipeline.daily_run``) simulates joint TRM paths for the next business days and
writes them, with the TRM history and the insights, to ``serving.forecast_path``. This module only
reads that file: ``forecast_summary`` is what the client sees about the market, and
``settlement_plan`` turns the paths into a recommendation for one operation, amount and window.
Serving never downloads or simulates anything.

Settlement days are the next business days after the origin; day 1 is the reference (open
decision 3 in CLAUDE.md). For an importer, settling on day d instead of day 1 is worth
``amount * (TRM_1 - TRM_d)`` COP; for an exporter the opposite.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from trm_forecast.models.settlement import choose_settlement_day
from trm_forecast.models.trajectories import best_day_probabilities
from trm_forecast.paths import load_config, project_root

OPERATIONS = ("import", "export")
# range shown for COP results: the central 90 % of the simulated paths
LOWER_QUANTILE, UPPER_QUANTILE = 0.05, 0.95

_cache: dict[str, object] = {}


def load_forecast(root: Path | None = None) -> dict:
    """The latest forecast file; re-read only when the batch replaces it.

    Raises ``FileNotFoundError`` while the batch has not written one yet.
    """
    base = root if root is not None else project_root()
    path = base / load_config(base)["serving"]["forecast_path"]
    modified = path.stat().st_mtime_ns
    if _cache.get("key") != (str(path), modified):
        _cache["forecast"] = json.loads(path.read_text(encoding="utf-8"))
        _cache["key"] = (str(path), modified)
    return _cache["forecast"]  # type: ignore[return-value]


def forecast_summary(forecast: dict, sample_paths: int) -> dict:
    """The forecast without the raw paths, with one entry per settlement day.

    Each day carries its quantiles and ``p_up``, the share of paths above the origin TRM. A few
    paths (``sample_paths``, evenly spaced over the simulation) go to the client to be drawn.
    """
    quantiles = forecast["quantiles"]
    levels = np.asarray(forecast["paths"], dtype=float)
    above = (levels > forecast["origin_trm"]).mean(axis=0)
    days = []
    for index, date in enumerate(forecast["dates"]):
        days.append(
            {"horizon": index + 1, "date": date, "p_up": float(above[index])}
            | {
                f"q{round(float(level) * 100):02d}": values[index]
                for level, values in quantiles.items()
            }
        )
    picked = np.linspace(0, levels.shape[0] - 1, min(sample_paths, levels.shape[0])).astype(int)
    keys = ("generated_at", "model", "origin", "origin_trm", "n_paths", "history")
    return {key: forecast[key] for key in keys} | {
        "days": days,
        "sample_paths": levels[picked].round(2).tolist(),
        "trm_summary": forecast["trm_summary"],
        "drivers_status": forecast["drivers_status"],
        "drivers": forecast["drivers"],
    }


def settlement_plan(
    forecast: dict, operation: str, usd_amount: float, window_days: int, min_edge: float
) -> dict:
    """Recommended settlement day and, per day of the window, chances and COP outcomes.

    Parameters
    ----------
    forecast:
        Output of ``load_forecast``.
    operation:
        ``import`` (wants a low TRM) or ``export`` (wants a high TRM).
    usd_amount:
        Amount of the operation in USD (positive).
    window_days:
        Settlement window in business days, 1 to the number of simulated days.
    min_edge:
        Expected COP per USD that justifies waiting (``trajectories.min_edge``).
    """
    if operation not in OPERATIONS:
        raise ValueError(f"operation must be one of {OPERATIONS}")
    if not np.isfinite(usd_amount) or usd_amount <= 0:
        raise ValueError("usd_amount must be positive")
    levels = np.asarray(forecast["paths"], dtype=float)
    if not 1 <= window_days <= levels.shape[1]:
        raise ValueError(f"window_days must be between 1 and {levels.shape[1]}")
    levels = levels[:, :window_days]
    lowest, highest = best_day_probabilities(np.log(levels))
    sign = 1.0 if operation == "export" else -1.0
    p_best = highest if operation == "export" else lowest
    # COP per USD of settling on each day instead of day 1; positive is better for the client
    benefit = sign * (levels - levels[:, :1])
    expected_benefit = benefit.mean(axis=0)
    chosen = choose_settlement_day(p_best, expected_benefit, min_edge)
    days = []
    for index, date in enumerate(forecast["dates"][:window_days]):
        cop = usd_amount * levels[:, index]
        gain = usd_amount * benefit[:, index]
        days.append(
            {
                "horizon": index + 1,
                "date": date,
                "p_best": float(p_best[index]),
                "expected_trm": float(levels[:, index].mean()),
                "expected_cop": float(cop.mean()),
                "cop_low": float(np.quantile(cop, LOWER_QUANTILE)),
                "cop_high": float(np.quantile(cop, UPPER_QUANTILE)),
                "expected_gain_cop": float(gain.mean()),
                "gain_low_cop": float(np.quantile(gain, LOWER_QUANTILE)),
                "gain_high_cop": float(np.quantile(gain, UPPER_QUANTILE)),
                "p_gain": float((gain > 0).mean()),
            }
        )
    return {
        "operation": operation,
        "usd_amount": float(usd_amount),
        "window_days": int(window_days),
        "origin": forecast["origin"],
        "origin_trm": forecast["origin_trm"],
        "min_edge": float(min_edge),
        "recommended_horizon": chosen + 1,
        "recommended_date": forecast["dates"][chosen],
        "max_expected_gain_cop": float(usd_amount * expected_benefit.max()),
        "days": days,
    }
