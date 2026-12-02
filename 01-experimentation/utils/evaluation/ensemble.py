"""Iteration 2: the CNN-width + EWMA-shape ensemble and its probabilistic scores (notebook 1_6).

The quantile network forecasts each horizon apart, so it gives a calibrated width but no joint
scenarios; the EWMA paths give joint scenarios. ``interval_widths`` turns the network's forecasts
into the per-origin widths that ``evaluate_trajectories(interval_widths=...)`` imposes on the
paths. ``probabilistic_scores`` compares models on exactly the same (origin, horizon) pairs.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .protocol import ProtocolResult
from .sequence import sequence_metrics
from .trajectories import best_day_scores, evaluate_trajectories

KEYS = ["forecast_origin", "horizon"]
ENSEMBLE_NAME = "ensemble_cnn_ewma"


def interval_widths(
    predictions: pd.DataFrame, horizons: tuple[int, ...], low_column: str, high_column: str
) -> dict[str, np.ndarray]:
    """``log(high / low)`` per horizon for every origin with all ``horizons`` forecast (status ok).

    Both quantiles are known at the origin, so the width is too.
    """
    widths = {}
    usable = predictions.loc[predictions["status"] == "ok"]
    for origin, group in usable.groupby("forecast_origin", sort=True):
        if sorted(group["horizon"]) != sorted(horizons):
            continue
        group = group.sort_values("horizon")
        widths[origin] = np.log(group[high_column] / group[low_column]).to_numpy(dtype=float)
    return widths


def on_common_pairs(frames: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Each frame restricted to the (origin, horizon) pairs that every frame forecast (ok)."""
    indexes = [
        pd.MultiIndex.from_frame(frame.loc[frame["status"] == "ok", KEYS])
        for frame in frames.values()
    ]
    common = indexes[0]
    for index in indexes[1:]:
        common = common.intersection(index)
    return {
        name: frame.loc[pd.MultiIndex.from_frame(frame[KEYS]).isin(common)].sort_values(KEYS)
        for name, frame in frames.items()
    }


def touch_outcomes(frame: pd.DataFrame, touch_pct: float) -> tuple[pd.Series, pd.Series]:
    """Whether the realised daily TRM reached ``origin * (1 +/- touch_pct / 100)`` by each horizon.

    ``frame`` must hold every horizon of each origin, sorted by origin and horizon.
    """
    by_origin = frame.groupby("forecast_origin")["actual"]
    up = by_origin.cummax() >= frame["origin_level"] * (1 + touch_pct / 100)
    down = by_origin.cummin() <= frame["origin_level"] * (1 - touch_pct / 100)
    return up.astype(float), down.astype(float)


def probabilistic_scores(
    frames: dict[str, pd.DataFrame], quantiles: tuple[float, ...], touch_pct: float
) -> tuple[pd.DataFrame, float]:
    """MAE, mean pinball, coverage and touch Brier per model on common pairs, and persistence MAE.

    Frames are already on common pairs (``on_common_pairs``). Pinball and coverage average the
    per-horizon values. The touch Brier score averages the up and down touch events over all
    pairs; only frames with ``p_touch_up`` (path models) get one. Persistence is the origin level,
    read from any path frame (``origin_level``).
    """
    rows, persistence_mae = [], np.nan
    for name, frame in frames.items():
        metrics = sequence_metrics(frame, quantiles)
        row = {
            "model": name,
            "pairs": len(frame),
            "mae": metrics["mae"].mean(),
            "pinball": metrics["pinball"].mean(),
            "coverage": metrics["coverage"].mean(),
        }
        if "origin_level" in frame:
            persistence_mae = float(
                (frame["actual"] - frame["origin_level"])
                .abs()
                .groupby(frame["horizon"])
                .mean()
                .mean()
            )
        if "p_touch_up" in frame:
            up, down = touch_outcomes(frame, touch_pct)
            errors = np.r_[(frame["p_touch_up"] - up) ** 2, (frame["p_touch_down"] - down) ** 2]
            row["brier_touch"] = float(np.mean(errors))
            row["touch_rate"] = float(np.mean(np.r_[up, down]))
        rows.append(row)
    table = pd.DataFrame(rows).set_index("model")
    table["mae_improvement_vs_persistence"] = 1 - table["mae"] / persistence_mae
    return table, persistence_mae


def paths_and_ensemble(
    result: ProtocolResult,
    config: dict,
    widths: dict[str, np.ndarray],
    horizons: tuple[int, ...],
    quantiles: tuple[float, ...],
    partition: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The plain paths and the ensemble (paths rescaled to ``widths``) on one partition.

    Both use ``ensemble.paths_method``, the ``trajectories`` settings and the same per-origin
    seeds, so they differ only by the rescaling; both carry the touch probabilities at
    ``ensemble.touch_pct``.
    """
    settings = config["ensemble"]
    common = {
        "result": result,
        "method": settings["paths_method"],
        "settings": config["trajectories"],
        "garch_settings": config["garch"],
        "horizons": horizons,
        "quantiles": quantiles,
        "partitions": (partition,),
        "touch_pct": settings["touch_pct"],
    }
    paths = evaluate_trajectories(**common)
    ensemble = evaluate_trajectories(**common, model_name=ENSEMBLE_NAME, interval_widths=widths)
    return paths, ensemble


def best_day_skill(
    frames: list[pd.DataFrame], horizons: tuple[int, ...], climatology: dict[str, np.ndarray]
) -> pd.DataFrame:
    """Mean Brier score of P(best day) per model and operation, against the train calendar.

    ``skill = 1 - brier / brier_baseline`` (positive beats the calendar).
    """
    scores = pd.concat([best_day_scores(frame, horizons, climatology) for frame in frames])
    table = scores.groupby(["model", "operation"])[["brier", "brier_baseline"]].mean()
    table["skill"] = 1 - table["brier"] / table["brier_baseline"]
    return table


def known_value_share(frame: pd.DataFrame, known_value: pd.Series) -> float:
    """Share of (origin, horizon) pairs whose target day repeats the previous TRM (known in advance).

    ``known_value`` is the dataset's boolean column indexed by business day.
    """
    dates = pd.to_datetime(frame["target_date"])
    return float(known_value.reindex(dates).fillna(False).astype(bool).mean())
