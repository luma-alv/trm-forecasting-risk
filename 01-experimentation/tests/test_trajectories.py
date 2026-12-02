from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from utils.evaluation.protocol import PartitionSpec, TemporalEvaluationProtocol
from utils.evaluation.trajectories import (
    best_day_scores,
    climatological_best_day,
    evaluate_trajectories,
)
from utils.models.trajectories import (
    VarianceRecursion,
    best_day_probabilities,
    bootstrap_paths,
    filtered_paths,
)

HORIZONS = (1, 2, 3, 4, 5)
SETTINGS = {
    "n_paths": 400,
    "seed": 7,
    "ewma_decay": 0.94,
    "warmup": 20,
    "min_history": 60,
    "martingale": False,
}
GARCH = {"scale": 100.0, "maxiter": 200, "refit_frequency": 10}


def _levels(n: int, seed: int = 3) -> pd.Series:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2015-01-01", periods=n)
    return pd.Series(4000 * np.exp(np.cumsum(rng.normal(0, 0.006, n))), index=dates, name="trm")


def _result(levels: pd.Series):
    return TemporalEvaluationProtocol(
        as_of_date=levels.index[-1].date().isoformat(),
        horizons=HORIZONS,
        partitions=(
            PartitionSpec("train", levels.index[0].date(), levels.index[299].date()),
            PartitionSpec("validation", levels.index[300].date(), levels.index[-1].date()),
        ),
    ).split(levels)


def test_bootstrap_paths_only_resample_the_history():
    rng = np.random.default_rng(0)
    history = np.array([-0.01, 0.0, 0.02])
    paths = bootstrap_paths(history, horizon=4, n_paths=50, rng=rng)
    steps = np.diff(np.column_stack([np.zeros(50), paths]), axis=1)
    assert paths.shape == (50, 4)
    assert np.isin(np.round(steps, 12), history).all()


def test_ewma_filter_matches_the_recursion_by_hand():
    returns = np.array([0.01, -0.02, 0.03, 0.01, -0.01])
    recursion = VarianceRecursion.ewma(0.9)
    shocks, sigma2_next = recursion.filter(returns, warmup=2)
    sigma2 = np.var(returns[:2], ddof=1)
    expected = []
    for index, value in enumerate(returns):
        if index >= 2:
            expected.append(value / np.sqrt(sigma2))
        sigma2 = 0.1 * value**2 + 0.9 * sigma2
    np.testing.assert_allclose(shocks, expected)
    assert sigma2_next == pytest.approx(sigma2)


def test_filtered_paths_scale_with_the_current_variance():
    rng = np.random.default_rng(1)
    calm = rng.normal(0, 0.005, 300)
    stormy = np.concatenate([calm, rng.normal(0, 0.03, 20)])
    recursion = VarianceRecursion.ewma(0.94)
    spread = [
        filtered_paths(r, recursion, 20, 5, 2000, np.random.default_rng(2))[:, -1].std()
        for r in (calm, stormy)
    ]
    assert spread[1] > 2 * spread[0]


def test_best_day_probabilities_on_known_paths():
    paths = np.array([[0.1, -0.2, 0.3], [-0.5, 0.1, 0.2]])
    lowest, highest = best_day_probabilities(paths)
    np.testing.assert_allclose(lowest, [0.5, 0.5, 0.0])
    np.testing.assert_allclose(highest, [0.0, 0.0, 1.0])


def test_climatological_best_day_of_a_rising_series():
    lowest, highest = climatological_best_day(pd.Series(np.arange(1.0, 30.0)), 5)
    np.testing.assert_allclose(lowest, [1, 0, 0, 0, 0])
    np.testing.assert_allclose(highest, [0, 0, 0, 0, 1])


@pytest.mark.parametrize("method", ["bootstrap", "ewma", "garch"])
def test_trajectory_probabilities_are_valid_and_reproducible(method):
    result = _result(_levels(360))
    first = evaluate_trajectories(result, method, SETTINGS, GARCH, HORIZONS, (0.1, 0.9))
    again = evaluate_trajectories(result, method, SETTINGS, GARCH, HORIZONS, (0.1, 0.9))
    pd.testing.assert_frame_equal(first, again)
    ok = first.loc[first["status"] == "ok"]
    assert not ok.empty
    totals = ok.groupby("forecast_origin")[["p_best_importer", "p_best_exporter"]].sum()
    complete = ok.groupby("forecast_origin")["horizon"].count() == len(HORIZONS)
    np.testing.assert_allclose(totals.loc[complete], 1.0)
    assert (ok["q_0.1"] <= ok["prediction"]).all() and (ok["prediction"] <= ok["q_0.9"]).all()
    assert (ok.loc[ok["horizon"] == 1, "expected_benefit_importer"] == 0).all()


