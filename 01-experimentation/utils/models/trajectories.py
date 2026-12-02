"""Joint simulated TRM paths over the next business days, from returns known at the origin.

A path is one possible sequence of the next ``horizon`` log returns. Joint paths (not one
interval per day) are what P(day d is the best day) needs: the best day is a property of the
whole path. Three generators, all random walks in the mean (CLAUDE.md §6, probabilistic baselines):

- ``bootstrap``: i.i.d. resampling of the historical log returns available at the origin.
- ``ewma``: filtered historical simulation. Returns are standardized by the RiskMetrics EWMA
  volatility known before each return; standardized shocks are resampled and rescaled by a
  variance that is updated along each path (an IGARCH(1,1) without constant).
- ``garch``: the same filtered simulation with GARCH(1,1) parameters (``omega``, ``alpha``,
  ``beta``, mean ``mu``) estimated on returns available at the last refit.

With ``martingale`` the paths are driftless: antithetic shocks and a convexity correction keep
the expected TRM level at the origin, consistent with persistence as the point forecast.

Returns are decimal log returns (not scaled by 100). Nothing here reads data after the origin:
callers pass only the history up to it.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class VarianceRecursion:
    """``sigma2[t+1] = omega + alpha * (r[t] - mu)**2 + beta * sigma2[t]``."""

    omega: float
    alpha: float
    beta: float
    mu: float = 0.0

    def __post_init__(self) -> None:
        if self.omega < 0 or self.alpha < 0 or self.beta < 0 or self.alpha + self.beta > 1:
            raise ValueError("need omega, alpha, beta >= 0 and alpha + beta <= 1")

    @classmethod
    def ewma(cls, decay: float) -> VarianceRecursion:
        """RiskMetrics EWMA: ``omega = 0``, ``alpha = 1 - decay``, ``beta = decay``."""
        if not 0 < decay < 1:
            raise ValueError("decay must be between 0 and 1")
        return cls(omega=0.0, alpha=1.0 - decay, beta=decay)

    def filter(self, returns: np.ndarray, warmup: int) -> tuple[np.ndarray, float]:
        """Standardized shocks of ``returns`` and the variance of the next, unseen return.

        The recursion starts from the sample variance of the first ``warmup`` returns; shocks are
        returned for the returns after the warmup only, so none uses its own value in its scale.
        """
        values = _checked(returns, warmup + 2)
        sigma2 = float(np.var(values[:warmup], ddof=1))
        shocks = np.empty(len(values) - warmup)
        for index, value in enumerate(values):
            if index >= warmup:
                shocks[index - warmup] = (value - self.mu) / np.sqrt(sigma2)
            sigma2 = self.omega + self.alpha * (value - self.mu) ** 2 + self.beta * sigma2
        if sigma2 <= 0 or not np.isfinite(sigma2):
            raise ValueError("variance recursion produced a non-positive variance")
        return shocks, sigma2


def bootstrap_paths(
    returns: np.ndarray,
    horizon: int,
    n_paths: int,
    rng: np.random.Generator,
    martingale: bool = False,
) -> np.ndarray:
    """Array (n_paths, horizon) of cumulative log returns from i.i.d. resampled returns.

    With ``martingale`` the paths have no drift (see ``_draws``) and each step subtracts half
    the mean squared return, so the expected TRM *level* stays at the origin.
    """
    values = _checked(returns, 2)
    _check_shape(horizon, n_paths)
    draws = _draws(values, n_paths, horizon, rng, martingale)
    if martingale:
        draws = draws - 0.5 * np.mean(values**2)
    return np.cumsum(draws, axis=1)


def filtered_paths(
    returns: np.ndarray,
    recursion: VarianceRecursion,
    warmup: int,
    horizon: int,
    n_paths: int,
    rng: np.random.Generator,
    martingale: bool = False,
) -> np.ndarray:
    """Array (n_paths, horizon) of cumulative log returns by filtered historical simulation.

    Shocks are resampled from the standardized history, so the fat tails of 1_1 are kept without
    assuming a distribution; each path updates its own variance, so a large simulated move raises
    the volatility of the following simulated days. With ``martingale`` the mean ``mu`` is
    dropped, shocks are antithetic, and each step subtracts ``sigma2 * E[z**2] / 2`` so the
    expected level stays at the origin.
    """
    _check_shape(horizon, n_paths)
    shocks, sigma2_next = recursion.filter(returns, warmup)
    draws = _draws(shocks, n_paths, horizon, rng, martingale)
    mean = 0.0 if martingale else recursion.mu
    convexity = 0.5 * np.mean(shocks**2) if martingale else 0.0
    sigma2 = np.full(n_paths, sigma2_next)
    steps = np.empty((n_paths, horizon))
    for day in range(horizon):
        innovation = np.sqrt(sigma2) * draws[:, day]
        steps[:, day] = mean + innovation - convexity * sigma2
        sigma2 = recursion.omega + recursion.alpha * innovation**2 + recursion.beta * sigma2
    return np.cumsum(steps, axis=1)


def _draws(
    pool: np.ndarray, n_paths: int, horizon: int, rng: np.random.Generator, martingale: bool
) -> np.ndarray:
    """Resampled values; with ``martingale``, the second half mirrors the first (antithetic).

    Mirroring makes the draws average exactly zero on every day, which removes the drift of the
    historical sample (the TRM rose from about 2,000 to 4,800 over train) and cancels most of the
    simulation noise in expected benefits. It also symmetrizes the shocks; 1_1 found no useful
    skew (the skewed t adds nothing).
    """
    if not martingale:
        return rng.choice(pool, size=(n_paths, horizon), replace=True)
    if n_paths % 2:
        raise ValueError("martingale paths need an even n_paths (antithetic pairs)")
    half = rng.choice(pool, size=(n_paths // 2, horizon), replace=True)
    return np.vstack([half, -half])


def best_day_probabilities(cumulative_returns: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """P(each day is the lowest) and P(each day is the highest) over simulated paths.

    Only the ``horizon`` simulated days compete; the origin is not a settlement day. Day ``d``
    is index ``d - 1``. Each vector sums to 1.
    """
    paths = np.asarray(cumulative_returns, dtype=float)
    if paths.ndim != 2 or paths.shape[1] < 1 or not np.isfinite(paths).all():
        raise ValueError("paths must be a finite (n_paths, horizon) array")
    horizon = paths.shape[1]
    lowest = np.bincount(paths.argmin(axis=1), minlength=horizon) / len(paths)
    highest = np.bincount(paths.argmax(axis=1), minlength=horizon) / len(paths)
    return lowest, highest


def _checked(returns: np.ndarray, minimum: int) -> np.ndarray:
    values = np.asarray(returns, dtype=float)
    if values.ndim != 1 or len(values) < minimum or not np.isfinite(values).all():
        raise ValueError(f"returns must be at least {minimum} finite one-dimensional values")
    return values


def _check_shape(horizon: int, n_paths: int) -> None:
    if horizon < 1 or n_paths < 1:
        raise ValueError("horizon and n_paths must be positive")
