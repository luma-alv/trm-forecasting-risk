"""Walk-forward evaluation of the momentum forecasts (``utils.models.momentum``).

Forecasts are computed on the full business-day TRM (train history included) and read at the
origins of the requested partitions, on the same origin/target grid as every other model
(``evaluation_targets``). Each forecast uses only levels up to its origin; ``actual`` is attached
for scoring only.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from utils.models.momentum import momentum_log_changes

from .persistence import evaluation_targets
from .protocol import ProtocolResult


def evaluate_momentum(
    result: ProtocolResult,
    lookback: int,
    mode: str,
    horizons: tuple[int, ...],
    min_pairs: int,
    partitions: tuple[str, ...] = ("validation",),
) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    """Point forecasts per (origin, horizon) and the forecast log changes per origin.

    The second output maps each origin (ISO date) to its forecast log changes for horizons
    ``1 .. max(horizons)``, the drift that ``evaluate_trajectories`` adds to the paths. Rows
    without a forecast (not enough history for the slope) have status ``insufficient_history``.
    """
    log_levels = np.log(result.series.to_numpy(dtype=float))
    every_horizon = tuple(range(1, max(horizons) + 1))
    changes = momentum_log_changes(log_levels, lookback, mode, every_horizon, min_pairs)
    position = {date.date().isoformat(): index for index, date in enumerate(result.series.index)}
    targets = evaluation_targets(result, horizons, partitions)
    origin_positions = targets["forecast_origin"].map(position).to_numpy()
    change = changes[origin_positions, targets["horizon"].to_numpy() - 1]
    predictions = targets.assign(
        prediction=np.exp(log_levels[origin_positions] + change),
        model=f"momentum_{mode}_{lookback}",
        status=np.where(np.isfinite(change), "converged", "insufficient_history"),
    )
    origins = set(targets["forecast_origin"])
    drift = {
        origin: changes[index]
        for origin, index in position.items()
        if origin in origins and np.isfinite(changes[index]).all()
    }
    return predictions, drift
