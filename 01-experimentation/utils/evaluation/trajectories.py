"""Walk-forward evaluation of joint TRM paths and of P(day d is the best settlement day).

For every origin of the requested partitions, paths are simulated from the returns available up
to that origin (``utils.models.trajectories``) and summarised per horizon:

- ``p_best_importer`` / ``p_best_exporter``: share of paths whose lowest / highest TRM among the
  next ``max(horizons)`` business days falls on that horizon;
- ``expected_benefit_importer`` / ``_exporter``: mean simulated COP per USD of settling on that
  horizon instead of horizon 1 (``L1 - Lh`` for importers, ``Lh - L1`` for exporters);
- quantiles and the median of the simulated level.

An optional ``drift`` (forecast log changes per origin, e.g. ``evaluate_momentum``) is added to
the cumulative log returns of every path, so the paths keep their shape but are centred on that
forecast instead of the origin level. Optional ``interval_widths`` (iteration 2, the ensemble)
rescale every horizon's cumulative log returns so the 10-90 % range of the paths equals a width
given per origin (e.g. a quantile network's ``log(q_0.9 / q_0.1)``); the paths keep their joint
shape (ranks across paths and the day-to-day dependence) and are re-centred so the expected level
stays at the origin. With ``touch_pct``, ``p_touch_up`` / ``p_touch_down`` give the share of paths
whose daily TRM has reached ``origin * (1 +/- touch_pct / 100)`` by each horizon. The realised TRM
(``actual``) is attached for scoring only; it never enters a simulation. Each origin draws from its
own seed (``seed`` and the origin date), so results do not depend on the order or the subset of
origins evaluated.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from utils.models.garch import GARCHVolatility
from utils.models.trajectories import (
    VarianceRecursion,
    best_day_probabilities,
    bootstrap_paths,
    filtered_paths,
)

from .persistence import evaluation_targets
from .protocol import ProtocolResult

METHODS = ("bootstrap", "ewma", "garch")


def quantile_name(level: float) -> str:
    """Column name of a level quantile, e.g. ``q_0.1``."""
    return f"q_{level:g}"


def evaluate_trajectories(
    result: ProtocolResult,
    method: str,
    settings: dict,
    garch_settings: dict,
    horizons: tuple[int, ...],
    quantiles: tuple[float, ...],
    partitions: tuple[str, ...] = ("validation",),
    drift: dict[str, np.ndarray] | None = None,
    model_name: str | None = None,
    interval_widths: dict[str, np.ndarray] | None = None,
    touch_pct: float | None = None,
) -> pd.DataFrame:
    """One row per (origin, horizon) with best-day probabilities, benefits and level quantiles.

    Parameters
    ----------
    result:
        Protocol split of the business-day TRM.
    method:
        ``bootstrap``, ``ewma`` or ``garch`` (see ``utils.models.trajectories``).
    settings:
        The ``trajectories`` section of ``configs/base.json`` (``n_paths``, ``seed``,
        ``ewma_decay``, ``warmup``, ``min_history``, ``martingale``).
    garch_settings:
        The ``garch`` section (``scale``, ``maxiter``, ``refit_frequency``); used by ``garch``.
    horizons, quantiles, partitions:
        Horizons (business days), level quantiles and partitions to evaluate.
    drift, model_name:
        Forecast log changes for days ``1 .. max(horizons)`` per origin (ISO date), added to the
        paths; origins without one get status ``no_drift``. ``model_name`` defaults to
        ``paths_<method>``.
    interval_widths, touch_pct:
        Target widths, between the lowest and highest of ``quantiles``, of the cumulative log
        return for days ``1 .. max(horizons)`` per origin (ISO date); origins without one get
        status ``no_width``. ``touch_pct`` adds the
        touch probabilities (module docstring).
    """
    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}")
    max_horizon = max(horizons)
    targets = evaluation_targets(result, horizons, partitions)
    log_levels = np.log(result.series.to_numpy(dtype=float))
    position = {date: index for index, date in enumerate(result.series.index)}
    recursion: VarianceRecursion | None = None
    rows: list[dict[str, object]] = []
    for number, (origin_date, group) in enumerate(targets.groupby("forecast_origin", sort=True)):
        origin = pd.Timestamp(origin_date)
        returns = np.diff(log_levels[: position[origin] + 1])
        origin_level = float(np.exp(log_levels[position[origin]]))
        status = "ok"
        paths = None
        if len(returns) < settings["min_history"]:
            status = "insufficient_history"
        else:
            if method == "garch" and number % garch_settings["refit_frequency"] == 0:
                recursion = _fit_garch(returns, garch_settings) or recursion
            rng = np.random.default_rng([settings["seed"], origin.toordinal()])
            paths = _simulate(method, returns, recursion, settings, max_horizon, rng)
            if paths is None:
                status = "no_garch_fit"
            elif drift is not None:
                shift = drift.get(origin_date)
                if shift is None:
                    status, paths = "no_drift", None
                else:
                    paths = paths + np.asarray(shift, dtype=float)[:max_horizon]
            if paths is not None and interval_widths is not None:
                width = interval_widths.get(origin_date)
                if width is None or not np.isfinite(width[:max_horizon]).all():
                    status, paths = "no_width", None
                else:
                    paths = rescale_paths(
                        paths,
                        np.asarray(width, dtype=float)[:max_horizon],
                        (min(quantiles), max(quantiles)),
                    )
        lowest = highest = levels = None
        if paths is not None:
            lowest, highest = best_day_probabilities(paths)
            levels = origin_level * np.exp(paths)
        for row in group.to_dict("records"):
            day = int(row["horizon"]) - 1
            summary = {
                "model": model_name or f"paths_{method}",
                "status": status,
                "origin_level": origin_level,
            }
            if levels is not None:
                summary |= {
                    "p_best_importer": lowest[day],
                    "p_best_exporter": highest[day],
                    "expected_benefit_importer": float(np.mean(levels[:, 0] - levels[:, day])),
                    "expected_benefit_exporter": float(np.mean(levels[:, day] - levels[:, 0])),
                    "prediction": float(np.median(levels[:, day])),
                }
                summary |= {
                    quantile_name(q): float(np.quantile(levels[:, day], q)) for q in quantiles
                }
                if touch_pct is not None:
                    up = origin_level * (1 + touch_pct / 100)
                    down = origin_level * (1 - touch_pct / 100)
                    summary |= {
                        "p_touch_up": float(np.mean(levels[:, : day + 1].max(axis=1) >= up)),
                        "p_touch_down": float(np.mean(levels[:, : day + 1].min(axis=1) <= down)),
                    }
            rows.append(row | summary)
    return pd.DataFrame(rows)


def rescale_paths(
    paths: np.ndarray, widths: np.ndarray, interval: tuple[float, float]
) -> np.ndarray:
    """Cumulative log returns scaled per day to ``widths`` over ``interval``, then re-centred.

    Each day's column is multiplied by ``width / (q_high - q_low)`` of that column, which keeps
    every path's rank and the correlation between days; subtracting ``log(mean(exp(.)))`` puts the
    expected level back at the origin (no drift).
    """
    low, high = np.quantile(paths, list(interval), axis=0)
    if (high - low <= 0).any() or (widths <= 0).any():
        raise ValueError("paths and widths need positive interval ranges")
    scaled = paths * (widths / (high - low))
    return scaled - np.log(np.mean(np.exp(scaled), axis=0))


def climatological_best_day(levels: pd.Series, horizon: int) -> tuple[np.ndarray, np.ndarray]:
    """Frequency of each day being the lowest / highest over every complete window of ``levels``.

    The no-model probabilistic baseline: computed on train, it carries the U shape of a random
    walk's best day but no information about the current origin.
    """
    values = np.asarray(levels, dtype=float)
    if horizon < 1 or len(values) <= horizon:
        raise ValueError("levels must be longer than the horizon")
    windows = np.lib.stride_tricks.sliding_window_view(values[1:], horizon)
    lowest = np.bincount(windows.argmin(axis=1), minlength=horizon) / len(windows)
    highest = np.bincount(windows.argmax(axis=1), minlength=horizon) / len(windows)
    return lowest, highest


def best_day_scores(
    predictions: pd.DataFrame, horizons: tuple[int, ...], baseline: dict[str, np.ndarray]
) -> pd.DataFrame:
    """Per origin and operation: realised best day, Brier score of the model and of a baseline.

    Only origins with every horizon and status ``ok`` are scored. The multi-class Brier score is
    ``sum_d (p_d - 1{d is best})**2`` (0 is perfect, 2 the worst); ``baseline`` maps
    ``importer`` / ``exporter`` to a fixed probability vector over the horizons. The realised
    best day takes the earliest horizon on ties (a repeated TRM).
    """
    rows = []
    usable = predictions.loc[predictions["status"] == "ok"]
    for (model, origin), group in usable.groupby(["model", "forecast_origin"], sort=True):
        if sorted(group["horizon"]) != sorted(horizons):
            continue
        group = group.sort_values("horizon")
        actual = group["actual"].to_numpy()
        for operation, best in (("importer", actual.argmin()), ("exporter", actual.argmax())):
            outcome = np.zeros(len(horizons))
            outcome[best] = 1.0
            probabilities = group[f"p_best_{operation}"].to_numpy()
            rows.append(
                {
                    "model": model,
                    "forecast_origin": origin,
                    "operation": operation,
                    "best_horizon": horizons[best],
                    "p_assigned_to_best": probabilities[best],
                    "brier": float(np.sum((probabilities - outcome) ** 2)),
                    "brier_baseline": float(np.sum((baseline[operation] - outcome) ** 2)),
                }
            )
    return pd.DataFrame(rows)


def _simulate(method, returns, recursion, settings, horizon, rng):
    if method == "bootstrap":
        return bootstrap_paths(returns, horizon, settings["n_paths"], rng, settings["martingale"])
    if method == "ewma":
        recursion = VarianceRecursion.ewma(settings["ewma_decay"])
    if recursion is None:
        return None
    return filtered_paths(
        returns,
        recursion,
        settings["warmup"],
        horizon,
        settings["n_paths"],
        rng,
        settings["martingale"],
    )


def _fit_garch(returns: np.ndarray, garch_settings: dict) -> VarianceRecursion | None:
    """GARCH(1,1) parameters in decimal-return units, or None if the fit fails."""
    scale = garch_settings["scale"]
    model = GARCHVolatility(p=1, q=1, maxiter=garch_settings["maxiter"])
    try:
        params = model.fit(returns * scale).fitted_model.params
        return VarianceRecursion(
            omega=float(params["omega"]) / scale**2,
            alpha=float(params["alpha[1]"]),
            beta=float(params["beta[1]"]),
            mu=float(params["mu"]) / scale,
        )
    except (ValueError, RuntimeError, np.linalg.LinAlgError):
        return None
