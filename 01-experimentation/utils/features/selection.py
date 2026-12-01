"""Feature selection for the model inputs, on the train partition only.

Rows are origins of the model dataset (Colombian business days). The target for horizon h is the
log return of the TRM from the origin to h business days later. Selection never reads validation
or test: it fits a fast proxy model on train origins before ``stop_start`` (an embargo drops
origins whose targets reach ``stop_start``) and scores it on train origins from ``stop_start``
to the end of train whose targets stay inside train. Validation is kept for choosing the final
model, so it is not reused twice.

The proxy is scikit-learn's ``HistGradientBoostingRegressor``, which is nonlinear and accepts
missing values. Two methods are offered:

- ``noise_probe_selection``: add random Gaussian and uniform columns; a feature is kept when its
  permutation importance on the scoring rows beats the best noise column in at least
  ``keep_share`` of the seeds (a Boruta-style test against pure noise).
- ``forward_selection``: starting from the base (TRM-only) features, add the candidate that most
  lowers the proxy's scoring MAE, and stop when the relative gain falls under ``tolerance``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import pandas as pd


def forward_log_returns(levels: pd.Series, horizons: Sequence[int]) -> pd.DataFrame:
    """Columns ``h{h}``: log return from each row to ``h`` rows later (NaN past the end)."""
    log_levels = np.log(levels.astype(float))
    return pd.DataFrame({f"h{h}": log_levels.shift(-h) - log_levels for h in horizons})


def selection_masks(
    index: pd.DatetimeIndex, stop_start, train_end, max_horizon: int
) -> tuple[np.ndarray, np.ndarray]:
    """Boolean masks of the fitting and scoring rows (see the module docstring).

    The target of row ``i`` is row ``i + max_horizon``; rows whose target is past the index or
    past the cut it must respect are excluded.
    """
    stop_start, train_end = pd.Timestamp(stop_start), pd.Timestamp(train_end)
    positions = np.arange(len(index))
    target_position = positions + max_horizon
    has_target = target_position < len(index)
    target_date = pd.DatetimeIndex(
        np.where(has_target, index[np.minimum(target_position, len(index) - 1)], pd.NaT)
    )
    fit = has_target & (index < stop_start) & (target_date < stop_start)
    score = has_target & (index >= stop_start) & (index <= train_end) & (target_date <= train_end)
    return np.asarray(fit), np.asarray(score)


def _proxy(model_params: Mapping, seed: int):
    from sklearn.ensemble import HistGradientBoostingRegressor

    return HistGradientBoostingRegressor(early_stopping=False, random_state=seed, **model_params)


def _complete(y: pd.Series, mask: np.ndarray) -> np.ndarray:
    return mask & y.notna().to_numpy()


def noise_probe_selection(
    features: pd.DataFrame,
    targets: pd.DataFrame,
    fit_mask: np.ndarray,
    score_mask: np.ndarray,
    noise_columns: int,
    seeds: Sequence[int],
    keep_share: float,
    permutation_repeats: int,
    model_params: Mapping,
) -> pd.DataFrame:
    """Importance of each feature against random noise columns, averaged over the target columns.

    Returns one row per real feature: mean importance, the number of seeds in which it beat the
    best noise column, and ``selected``.
    """
    from sklearn.inspection import permutation_importance

    if noise_columns < 1 or not seeds:
        raise ValueError("noise_columns and seeds must be positive")
    wins = pd.Series(0, index=features.columns, dtype=int)
    importance_sum = pd.Series(0.0, index=features.columns)
    for seed in seeds:
        rng = np.random.default_rng(seed)
        noise = {f"noise_normal_{k}": rng.normal(size=len(features)) for k in range(noise_columns)}
        noise |= {
            f"noise_uniform_{k}": rng.uniform(size=len(features)) for k in range(noise_columns)
        }
        augmented = features.assign(**noise)
        seed_importance = pd.Series(0.0, index=augmented.columns)
        for column in targets.columns:
            y = targets[column]
            fit_rows, score_rows = _complete(y, fit_mask), _complete(y, score_mask)
            model = _proxy(model_params, seed).fit(augmented[fit_rows], y[fit_rows])
            result = permutation_importance(
                model,
                augmented[score_rows],
                y[score_rows],
                scoring="neg_mean_absolute_error",
                n_repeats=permutation_repeats,
                random_state=seed,
            )
            seed_importance += pd.Series(result.importances_mean, index=augmented.columns)
        seed_importance /= len(targets.columns)
        threshold = seed_importance[list(noise)].max()
        real = seed_importance[features.columns]
        wins += (real > threshold).astype(int)
        importance_sum += real
    table = pd.DataFrame(
        {
            "mean_importance": importance_sum / len(seeds),
            "wins": wins,
            "win_share": wins / len(seeds),
        }
    )
    table["selected"] = table["win_share"] >= keep_share
    return table.sort_values("mean_importance", ascending=False)


def _score(
    features: pd.DataFrame,
    targets: pd.DataFrame,
    columns: list[str],
    fit_mask: np.ndarray,
    score_mask: np.ndarray,
    model_params: Mapping,
    seed: int,
) -> float:
    errors = []
    for column in targets.columns:
        y = targets[column]
        fit_rows, score_rows = _complete(y, fit_mask), _complete(y, score_mask)
        model = _proxy(model_params, seed).fit(features.loc[fit_rows, columns], y[fit_rows])
        prediction = model.predict(features.loc[score_rows, columns])
        errors.append(float(np.mean(np.abs(y[score_rows].to_numpy() - prediction))))
    return float(np.mean(errors))


def forward_selection(
    features: pd.DataFrame,
    targets: pd.DataFrame,
    fit_mask: np.ndarray,
    score_mask: np.ndarray,
    base: Sequence[str],
    candidates: Sequence[str],
    tolerance: float,
    max_features: int,
    model_params: Mapping,
    seed: int,
) -> pd.DataFrame:
    """Greedy forward selection; one row per step with the feature added and the scoring MAE.

    Step 0 is the base set. Selection stops when no candidate lowers the mean scoring MAE by at
    least ``tolerance`` (relative), or after ``max_features`` additions.
    """
    selected = list(base)
    remaining = [c for c in candidates if c not in selected]
    current = _score(features, targets, selected, fit_mask, score_mask, model_params, seed)
    steps = [{"step": 0, "added": None, "mae": current, "relative_gain": np.nan}]
    while remaining and len(steps) <= max_features:
        trial = {
            c: _score(features, targets, selected + [c], fit_mask, score_mask, model_params, seed)
            for c in remaining
        }
        best = min(trial, key=trial.get)
        gain = (current - trial[best]) / current
        if gain < tolerance:
            break
        selected.append(best)
        remaining.remove(best)
        current = trial[best]
        steps.append({"step": len(steps), "added": best, "mae": current, "relative_gain": gain})
    return pd.DataFrame(steps)