@pytest.mark.parametrize("method", ["bootstrap", "ewma", "garch"])
def test_levels_after_an_origin_do_not_change_its_paths(method):
    levels = _levels(360)
    origin = levels.index[330]
    shocked = levels.copy()
    shocked.loc[shocked.index > origin] *= 1.2
    columns = ["p_best_importer", "p_best_exporter", "expected_benefit_importer", "q_0.1"]
    frames = [
        evaluate_trajectories(_result(s), method, SETTINGS, GARCH, HORIZONS, (0.1,))
        for s in (levels, shocked)
    ]
    before = [f.loc[pd.to_datetime(f["forecast_origin"]) <= origin, columns] for f in frames]
    pd.testing.assert_frame_equal(before[0], before[1])


def test_best_day_scores_against_a_baseline():
    rows = []
    for horizon, actual, p in zip(HORIZONS, [5.0, 3.0, 4.0, 6.0, 7.0], [0, 1, 0, 0, 0]):
        rows.append(
            {"model": "m", "forecast_origin": "2020-01-01", "horizon": horizon, "actual": actual,
             "status": "ok", "p_best_importer": p, "p_best_exporter": p}
        )  # fmt: skip
    uniform = np.full(len(HORIZONS), 0.2)
    scores = best_day_scores(
        pd.DataFrame(rows), HORIZONS, {"importer": uniform, "exporter": uniform}
    )
    importer = scores.set_index("operation").loc["importer"]
    assert importer["best_horizon"] == 2 and importer["brier"] == 0
    assert importer["brier_baseline"] == pytest.approx(0.8)
    exporter = scores.set_index("operation").loc["exporter"]
    assert exporter["best_horizon"] == 5 and exporter["brier"] == pytest.approx(2.0)


def _drifting_returns() -> np.ndarray:
    # strong upward drift, like 2008-2022: mean daily return 0.1 %
    return np.random.default_rng(5).normal(0.001, 0.006, 800)


@pytest.mark.parametrize("kind", ["bootstrap", "ewma"])
def test_martingale_paths_remove_the_historical_drift(kind):
    returns = _drifting_returns()

    def simulate(martingale):
        rng = np.random.default_rng(9)
        if kind == "bootstrap":
            return bootstrap_paths(returns, 10, 4000, rng, martingale)
        return filtered_paths(returns, VarianceRecursion.ewma(0.94), 20, 10, 4000, rng, martingale)

    drifting, driftless = simulate(False), simulate(True)
    # expected level relative to the origin, day by day
    assert np.exp(drifting[:, -1]).mean() > 1.005
    np.testing.assert_allclose(np.exp(driftless).mean(axis=0), 1.0, atol=5e-4)
    # antithetic pairs mirror each other's first step
    first = np.diff(np.column_stack([np.zeros(4000), driftless]), axis=1)[:, 0]
    np.testing.assert_allclose(
        first[:2000] - first[:2000].mean(), -(first[2000:] - first[2000:].mean())
    )


def test_martingale_paths_need_an_even_number_of_paths():
    with pytest.raises(ValueError):
        bootstrap_paths(_drifting_returns(), 5, 101, np.random.default_rng(0), martingale=True)


def test_driftless_paths_give_no_expected_benefit_from_waiting():
    result = _result(_levels(360))
    settings = SETTINGS | {"martingale": True}
    frame = evaluate_trajectories(result, "ewma", settings, GARCH, HORIZONS, (0.1,))
    ok = frame.loc[frame["status"] == "ok"]
    relative = ok["expected_benefit_exporter"] / ok["origin_level"]
    assert relative.abs().max() < 5e-4
    np.testing.assert_allclose(
        ok["expected_benefit_importer"], -ok["expected_benefit_exporter"], atol=1e-9
    )
