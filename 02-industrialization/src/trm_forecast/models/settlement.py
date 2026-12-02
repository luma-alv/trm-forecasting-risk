"""Settlement-day rule, promoted from ``utils.business.settlement`` (notebook 1_5).

Given, per settlement day d of a window (index ``d - 1``), the probability that d is the best day
and the mean simulated COP per USD of settling on d instead of day 1, pick one day. 02 keeps its
own copy (CLAUDE.md §4: promotion is one-way and the copies may diverge).
"""

from __future__ import annotations

import numpy as np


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
