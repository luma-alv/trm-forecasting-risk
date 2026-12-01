from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from utils.features.selection import (
    forward_log_returns,
    forward_selection,
    noise_probe_selection,
    selection_masks,
)

SEED = 5
PARAMS = {"max_iter": 60, "learning_rate": 0.1, "max_leaf_nodes": 8, "min_samples_leaf": 20}


def _synthetic(n: int = 1200):
    rng = np.random.default_rng(SEED)
    index = pd.bdate_range("2015-01-01", periods=n)
    features = pd.DataFrame(
        {
            "signal": rng.normal(size=n),
            "useless_a": rng.normal(size=n),
            "useless_b": rng.uniform(size=n),
        },
        index=index,
    )
    targets = pd.DataFrame({"h1": 0.8 * features["signal"] + 0.3 * rng.normal(size=n)}, index=index)
    fit_mask = np.arange(n) < 800
    score_mask = np.arange(n) >= 800
    return features, targets, fit_mask, score_mask


def test_forward_log_returns_are_cumulative_and_nan_at_the_end():
    levels = pd.Series([100.0, 110.0, 121.0], index=pd.bdate_range("2020-01-01", periods=3))
    returns = forward_log_returns(levels, (1, 2))
    assert returns["h2"].iloc[0] == pytest.approx(np.log(1.21))
    assert returns["h1"].isna().tolist() == [False, False, True]


def test_selection_masks_respect_the_embargo_and_the_end_of_train():
    index = pd.bdate_range("2020-01-01", "2020-12-31")
    fit, score = selection_masks(
        index, stop_start="2020-07-01", train_end="2020-10-30", max_horizon=5
    )
    assert not (fit & score).any()
    assert index[fit].max() < pd.Timestamp("2020-07-01") - pd.offsets.BDay(4)
    assert index[score].min() >= pd.Timestamp("2020-07-01")
    # no scoring row has a target after the end of train, so validation is never read
    assert index[score].max() <= pd.Timestamp("2020-10-30") - pd.offsets.BDay(5)


def test_noise_probes_keep_the_signal_and_drop_the_noise():
    features, targets, fit_mask, score_mask = _synthetic()
    table = noise_probe_selection(
        features,
        targets,
        fit_mask,
        score_mask,
        noise_columns=3,
        seeds=[0, 1, 2],
        keep_share=0.6,
        permutation_repeats=3,
        model_params=PARAMS,
    )
    assert table.loc["signal", "selected"]
    assert not table.loc["useless_a", "selected"]
    assert not table.loc["useless_b", "selected"]
    assert set(table.index) == set(features.columns)  # noise columns are not reported


def test_forward_selection_adds_the_signal_then_stops():
    features, targets, fit_mask, score_mask = _synthetic()
    features["base"] = np.random.default_rng(1).normal(size=len(features))
    steps = forward_selection(
        features,
        targets,
        fit_mask,
        score_mask,
        base=["base"],
        candidates=["signal", "useless_a", "useless_b"],
        tolerance=0.01,
        max_features=3,
        model_params=PARAMS,
        seed=0,
    )
    assert steps.loc[1, "added"] == "signal"
    assert steps["mae"].is_monotonic_decreasing
    assert "useless_a" not in steps["added"].tolist()


def test_selection_ignores_rows_outside_the_masks():
    # rows outside both masks (here 700-799, as validation would be) must not change the result
    features, targets, fit_mask, score_mask = _synthetic()
    fit_mask[700:800] = False
    garbage = features.copy()
    garbage.iloc[700:800] = 1e6
    kwargs = {
        "base": ["useless_a"],
        "candidates": ["signal", "useless_b"],
        "tolerance": 0.01,
        "max_features": 2,
        "model_params": PARAMS,
        "seed": 0,
    }
    first = forward_selection(features, targets, fit_mask, score_mask, **kwargs)
    second = forward_selection(garbage, targets, fit_mask, score_mask, **kwargs)
    pd.testing.assert_frame_equal(first, second)
