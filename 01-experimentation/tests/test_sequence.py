from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from utils.business.evaluation import evaluate_business_value
from utils.evaluation.metrics import interval_coverage, pinball_loss
from utils.evaluation.persistence import evaluate_persistence
from utils.evaluation.protocol import PartitionSpec, TemporalEvaluationProtocol
from utils.evaluation.sequence import evaluate_sequence, quantile_column
from utils.models.sequence import (
    SequenceConfig,
    build_windows,
    fit_sequence_model,
    observation_features,
    scaled_targets,
    weekday_one_hot,
)

SEED = 3
HORIZONS = (1, 2, 3)


def _levels(n: int = 400) -> pd.Series:
    rng = np.random.default_rng(SEED)
    returns = rng.normal(0.0, 0.006, n)
    return pd.Series(
        4000 * np.exp(np.cumsum(returns)), index=pd.bdate_range("2015-01-01", periods=n)
    )


def _config(architecture: str = "gru", **changes) -> SequenceConfig:
    values = {
        "architecture": architecture,
        "window": 10,
        "hidden_size": 8,
        "horizons": HORIZONS,
        "quantiles": (0.1, 0.5, 0.9),
        "ewma_decay": 0.94,
        "ewma_warmup": 10,
        "dropout": 0.0,
        "learning_rate": 0.01,
        "batch_size": 64,
        "max_epochs": 5,
        "patience": 2,
        "gradient_clip": 1.0,
        "seed": SEED,
    }
    values.update(changes)
    return SequenceConfig(**values)


def test_config_validates_values():
    with pytest.raises(ValueError):
        _config("transformer")
    with pytest.raises(ValueError):
        _config(quantiles=(0.1, 0.9))
    assert _config("lstm").name == "lstm_w10_h8"


def test_observation_features_use_only_the_past():
    levels = _levels()
    features = observation_features(levels, decay=0.94, warmup=10)
    assert features.index.equals(levels.index)
    assert features.iloc[:11].isna().all(axis=None)  # first level has no return, then warm-up
    origin = 200
    shocked = levels.copy()
    shocked.iloc[origin + 1 :] *= 1.5
    shocked_features = observation_features(shocked, decay=0.94, warmup=10)
    pd.testing.assert_frame_equal(features.iloc[: origin + 1], shocked_features.iloc[: origin + 1])


def test_windows_end_at_the_origin_and_ignore_the_future():
    levels = _levels()
    features = observation_features(levels, decay=0.94, warmup=10)
    windows = build_windows(features, [100, 5], window=10)
    assert windows.shape == (2, 10, 3)
    np.testing.assert_allclose(windows[0, -1, 0], features["scaled_return"].iloc[100])
    assert np.isnan(windows[1]).all()  # window would start before the series
    shocked = levels.copy()
    shocked.iloc[101:] *= 2
    shocked_windows = build_windows(observation_features(shocked, 0.94, 10), [100], window=10)
    np.testing.assert_array_equal(windows[:1], shocked_windows)


def test_scaled_targets_are_cumulative_and_volatility_scaled():
    levels = _levels()
    features = observation_features(levels, decay=0.94, warmup=10)
    targets = scaled_targets(levels, features["vol_next"], [100, len(levels) - 2], HORIZONS)
    expected = np.log(levels.iloc[103] / levels.iloc[100]) / (
        features["vol_next"].iloc[100] * np.sqrt(3)
    )
    assert targets[0, 2] == pytest.approx(expected)
    assert np.isnan(targets[1, 1:]).all() and np.isfinite(targets[1, 0])


def test_weekday_one_hot():
    encoded = weekday_one_hot(pd.DatetimeIndex(["2026-12-01", "2026-12-05"]))
    assert encoded.shape == (2, 7)
    assert encoded[0, 1] == 1 and encoded[1, 5] == 1 and encoded.sum() == 2


