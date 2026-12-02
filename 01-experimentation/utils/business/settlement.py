"""Settlement-day decisions from simulated paths, and their realised value against horizon 1.

For each origin the simulation gives, per settlement day d (index ``d - 1``):

- ``p_best``: probability that d is the best day (lowest TRM for importers, highest for
  exporters);
- ``expected_benefit``: mean simulated COP per USD of settling on d instead of day 1 (positive
  is better for the operation; it is 0 on day 1 by construction).

``choose_settlement_day`` turns them into one day; ``evaluate_settlement`` applies it to every
complete origin and reads the realised TRM only after the choice.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def choose_settlement_day(p_best: np.ndarray, expected_benefit: np.ndarray, min_edge: float) -> int:
    """Index (0 = horizon 1) of the day to settle on.

    Rule: take the day with the highest expected benefit and wait for it only if that benefit
    exceeds ``min_edge`` COP per USD; otherwise settle on day 1. Expected benefit, not
    ``argmax(p_best)``, decides because it is what the client earns: for a random walk ``p_best``
    is U-shaped (day 1 or the last day) with no money behind either end. ``p_best`` breaks ties
    between days with the same expected benefit, so the confidence shown to the client points
    the same way as the choice.

    Parameters
    ----------
    p_best:
        Probability of each day being the best day; sums to 1.
    expected_benefit:
        Simulated mean COP per USD of each day against day 1 (``expected_benefit[0] == 0``).
    min_edge:
        Smallest expected benefit, in COP per USD, that justifies waiting instead of settling on
        day 1 (``trajectories.min_edge`` in ``configs/base.json``; non-negative).
    """
    benefit = np.asarray(expected_benefit, dtype=float)
    probability = np.asarray(p_best, dtype=float)
    if benefit.ndim != 1 or benefit.shape != probability.shape or benefit.size == 0:
        raise ValueError("p_best and expected_benefit must be equal-length 1-D arrays")
    if not np.isfinite(benefit).all() or not np.isfinite(probability).all():
        raise ValueError("p_best and expected_benefit must be finite")
    if min_edge < 0:
        raise ValueError("min_edge must be non-negative")
    # lexicographic: highest benefit first, then highest probability of being the best day
    best = int(np.lexsort((-probability, -benefit))[0])
    return best if benefit[best] > min_edge else 0


def evaluate_settlement(
    predictions: pd.DataFrame, horizons: tuple[int, ...], usd_amount: float, min_edge: float
) -> pd.DataFrame:
    """One row per (model, origin, operation): chosen horizon and realised gross COP benefit.

    Only origins with every horizon and status ``ok`` are used. Benefit is
    ``usd_amount * (TRM_1 - TRM_chosen)`` for importers and the opposite for exporters.
    """
    if usd_amount <= 0:
        raise ValueError("usd_amount must be positive")
    rows = []
    usable = predictions.loc[predictions["status"] == "ok"]
    for (model, origin), group in usable.groupby(["model", "forecast_origin"], sort=True):
        if sorted(group["horizon"]) != sorted(horizons):
            continue
        group = group.sort_values("horizon")
        actual = group["actual"].to_numpy()
        for operation, sign in (("importer", 1.0), ("exporter", -1.0)):
            chosen = choose_settlement_day(
                group[f"p_best_{operation}"].to_numpy(),
                group[f"expected_benefit_{operation}"].to_numpy(),
                min_edge,
            )
            rows.append(
                {
                    "model": model,
                    "forecast_origin": origin,
                    "operation": operation,
                    "chosen_horizon": horizons[chosen],
                    "gross_cop_benefit": usd_amount * sign * (actual[0] - actual[chosen]),
                }
            )
    return pd.DataFrame(rows)
