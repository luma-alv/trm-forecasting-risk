"""Settlement strategies a treasurer can follow, scored on the realised TRM path.

One row per (origin, operation, strategy) with the realised result in COP per USD against
settling on day 1 (the next business day). Positive is better for the operation: a lower TRM
for an importer, a higher TRM for an exporter. Strategies use only what is known at the origin;
the realised path is read after the decision:

- ``day_1``: settle on day 1 (the reference, always 0).
- ``wait_last_day``: settle on the last day of the window.
- ``split_equal``: settle the same share of the amount on every day of the window.
- ``forward``: fix today the covered-interest-parity forward for the last day,
  ``S0 * (1 + i_COP * d / basis) / (1 + i_USD * d / basis)`` with the rates known at the origin
  and ``d`` calendar days to the last day.
- ``target_order``: an order at ``S0 * (1 +/- target_pct / 100)`` (above for exporters, below for
  importers) filled at its price if a realised daily TRM reaches it; otherwise settle on the last
  day. Only daily values are observed, so an order that would fill intraday without the daily TRM
  reaching it counts as unfilled (conservative).
- ``model_rule``: the day chosen by ``evaluate_settlement`` from a model's paths (passed in).

Results are gross (no bank spread, decision 4) and ignore the interest earned between day 1 and
the last day, so the forward and the last day are compared on the same settlement date, while
day 1 settles earlier.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .settlement import evaluate_settlement

OPERATIONS = {"importer": 1.0, "exporter": -1.0}


def strategy_outcomes(
    paths: pd.DataFrame,
    rates: pd.DataFrame,
    horizons: tuple[int, ...],
    target_pct: float,
    basis_days: int,
    model_choices: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Realised COP per USD against day 1, per origin, operation and strategy.

    Parameters
    ----------
    paths:
        One row per (origin, horizon) with ``forecast_origin``, ``target_date``, ``horizon``,
        ``actual`` and ``origin_level`` (e.g. ``evaluate_trajectories`` output of one model);
        origins without every horizon are skipped.
    rates:
        Indexed by origin date, with ``cop_rate_pct`` and ``usd_rate_pct`` known at the origin.
        An origin without both rates gets no ``forward`` row.
    horizons, target_pct, basis_days:
        Settlement window, the target-order distance in % and the day-count basis.
    model_choices:
        ``evaluate_settlement`` output (``model``, ``forecast_origin``, ``operation``,
        ``chosen_horizon``); each model becomes a ``model_rule:<model>`` strategy.
    """
    if target_pct <= 0:
        raise ValueError("target_pct must be positive")
    choices = {}
    if model_choices is not None:
        for row in model_choices.itertuples(index=False):
            key = (row.forecast_origin, row.operation)
            choices.setdefault(key, {})[f"model_rule:{row.model}"] = int(row.chosen_horizon)
    rows = []
    for origin, group in paths.groupby("forecast_origin", sort=True):
        if sorted(group["horizon"]) != sorted(horizons):
            continue
        group = group.sort_values("horizon")
        actual = group["actual"].to_numpy(dtype=float)
        origin_date = pd.Timestamp(origin)
        spot = float(group["origin_level"].iloc[0])
        days = (pd.Timestamp(group["target_date"].iloc[-1]) - origin_date).days
        forward = _forward(rates, origin_date, spot, days, basis_days)
        for operation, sign in OPERATIONS.items():
            target = spot * (1 - sign * target_pct / 100)
            reached = actual <= target if sign > 0 else actual >= target
            # settlement price of each strategy; the result is its gain against day 1
            prices = {
                "day_1": actual[0],
                "wait_last_day": actual[-1],
                "split_equal": float(actual.mean()),
                "target_order": target if reached.any() else actual[-1],
            }
            if forward is not None:
                prices["forward"] = forward
            for name, horizon in choices.get((origin, operation), {}).items():
                prices[name] = actual[horizons.index(horizon)]
            outcomes = {name: sign * (actual[0] - price) for name, price in prices.items()}
            rows += [
                {
                    "forecast_origin": origin,
                    "operation": operation,
                    "strategy": name,
                    "cop_per_usd": value,
                }
                for name, value in outcomes.items()
            ]
    return pd.DataFrame(rows)


def strategy_summary(outcomes: pd.DataFrame, cvar_level: float) -> pd.DataFrame:
    """Mean, median, share positive, standard deviation and CVaR per operation and strategy.

    ``cvar`` is the mean of the worst ``cvar_level`` share of outcomes (expected shortfall, in COP
    per USD; more negative is a worse tail).
    """
    if not 0 < cvar_level < 1:
        raise ValueError("cvar_level must be between 0 and 1")

    def tail_mean(values: pd.Series) -> float:
        ordered = np.sort(values.to_numpy(dtype=float))
        return float(ordered[: max(1, int(np.ceil(cvar_level * len(ordered))))].mean())

    grouped = outcomes.groupby(["operation", "strategy"])["cop_per_usd"]
    summary = grouped.agg(
        origins="size",
        mean="mean",
        median="median",
        share_positive=lambda values: float((values > 0).mean()),
        std="std",
        cvar=tail_mean,
    )
    return summary.reset_index()


def evaluate_strategies(
    path_frames: list[pd.DataFrame],
    rates: pd.DataFrame,
    horizons: tuple[int, ...],
    settings: dict,
    min_edge: float,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Outcomes and summary of every strategy, with one model rule per frame of ``path_frames``.

    The realised paths come from the first frame (all frames share origins and actuals);
    ``settings`` is the ``strategies`` section (``target_pct``, ``basis_days``, ``cvar_level``).
    Choices are per USD (``usd_amount`` 1), so results are COP per USD.
    """
    choices = pd.concat(
        [evaluate_settlement(frame, horizons, 1.0, min_edge) for frame in path_frames]
    )
    outcomes = strategy_outcomes(
        path_frames[0], rates, horizons, settings["target_pct"], settings["basis_days"], choices
    )
    return outcomes, strategy_summary(outcomes, settings["cvar_level"])


def _forward(
    rates: pd.DataFrame, origin: pd.Timestamp, spot: float, days: int, basis_days: int
) -> float | None:
    if origin not in rates.index:
        return None
    cop, usd = rates.loc[origin, ["cop_rate_pct", "usd_rate_pct"]]
    if not (np.isfinite(cop) and np.isfinite(usd)):
        return None
    return spot * (1 + cop / 100 * days / basis_days) / (1 + usd / 100 * days / basis_days)
