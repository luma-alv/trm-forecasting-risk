"""The production forecast that 03-serving exposes.

The daily batch (``pipeline.daily_run``) simulates joint TRM paths for the next business days and
writes them, with the TRM history and the insights, to ``serving.forecast_path`` (on AWS, the
pipeline publishes it to ``lake.forecast_key`` in S3). This module only reads that file:
``forecast_summary`` is what the client sees about the market, ``settlement_plan`` turns the paths into a recommendation for one operation, amount and window,
and ``target_plan`` says how likely a price target is to be reached. Serving never downloads or
simulates anything.

Settlement days are the next business days after the origin; day 1 is the reference (open
decision 3 in CLAUDE.md). For an importer, settling on day d instead of day 1 is worth
``amount * (TRM_1 - TRM_d)`` COP; for an exporter the opposite. The ``strategies`` of
``settlement_plan`` are the exception: they compare whole ways to settle against today's TRM
(the price the client sees now), so ``day_1`` there carries the move to the next business day.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from trm_forecast.models.settlement import choose_settlement_day
from trm_forecast.models.trajectories import best_day_probabilities
from trm_forecast.paths import load_config, project_root
from trm_forecast.storage import DATA_BUCKET_VARIABLE, S3Storage, required_env, uses_s3

OPERATIONS = ("import", "export")
# range shown for COP results: the central 90 % of the simulated paths
LOWER_QUANTILE, UPPER_QUANTILE = 0.05, 0.95

_cache: dict[str, object] = {}


def load_forecast(root: Path | None = None) -> dict:
    """The latest forecast; re-read only when the batch replaces it.

    With ``TRM_STORAGE=s3`` it is ``lake.forecast_key`` in ``TRM_DATA_BUCKET``: the ETag is
    checked at most every ``lake.forecast_cache_seconds`` and the object is downloaded only when
    it changed. Otherwise it is the local ``serving.forecast_path``. Raises ``FileNotFoundError``
    while the batch has not written one yet.
    """
    base = root if root is not None else project_root()
    config = load_config(base)
    if uses_s3():
        return _load_s3_forecast(config)
    path = base / config["serving"]["forecast_path"]
    modified = path.stat().st_mtime_ns
    if _cache.get("key") != (str(path), modified):
        _cache["forecast"] = json.loads(path.read_text(encoding="utf-8"))
        _cache["key"] = (str(path), modified)
    return _cache["forecast"]  # type: ignore[return-value]


def _load_s3_forecast(config: dict) -> dict:
    now = time.monotonic()
    checked: float | None = _cache.get("checked_at")  # type: ignore[assignment]
    ttl = config["lake"]["forecast_cache_seconds"]
    if "forecast" in _cache and checked is not None and now - checked < ttl:
        return _cache["forecast"]  # type: ignore[return-value]
    if "s3" not in _cache:
        _cache["s3"] = S3Storage(required_env(DATA_BUCKET_VARIABLE))
    storage: S3Storage = _cache["s3"]  # type: ignore[assignment]
    key = config["lake"]["forecast_key"]
    etag = storage.etag(key)
    if _cache.get("key") != (key, etag):
        _cache["forecast"] = json.loads(storage.read_bytes(key).decode("utf-8"))
        _cache["key"] = (key, etag)
    _cache["checked_at"] = now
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
        "forward": forecast.get("forward", {"status": "unavailable"}),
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
    _check_request(operation, usd_amount)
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
    forward = _forward_levels(forecast, window_days)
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
            | _forward_fields(forward, levels[:, index], index, usd_amount, sign)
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
        "strategies": _strategies(levels, forward, forecast["origin_trm"], usd_amount, sign),
    }


def target_plan(
    forecast: dict,
    operation: str,
    usd_amount: float,
    target_trm: float,
    window_days: int,
    max_distance_pct: float,
) -> dict:
    """How likely a price target is to be reached, and what an order at it would earn.

    The order: an exporter sells (an importer buys) at ``target_trm`` as soon as the market
    touches it; if it never does within the window, the client settles on the last day at that
    day's TRM. Its result is compared with settling now at the origin TRM, in COP for
    ``usd_amount`` (positive is better for the client).

    The paths only have one TRM per day, but an order executes during the day. Between two daily
    values, the chance that a path crossed the target and came back is the Brownian-bridge one,
    ``exp(-2 (b - x0) (b - x1) / sigma**2)`` in log terms, with ``sigma`` the dispersion of that
    day's simulated returns. Without it, the probabilities would be too low and the result too
    negative (a daily path that jumps past the target is still filled at the target).
    """
    _check_request(operation, usd_amount)
    origin = float(forecast["origin_trm"])
    levels = np.asarray(forecast["paths"], dtype=float)
    if not 1 <= window_days <= levels.shape[1]:
        raise ValueError(f"window_days must be between 1 and {levels.shape[1]}")
    if not np.isfinite(target_trm) or target_trm <= 0:
        raise ValueError("target_trm must be positive")
    if abs(target_trm / origin - 1) * 100 > max_distance_pct:
        raise ValueError(f"target_trm must be within {max_distance_pct:g} % of today's TRM")
    sign = 1.0 if operation == "export" else -1.0
    if sign * (target_trm - origin) <= 0:
        raise ValueError("the target must be better than today's TRM for this operation")
    # distance to the target in log terms, positive while it has not been reached
    log_paths = np.log(np.column_stack([np.full(len(levels), origin), levels[:, :window_days]]))
    gap = sign * (np.log(target_trm) - log_paths)
    variance = np.var(np.diff(log_paths, axis=1), axis=0)
    before, after = gap[:, :-1], gap[:, 1:]
    crossed = np.exp(-2.0 * np.clip(before, 0, None) * np.clip(after, 0, None) / variance)
    # touched at a daily value, or in between
    touch = np.where((before <= 0) | (after <= 0), 1.0, crossed)
    not_reached = np.cumprod(1.0 - touch, axis=1)
    p_reach = 1.0 - not_reached[:, -1]
    # each path ends filled at the target (weight p_reach) or settled on the last day
    outcomes = np.concatenate([np.full(len(levels), target_trm), levels[:, window_days - 1]])
    weights = np.concatenate([p_reach, 1.0 - p_reach]) / len(levels)
    gain = usd_amount * sign * (outcomes - origin)
    return {
        "operation": operation,
        "usd_amount": float(usd_amount),
        "target_trm": float(target_trm),
        "window_days": int(window_days),
        "origin_trm": origin,
        "p_reach": float(p_reach.mean()),
        "days": [
            {
                "horizon": index + 1,
                "date": date,
                "p_reached_by": float(1 - not_reached[:, index].mean()),
            }
            for index, date in enumerate(forecast["dates"][:window_days])
        ],
        "expected_gain_cop": float(np.sum(weights * gain)),
        "gain_low_cop": _weighted_quantile(gain, weights, LOWER_QUANTILE),
        "gain_high_cop": _weighted_quantile(gain, weights, UPPER_QUANTILE),
        "p_gain": float(np.sum(weights[gain > 0])),
    }


def _strategies(
    levels: np.ndarray,
    forward: np.ndarray | None,
    origin_trm: float,
    usd_amount: float,
    sign: float,
) -> list[dict]:
    """Ways to settle the whole amount in the window, each against settling at today's TRM.

    ``day_1`` settles on the next business day, ``split`` the same share on every day, ``wait``
    on the last day and ``forward`` at the last day's indicative forward (no risk). Gains are in
    COP for ``usd_amount``, positive when better for the client; low and high are the 5 % and
    95 % quantiles over the paths.

    Parameters
    ----------
    levels:
        TRM paths for the window, one row per path and one column per business day.
    forward:
        Indicative forward TRM per window day, or None when it is not available.
    origin_trm:
        Today's TRM, the reference of every gain.
    usd_amount:
        USD to settle.
    sign:
        +1 for an exporter (a higher TRM is better), -1 for an importer.
    """
    window = levels.shape[1]
    prices = {"day_1": levels[:, 0]}
    if window > 1:
        prices["split"] = levels.mean(axis=1)
        prices["wait"] = levels[:, -1]
    if forward is not None:
        prices["forward"] = np.full(len(levels), forward[-1])
    rows = []
    for key, price in prices.items():
        gain = usd_amount * sign * (price - origin_trm)
        rows.append(
            {
                "key": key,
                "horizon": 1 if key == "day_1" else window,
                "expected_cop": float(usd_amount * price.mean()),
                "expected_gain_cop": float(gain.mean()),
                "gain_low_cop": float(np.quantile(gain, LOWER_QUANTILE)),
                "gain_high_cop": float(np.quantile(gain, UPPER_QUANTILE)),
                "p_gain": float((gain > 0).mean()),
            }
        )
    return rows


def _weighted_quantile(values: np.ndarray, weights: np.ndarray, level: float) -> float:
    order = np.argsort(values)
    cumulative = np.cumsum(weights[order])
    return float(values[order][np.searchsorted(cumulative, level * cumulative[-1])])


def _check_request(operation: str, usd_amount: float) -> None:
    if operation not in OPERATIONS:
        raise ValueError(f"operation must be one of {OPERATIONS}")
    if not np.isfinite(usd_amount) or usd_amount <= 0:
        raise ValueError("usd_amount must be positive")


def _forward_levels(forecast: dict, window_days: int) -> np.ndarray | None:
    forward = forecast.get("forward", {})
    if forward.get("status") != "ok":
        return None
    return np.asarray(forward["levels"][:window_days], dtype=float)


def _forward_fields(
    forward: np.ndarray | None, spot: np.ndarray, index: int, usd_amount: float, sign: float
) -> dict:
    """The forward of one day, its COP value and how often waiting unhedged beats it."""
    if forward is None:
        return {"forward_trm": None, "forward_cop": None, "p_beats_forward": None}
    return {
        "forward_trm": float(forward[index]),
        "forward_cop": float(usd_amount * forward[index]),
        # an exporter beats the forward when the spot ends higher, an importer when lower
        "p_beats_forward": float((sign * (spot - forward[index]) > 0).mean()),
    }