@pytest.mark.parametrize("architecture", ["mlp", "cnn1d", "lstm", "gru"])
def test_every_architecture_trains_and_predicts_sorted_quantiles(architecture):
    rng = np.random.default_rng(SEED)
    windows = rng.normal(size=(120, 10, 3))
    static = weekday_one_hot(pd.bdate_range("2020-01-01", periods=120))
    targets = rng.normal(size=(120, len(HORIZONS)))
    fit_mask = np.arange(120) < 90
    model = fit_sequence_model(windows, static, targets, fit_mask, ~fit_mask, _config(architecture))
    forecast = model.predict(windows[:4], static[:4])
    assert forecast.shape == (4, len(HORIZONS), 3)
    assert (np.diff(forecast, axis=-1) >= 0).all()
    assert 1 <= model.best_epoch <= len(model.history)


def test_training_is_reproducible_with_the_seed():
    rng = np.random.default_rng(SEED)
    windows = rng.normal(size=(80, 10, 3))
    static = weekday_one_hot(pd.bdate_range("2020-01-01", periods=80))
    targets = rng.normal(size=(80, len(HORIZONS)))
    fit_mask = np.arange(80) < 60
    first = fit_sequence_model(windows, static, targets, fit_mask, ~fit_mask, _config("lstm"))
    second = fit_sequence_model(windows, static, targets, fit_mask, ~fit_mask, _config("lstm"))
    np.testing.assert_allclose(first.predict(windows, static), second.predict(windows, static))


def test_fit_rejects_overlapping_or_incomplete_samples():
    windows = np.zeros((10, 10, 3))
    static = np.zeros((10, 7))
    targets = np.zeros((10, len(HORIZONS)))
    mask = np.ones(10, dtype=bool)
    with pytest.raises(ValueError):
        fit_sequence_model(windows, static, targets, mask, mask, _config())
    targets[0, 0] = np.nan
    with pytest.raises(ValueError):
        fit_sequence_model(windows, static, targets, mask, ~mask, _config())


def test_input_scaling_is_fitted_on_the_fit_samples_only():
    rng = np.random.default_rng(SEED)
    windows = rng.normal(size=(100, 10, 3))
    windows[80:] += 50  # stopping samples on a very different scale
    static = np.zeros((100, 7))
    targets = rng.normal(size=(100, len(HORIZONS)))
    fit_mask = np.arange(100) < 80
    model = fit_sequence_model(windows, static, targets, fit_mask, ~fit_mask, _config("mlp"))
    np.testing.assert_allclose(model.channel_mean, windows[:80].mean(axis=(0, 1)))


def _protocol_result():
    levels = _levels(700)
    protocol = TemporalEvaluationProtocol(
        as_of_date=levels.index[-1].date().isoformat(),
        horizons=HORIZONS,
        partitions=(
            PartitionSpec("train", levels.index[0].date(), levels.index[449].date()),
            PartitionSpec("validation", levels.index[450].date(), levels.index[-1].date()),
        ),
    )
    return protocol.split(levels)


def test_evaluate_sequence_lines_up_with_persistence_and_business_value():
    result = _protocol_result()
    stop_start = result.partitions["train"].index[350].date().isoformat()
    predictions, metrics, fitted = evaluate_sequence(result, _config("gru"), stop_start)
    persistence, _ = evaluate_persistence(result, HORIZONS)
    persistence = persistence.loc[persistence["partition"] == "validation"]
    keys = ["forecast_origin", "target_date", "horizon", "actual"]
    pd.testing.assert_frame_equal(
        predictions[keys].reset_index(drop=True), persistence[keys].reset_index(drop=True)
    )
    assert (predictions["status"] == "ok").all()
    assert (predictions[quantile_column(0.1)] <= predictions["prediction"]).all()
    assert set(metrics.columns) >= {"mae", "rmse", "pinball", "coverage"}
    assert set(fitted) == {"validation"}
    _, summary = evaluate_business_value(
        predictions, usd_amount=100_000, horizons=HORIZONS, strict=False
    )
    assert not summary.empty


