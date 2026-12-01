"""Walk-forward evaluation of the deep-learning sequence models on the protocol grid.

For each evaluated partition, one model is trained on the earlier partitions only (validation:
train; test: train + validation) and predicts every origin/horizon of ``evaluation_targets``, so
the table lines up row by row with persistence, ARIMA and Ridge. A training sample needs its
whole target vector inside the training data, so the last ``max(horizons)`` training origins are
not samples. Early stopping uses the training origins from ``early_stopping_start`` on; earlier
origins whose targets reach that date are dropped (embargo). The model is not refitted inside the
evaluated partition, as for Ridge.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from utils.models.sequence import (
    FittedSequenceModel,
    SequenceConfig,
    build_windows,
    fit_sequence_model,
    observation_features,
    scaled_targets,
    weekday_one_hot,
)

from .metrics import interval_coverage, mae, pinball_loss, rmse
from .persistence import evaluation_targets
from .protocol import ProtocolResult


def quantile_column(quantile: float) -> str:
    """Name of the prediction column for one quantile, e.g. ``q_0.1``."""
    return f"q_{quantile:g}"


def _training_samples(
    result: ProtocolResult,
    features: pd.DataFrame,
    config: SequenceConfig,
    training_partitions: tuple[str, ...],
    early_stopping_start: pd.Timestamp,
):
    levels = result.series
    dates = levels.index
    training_start = min(result.partitions[name].index.min() for name in training_partitions)
    training_end = max(result.partitions[name].index.max() for name in training_partitions)
    longest = max(config.horizons)
    positions = [
        position
        for position in range(len(levels) - longest)
        if training_start <= dates[position] and dates[position + longest] <= training_end
    ]
    windows = build_windows(features, positions, config.window, config.channels)
    static = weekday_one_hot(dates[positions])
    targets = scaled_targets(levels, features["vol_next"], positions, config.horizons)
    # origins inside the EWMA warm-up or the first window have no complete sample: not samples
    complete = ~(np.isnan(windows).any(axis=(1, 2)) | np.isnan(targets).any(axis=1))
    origin_dates = dates[positions][complete]
    last_target_dates = dates[np.asarray(positions) + longest][complete]
    stop_mask = np.asarray(origin_dates >= early_stopping_start)
    fit_mask = np.asarray(last_target_dates < early_stopping_start)
    return windows[complete], static[complete], targets[complete], fit_mask, stop_mask


def evaluate_sequence(
    result: ProtocolResult,
    config: SequenceConfig,
    early_stopping_start: str,
    partitions: tuple[str, ...] = ("validation",),
    exogenous: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, FittedSequenceModel]]:
    """Train one model per evaluated partition and forecast its origin/horizon grid.

    Parameters
    ----------
    result:
        The split TRM series from ``TemporalEvaluationProtocol.split``.
    config:
        Architecture and hyperparameters (``SequenceConfig.from_settings``).
    early_stopping_start:
        First origin date of the early-stopping set; it must fall inside the training data of
        every evaluated partition. The caller chooses it per call (a test call needs a later
        date than a validation call).
    partitions:
        Partitions to forecast. Evaluating ``test`` is a one-time decision made after selection.
    exogenous:
        Features known at each origin (the model dataset), indexed like ``result.series``. Its
        ``config.exogenous`` columns become extra window channels; an origin whose window has a
        missing exogenous value is not a sample and is not forecast.

    Returns the prediction table (persistence columns plus ``prediction`` = median, one column
    per quantile, ``model`` and ``status``), the metrics by partition and horizon, and the fitted
    model of each partition.
    """
    order = tuple(result.partitions)
    stop_start = pd.Timestamp(early_stopping_start)
    features = observation_features(result.series, config.ewma_decay, config.ewma_warmup)
    if config.exogenous:
        if exogenous is None or not set(config.exogenous) <= set(exogenous.columns):
            raise ValueError("exogenous must contain every column listed in config.exogenous")
        features = features.join(exogenous[list(config.exogenous)].reindex(features.index))
    vol_next = features["vol_next"].to_numpy(dtype=float)
    rows: list[pd.DataFrame] = []
    fitted: dict[str, FittedSequenceModel] = {}
    for partition in partitions:
        if partition not in order:
            raise ValueError(f"unknown partition: {partition}")
        training_partitions = order[: order.index(partition)]
        if not training_partitions:
            raise ValueError(f"partition {partition!r} has no earlier training partition")
        samples = _training_samples(result, features, config, training_partitions, stop_start)
        model = fit_sequence_model(*samples, config=config)
        fitted[partition] = model

        targets = evaluation_targets(result, config.horizons, (partition,))
        origin_dates = pd.DatetimeIndex(pd.to_datetime(targets["forecast_origin"].unique()))
        origin_positions = result.series.index.get_indexer(origin_dates)
        windows = build_windows(features, origin_positions, config.window, config.channels)
        complete = ~np.isnan(windows).any(axis=(1, 2)) & np.isfinite(vol_next[origin_positions])
        forecasts = np.full(
            (len(origin_dates), len(config.horizons), len(config.quantiles)), np.nan
        )
        if complete.any():
            forecasts[complete] = model.predict(
                windows[complete], weekday_one_hot(origin_dates[complete])
            )
        horizon_index = {horizon: column for column, horizon in enumerate(config.horizons)}
        origin_index = {date.date().isoformat(): row for row, date in enumerate(origin_dates)}
        frame = targets.copy()
        origin_rows = frame["forecast_origin"].map(origin_index).to_numpy()
        horizon_columns = frame["horizon"].map(horizon_index).to_numpy()
        origin_levels = result.series.to_numpy(dtype=float)[origin_positions][origin_rows]
        scale = vol_next[origin_positions][origin_rows] * np.sqrt(frame["horizon"].to_numpy())
        for column, quantile in enumerate(config.quantiles):
            scaled = forecasts[origin_rows, horizon_columns, column]
            frame[quantile_column(quantile)] = origin_levels * np.exp(scaled * scale)
        frame["prediction"] = frame[quantile_column(0.5)]
        frame["model"] = config.name
        frame["status"] = np.where(complete[origin_rows], "ok", "insufficient_history")
        frame["error"] = frame["actual"] - frame["prediction"]
        rows.append(frame)
    predictions = pd.concat(rows, ignore_index=True)
    return predictions, sequence_metrics(predictions, config.quantiles), fitted


def sequence_metrics(predictions: pd.DataFrame, quantiles: tuple[float, ...]) -> pd.DataFrame:
    """MAE, RMSE, mean pinball loss and outer-interval coverage by partition and horizon."""
    low, high = quantile_column(min(quantiles)), quantile_column(max(quantiles))
    metric_rows = []
    for (partition, horizon), group in predictions.groupby(["partition", "horizon"], sort=True):
        ok = group.loc[group["status"] == "ok"]
        row = {
            "partition": partition,
            "horizon": int(horizon),
            "observations": len(ok),
            "failed_predictions": len(group) - len(ok),
        }
        if not ok.empty:
            row.update(
                {
                    "mae": mae(ok["actual"], ok["prediction"]),
                    "rmse": rmse(ok["actual"], ok["prediction"]),
                    "pinball": float(
                        np.mean(
                            [
                                pinball_loss(ok["actual"], ok[quantile_column(q)], q)
                                for q in quantiles
                            ]
                        )
                    ),
                    "coverage": interval_coverage(ok["actual"], ok[low], ok[high]),
                }
            )
        metric_rows.append(row)
    return pd.DataFrame(metric_rows)
