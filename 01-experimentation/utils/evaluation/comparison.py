"""Statistical comparison of forecasts at one horizon (CLAUDE.md §6, "Comparación").

All functions take aligned arrays for one horizon ``h``: the realized values and two competing
forecasts made at the same origins. Errors at horizon ``h`` overlap, so their autocorrelation up
to lag ``h - 1`` enters the variance (HAC). Each function returns a dict with the statistic, the
p-value and the number of observations; no function prints.

- ``diebold_mariano``: non-nested pairs, with the Harvey, Leybourne and Newbold (1997)
  small-sample correction and a Student t reference.
- ``clark_west``: nested pairs, where the first forecast is the restricted model (persistence,
  the random walk) and the second adds terms (Clark and West, 2007). One-sided: the larger model
  is better.
- ``pesaran_timmermann``: whether the predicted direction of change beats chance (Pesaran and
  Timmermann, 1992).
"""

from __future__ import annotations

import numpy as np
from scipy import stats


def _aligned(*arrays) -> list[np.ndarray]:
    values = [np.asarray(array, dtype=float) for array in arrays]
    if len({array.shape for array in values}) != 1 or values[0].ndim != 1:
        raise ValueError("inputs must be one-dimensional and of equal length")
    finite = np.logical_and.reduce([np.isfinite(array) for array in values])
    return [array[finite] for array in values]


def long_run_variance(series: np.ndarray, lags: int) -> float:
    """Variance of the mean's numerator: gamma(0) + 2 * sum of gamma(1..lags).

    Uses the rectangular kernel of Diebold and Mariano; if that is not positive (possible in
    small samples), falls back to the Bartlett (Newey-West) kernel, which always is.
    """
    centred = series - series.mean()
    n = len(centred)
    autocovariances = [centred[k:] @ centred[: n - k] / n for k in range(lags + 1)]
    rectangular = autocovariances[0] + 2 * sum(autocovariances[1:])
    if rectangular > 0:
        return float(rectangular)
    weights = [1 - k / (lags + 1) for k in range(1, lags + 1)]
    return float(autocovariances[0] + 2 * np.dot(weights, autocovariances[1:]))


def diebold_mariano(actual, forecast_a, forecast_b, horizon: int, loss: str = "squared") -> dict:
    """DM test of equal accuracy; a negative statistic means ``forecast_a`` is more accurate.

    ``loss`` is ``"squared"`` or ``"absolute"``. The statistic is multiplied by the HLN factor
    sqrt((n + 1 - 2h + h(h - 1)/n) / n) and compared with a t distribution with n - 1 degrees of
    freedom; the p-value is two-sided.
    """
    if horizon < 1:
        raise ValueError("horizon must be positive")
    actual, forecast_a, forecast_b = _aligned(actual, forecast_a, forecast_b)
    n = len(actual)
    if n <= 2 * horizon:
        raise ValueError("too few observations for this horizon")
    error_a, error_b = actual - forecast_a, actual - forecast_b
    if loss == "squared":
        differential = error_a**2 - error_b**2
    elif loss == "absolute":
        differential = np.abs(error_a) - np.abs(error_b)
    else:
        raise ValueError("loss must be 'squared' or 'absolute'")
    variance = long_run_variance(differential, horizon - 1)
    if variance <= 0:
        return {"statistic": np.nan, "pvalue": np.nan, "observations": n}
    statistic = differential.mean() / np.sqrt(variance / n)
    correction = np.sqrt((n + 1 - 2 * horizon + horizon * (horizon - 1) / n) / n)
    statistic *= correction
    pvalue = 2 * stats.t.sf(abs(statistic), df=n - 1)
    return {"statistic": float(statistic), "pvalue": float(pvalue), "observations": n}


def clark_west(actual, restricted, unrestricted, horizon: int) -> dict:
    """Clark-West test that the unrestricted (larger) model forecasts better than the nested one.

    ``restricted`` is the small model's forecast (persistence); ``unrestricted`` the model that
    nests it. Under the null of equal population accuracy the larger model's estimated extra
    terms add noise, which makes its sample MSPE larger even when it is not worse; the adjustment
    removes that bias. The statistic is the HAC t-statistic of the mean adjusted differential and
    the p-value is one-sided (standard normal, large values favour the larger model).
    """
    if horizon < 1:
        raise ValueError("horizon must be positive")
    actual, restricted, unrestricted = _aligned(actual, restricted, unrestricted)
    n = len(actual)
    if n <= 2 * horizon:
        raise ValueError("too few observations for this horizon")
    error_restricted = actual - restricted
    error_unrestricted = actual - unrestricted
    # f_t = e_r^2 - (e_u^2 - (yhat_r - yhat_u)^2): adds back the noise the larger model pays for
    adjusted = error_restricted**2 - (error_unrestricted**2 - (restricted - unrestricted) ** 2)
    variance = long_run_variance(adjusted, horizon - 1)
    if variance <= 0:
        return {"statistic": np.nan, "pvalue": np.nan, "observations": n}
    statistic = adjusted.mean() / np.sqrt(variance / n)
    return {
        "statistic": float(statistic),
        "pvalue": float(stats.norm.sf(statistic)),
        "observations": n,
    }


def pesaran_timmermann(actual_change, predicted_change) -> dict:
    """Pesaran-Timmermann test that predicted and realized signs of change are independent.

    A change of exactly zero counts as "not up". Returns the hit rate, the statistic and the
    one-sided p-value (large values mean better-than-chance direction). The statistic is
    undefined, and NaN is returned, when either series has a single sign, for example a flat
    persistence forecast.
    """
    actual_change, predicted_change = _aligned(actual_change, predicted_change)
    n = len(actual_change)
    actual_up = actual_change > 0
    predicted_up = predicted_change > 0
    hit_rate = float(np.mean(actual_up == predicted_up))
    p_actual, p_predicted = actual_up.mean(), predicted_up.mean()
    if p_actual in (0.0, 1.0) or p_predicted in (0.0, 1.0):
        return {"hit_rate": hit_rate, "statistic": np.nan, "pvalue": np.nan, "observations": n}
    expected = p_actual * p_predicted + (1 - p_actual) * (1 - p_predicted)
    variance_hit = expected * (1 - expected) / n
    variance_expected = (
        (2 * p_actual - 1) ** 2 * p_predicted * (1 - p_predicted) / n
        + (2 * p_predicted - 1) ** 2 * p_actual * (1 - p_actual) / n
        + 4 * p_actual * p_predicted * (1 - p_actual) * (1 - p_predicted) / n**2
    )
    denominator = variance_hit - variance_expected
    if denominator <= 0:
        return {"hit_rate": hit_rate, "statistic": np.nan, "pvalue": np.nan, "observations": n}
    statistic = (hit_rate - expected) / np.sqrt(denominator)
    return {
        "hit_rate": hit_rate,
        "statistic": float(statistic),
        "pvalue": float(stats.norm.sf(statistic)),
        "observations": n,
    }