def test_evaluate_sequence_ignores_validation_data_when_training():
    # leakage: shocking every level in the validation partition must leave the model fitted for
    # validation unchanged, because it may only learn from train
    result = _protocol_result()
    stop_start = result.partitions["train"].index[350].date().isoformat()
    _, _, fitted = evaluate_sequence(result, _config("mlp"), stop_start)
    series = result.series.copy()
    series.iloc[450:] *= 1.3
    shocked_result = TemporalEvaluationProtocol(
        as_of_date=series.index[-1].date().isoformat(),
        horizons=HORIZONS,
        partitions=(
            PartitionSpec("train", series.index[0].date(), series.index[449].date()),
            PartitionSpec("validation", series.index[450].date(), series.index[-1].date()),
        ),
    ).split(series)
    _, _, shocked_fitted = evaluate_sequence(shocked_result, _config("mlp"), stop_start)
    rng = np.random.default_rng(SEED)
    probe_windows = rng.normal(size=(5, 10, 3))
    probe_static = weekday_one_hot(pd.bdate_range("2026-01-05", periods=5))
    np.testing.assert_array_equal(
        fitted["validation"].predict(probe_windows, probe_static),
        shocked_fitted["validation"].predict(probe_windows, probe_static),
    )


def test_pinball_and_coverage_metrics():
    actual = np.array([1.0, 2.0, 3.0])
    assert pinball_loss(actual, actual, 0.5) == 0
    assert pinball_loss([1.0], [0.0], 0.9) == pytest.approx(0.9)
    assert pinball_loss([0.0], [1.0], 0.9) == pytest.approx(0.1)
    assert interval_coverage(actual, actual - 1, actual + 1) == 1
    assert interval_coverage(actual, [0, 3, 0], [0.5, 4, 5]) == pytest.approx(1 / 3)
    with pytest.raises(ValueError):
        pinball_loss(actual, actual, 1.0)
    with pytest.raises(ValueError):
        interval_coverage(actual, actual + 1, actual)


def test_evaluate_sequence_adds_exogenous_columns_as_window_channels():
    result = _protocol_result()
    stop_start = result.partitions["train"].index[350].date().isoformat()
    rng = np.random.default_rng(SEED)
    exogenous = pd.DataFrame(
        {"d_driver": rng.normal(size=len(result.series))}, index=result.series.index
    )
    config = _config("gru", exogenous=("d_driver",), feature_set="probe")
    predictions, _, fitted = evaluate_sequence(result, config, stop_start, exogenous=exogenous)
    assert config.name == "gru_w10_h8_probe"
    assert config.channels[-1] == "d_driver"
    assert fitted["validation"].channel_mean.shape == (4,)
    assert (predictions["status"] == "ok").all()
    with pytest.raises(ValueError):
        evaluate_sequence(
            result, config, stop_start, exogenous=exogenous.rename(columns={"d_driver": "x"})
        )


def test_exogenous_values_after_an_origin_do_not_change_its_forecast():
    result = _protocol_result()
    stop_start = result.partitions["train"].index[350].date().isoformat()
    rng = np.random.default_rng(SEED)
    exogenous = pd.DataFrame(
        {"d_driver": rng.normal(size=len(result.series))}, index=result.series.index
    )
    origin = result.partitions["validation"].index[20]
    shocked = exogenous.copy()
    shocked.loc[shocked.index > origin, "d_driver"] += 50.0
    config = _config("mlp", exogenous=("d_driver",), feature_set="probe")
    baseline, _, _ = evaluate_sequence(result, config, stop_start, exogenous=exogenous)
    other, _, _ = evaluate_sequence(result, config, stop_start, exogenous=shocked)
    before = pd.to_datetime(baseline["forecast_origin"]) <= origin
    assert before.any() and (~before).any()
    pd.testing.assert_series_equal(
        baseline.loc[before, "prediction"], other.loc[before, "prediction"]
    )
    assert not baseline.loc[~before, "prediction"].equals(other.loc[~before, "prediction"])
