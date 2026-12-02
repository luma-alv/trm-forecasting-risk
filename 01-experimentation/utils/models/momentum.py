"""Time-series momentum: does the recent trend of the TRM carry on over the next business days?

The signal at an origin is the mean daily log return of the last ``lookback`` business days, all
known at the origin (the return of day ``t`` is ``log S_t - log S_{t-1}``). Two forecasts of the
log change from the origin to horizon ``h``:

- ``trend``: plain extrapolation, ``h * signal``: the recent pace continues unchanged.
- ``fitted``: ``beta_h * signal``, with ``beta_h`` the least-squares slope without intercept of
  past ``h``-day log changes on the signal. Only pairs whose ``h``-day change had ended by the
  origin enter the fit (an expanding window), so the slope never sees the future. A slope near
  zero means the trend does not carry on; a negative one, that it reverts.

There is no intercept on purpose: an intercept is a drift, which 1_3 already rejected (ARIMA with
drift is worse than persistence). The slope is re-estimated at every origin (cumulative sums), so
no refit frequency applies. Persistence is ``fitted`` with ``beta_h = 0``, so ``fitted`` nests it
(Clark-West); ``trend`` has no free parameter and is compared with Diebold-Mariano.
"""

from __future__ import annotations

import numpy as np

MODES = ("trend", "fitted")


def trailing_mean_returns(log_levels: np.ndarray, lookback: int) -> np.ndarray:
    """Mean of the last ``lookback`` log returns known at each position (NaN before)."""
    if lookback < 1:
        raise ValueError("lookback must be positive")
    values = np.asarray(log_levels, dtype=float)
    returns = np.diff(values, prepend=np.nan)
    signal = np.full(len(values), np.nan)
    if len(values) > lookback:
        window_sums = np.convolve(returns[1:], np.ones(lookback), mode="valid")
        signal[lookback:] = window_sums / lookback
    return signal


def fitted_slopes(log_levels: np.ndarray, signal: np.ndarray, horizon: int, min_pairs: int):
    """Slope ``beta_h`` known at each origin position (NaN with fewer than ``min_pairs`` pairs).

    The pair of position ``i`` is ``(signal[i], log S_{i+h} - log S_i)``; at origin ``t`` the
    usable pairs are those with ``i + h <= t``.
    """
    values = np.asarray(log_levels, dtype=float)
    change = np.full(len(values), np.nan)
    change[: len(values) - horizon] = values[horizon:] - values[:-horizon]
    usable = np.isfinite(signal) & np.isfinite(change)
    cross = np.cumsum(np.where(usable, signal * change, 0.0))
    square = np.cumsum(np.where(usable, signal**2, 0.0))
    count = np.cumsum(usable)
    slopes = np.full(len(values), np.nan)
    # at origin t the last usable pair is t - h
    last = np.arange(len(values)) - horizon
    known = last >= 0
    enough = np.zeros(len(values), dtype=bool)
    enough[known] = (count[last[known]] >= min_pairs) & (square[last[known]] > 0)
    slopes[enough] = cross[last[enough]] / square[last[enough]]
    return slopes


def momentum_log_changes(
    log_levels: np.ndarray, lookback: int, mode: str, horizons: tuple[int, ...], min_pairs: int
) -> np.ndarray:
    """Array (positions, horizons) of forecast log changes from each origin; NaN when unknown."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    signal = trailing_mean_returns(log_levels, lookback)
    columns = []
    for horizon in horizons:
        if mode == "trend":
            columns.append(horizon * signal)
        else:
            columns.append(fitted_slopes(log_levels, signal, horizon, min_pairs) * signal)
    return np.column_stack(columns)
