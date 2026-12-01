from __future__ import annotations

import numpy as np
import pytest

from utils.evaluation.comparison import (
    clark_west,
    diebold_mariano,
    long_run_variance,
    pesaran_timmermann,
)

SEED = 11


def test_long_run_variance_white_noise_close_to_variance():
    rng = np.random.default_rng(SEED)
    noise = rng.normal(size=20000)
    assert long_run_variance(noise, lags=0) == pytest.approx(1.0, rel=0.05)
    assert long_run_variance(noise, lags=4) == pytest.approx(1.0, rel=0.1)


def test_long_run_variance_counts_overlap_of_moving_sums():
    # a sum of h consecutive white-noise shocks has long-run variance h**2
    rng = np.random.default_rng(SEED)
    shocks = rng.normal(size=50000)
    overlapping = np.convolve(shocks, np.ones(5), mode="valid")
    assert long_run_variance(overlapping, lags=4) == pytest.approx(25.0, rel=0.1)


def test_diebold_mariano_sign_and_significance():
    rng = np.random.default_rng(SEED)
    actual = rng.normal(size=2000)
    good = actual + rng.normal(scale=0.5, size=2000)
    bad = actual + rng.normal(scale=1.0, size=2000)
    result = diebold_mariano(actual, good, bad, horizon=1)
    assert result["statistic"] < -5 and result["pvalue"] < 1e-6
    same = diebold_mariano(actual, good, good + 0.0, horizon=1)
    assert np.isnan(same["statistic"])


def test_diebold_mariano_equal_accuracy_is_not_rejected():
    rng = np.random.default_rng(SEED)
    actual = rng.normal(size=3000)
    first = actual + rng.normal(size=3000)
    second = actual + rng.normal(size=3000)
    assert diebold_mariano(actual, first, second, horizon=3, loss="absolute")["pvalue"] > 0.01


def test_diebold_mariano_validates_inputs():
    with pytest.raises(ValueError):
        diebold_mariano([1.0, 2.0], [1.0], [1.0, 2.0], horizon=1)
    with pytest.raises(ValueError):
        diebold_mariano(np.zeros(50), np.zeros(50), np.ones(50), horizon=1, loss="huber")
    with pytest.raises(ValueError):
        diebold_mariano(np.zeros(5), np.zeros(5), np.ones(5), horizon=3)


def test_clark_west_detects_a_useful_nested_model():
    rng = np.random.default_rng(SEED)
    signal = rng.normal(size=2000)
    actual = 0.5 * signal + rng.normal(size=2000)
    restricted = np.zeros(2000)  # the random walk forecasts no change
    unrestricted = 0.5 * signal
    result = clark_west(actual, restricted, unrestricted, horizon=1)
    assert result["statistic"] > 3
    assert result["pvalue"] < 0.01
    assert result["observations"] == 2000


def test_clark_west_corrects_the_noise_of_a_useless_nested_model():
    # The larger model only adds estimation noise: its MSPE is higher (DM favours persistence),
    # but under the Clark-West adjustment it is no longer rejected in favour of persistence.
    rng = np.random.default_rng(SEED)
    actual = rng.normal(size=4000)
    restricted = np.zeros(4000)
    unrestricted = rng.normal(scale=0.3, size=4000)
    assert diebold_mariano(actual, restricted, unrestricted, horizon=1)["statistic"] < -3
    result = clark_west(actual, restricted, unrestricted, horizon=1)
    assert abs(result["statistic"]) < 3
    assert result["pvalue"] > 0.01


def test_pesaran_timmermann_skill_and_chance():
    rng = np.random.default_rng(SEED)
    actual = rng.normal(size=2000)
    informative = actual + rng.normal(scale=0.5, size=2000)
    skill = pesaran_timmermann(actual, informative)
    assert skill["hit_rate"] > 0.75 and skill["pvalue"] < 1e-6
    chance = pesaran_timmermann(actual, rng.normal(size=2000))
    assert chance["pvalue"] > 0.01


def test_pesaran_timmermann_is_undefined_for_a_flat_forecast():
    result = pesaran_timmermann(np.array([0.1, -0.2, 0.3]), np.zeros(3))
    assert np.isnan(result["statistic"])
