"""Statistical-property diagnostics of a return series, for description only.

Each function takes a numeric ``pandas.Series`` with one row per observation, already restricted
to the partition being described (normally train: descriptive statistics are computed on train,
CLAUDE.md §3.3, rule N11), and returns a DataFrame. Missing values are dropped inside each test and
the number of observations used is reported; nothing is imputed. The exceptions are the recursive
EWMA and the cross-correlation, which raise on gaps instead of bridging them. These tables describe
the data; they are never used to select a model.

Returns are log returns of the TRM in natural units unless a function says otherwise. GARCH fits
use 100 times the log return, as ``arch`` recommends for numerical stability.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

import numpy as np
import pandas as pd


def log_returns(levels: pd.Series) -> pd.Series:
    """Log return between consecutive observations; the first observation has none."""
    values = pd.to_numeric(levels, errors="coerce")
    if (values.dropna() <= 0).any():
        raise ValueError("log returns need strictly positive levels")
    return np.log(values).diff().dropna().rename("log_return")


def _clean(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").dropna()


def ljung_box_table(returns: pd.Series, lags: Sequence[int]) -> pd.DataFrame:
    """Ljung-Box test on returns, squared returns and absolute returns at each lag.

    Dependence in returns is linear predictability of the mean; dependence in squared or
    absolute returns is volatility clustering.
    """
    from statsmodels.stats.diagnostic import acorr_ljungbox

    values = _clean(returns)
    transforms = {"returns": values, "squared": values**2, "absolute": values.abs()}
    rows = []
    for name, sample in transforms.items():
        result = acorr_ljungbox(sample, lags=list(lags), return_df=True)
        for lag, row in result.iterrows():
            rows.append(
                {
                    "transform": name,
                    "lag": int(lag),
                    "observations": len(sample),
                    "lb_statistic": float(row["lb_stat"]),
                    "lb_pvalue": float(row["lb_pvalue"]),
                }
            )
    return pd.DataFrame(rows)


def arch_lm_table(returns: pd.Series, lags: Sequence[int]) -> pd.DataFrame:
    """Engle's ARCH-LM test (null: no ARCH effects) at each number of lags."""
    from statsmodels.stats.diagnostic import het_arch

    values = _clean(returns)
    centred = values - values.mean()
    rows = []
    for lag in lags:
        statistic, pvalue, _, _ = het_arch(centred, nlags=int(lag))
        rows.append(
            {
                "lag": int(lag),
                "observations": len(values),
                "lm_statistic": float(statistic),
                "lm_pvalue": float(pvalue),
            }
        )
    return pd.DataFrame(rows)


def normality_table(series: pd.Series) -> pd.DataFrame:
    """Moments and the Jarque-Bera test (null: skewness 0 and excess kurtosis 0)."""
    from scipy import stats

    values = _clean(series)
    statistic, pvalue = stats.jarque_bera(values)
    return pd.DataFrame(
        [
            {
                "observations": len(values),
                "mean": float(values.mean()),
                "std": float(values.std(ddof=1)),
                "skewness": float(stats.skew(values)),
                "excess_kurtosis": float(stats.kurtosis(values)),
                "jb_statistic": float(statistic),
                "jb_pvalue": float(pvalue),
            }
        ]
    )


def variance_by_period(returns: pd.Series, freq: str = "YE") -> pd.DataFrame:
    """Sample variance of returns per calendar period of a ``DatetimeIndex``.

    Periods with fewer than two observations have no sample variance and are left out.
    """
    values = _clean(returns)
    if not isinstance(values.index, pd.DatetimeIndex):
        raise TypeError("variance_by_period needs a DatetimeIndex")
    grouped = values.groupby(pd.Grouper(freq=freq))
    table = pd.DataFrame({"observations": grouped.size(), "variance": grouped.var(ddof=1)})
    return table[table["observations"] > 1].rename_axis("period").reset_index()


def variance_halves(returns: pd.Series) -> pd.DataFrame:
    """Variance of the first and second half of the sample and their ratio.

    The simple heteroscedasticity check of Shumway & Stoffer, exercise 2.8(a).
    """
    values = _clean(returns)
    middle = len(values) // 2
    first, second = values.iloc[:middle], values.iloc[middle:]
    first_variance = float(first.var(ddof=1))
    second_variance = float(second.var(ddof=1))
    return pd.DataFrame(
        [
            {
                "first_half_end": first.index[-1],
                "first_half_variance": first_variance,
                "second_half_variance": second_variance,
                "ratio_second_to_first": second_variance / first_variance,
            }
        ]
    )


def ewma_variance(returns: pd.Series, decay: float, warmup: int) -> pd.Series:
    """EWMA (RiskMetrics) conditional variance known before each observation.

    ``sigma2[t] = decay * sigma2[t-1] + (1 - decay) * r[t-1]**2``. The first value is the mean
    squared return of the first ``warmup`` observations, so the series starts at position
    ``warmup``. This is the IGARCH(1,1) recursion without a constant. A missing return raises:
    bridging a gap would silently change what "the previous observation" means.
    """
    if not 0 < decay < 1:
        raise ValueError("decay must be between 0 and 1")
    if warmup < 1:
        raise ValueError("warmup must be at least 1")
    values = pd.to_numeric(returns, errors="coerce")
    if values.isna().any():
        raise ValueError("ewma_variance needs returns without missing values")
    if len(values) <= warmup:
        raise ValueError("returns must be longer than warmup")
    squared = values.to_numpy() ** 2
    variance = np.empty(len(values))
    variance[:warmup] = np.nan
    variance[warmup] = squared[:warmup].mean()
    for position in range(warmup + 1, len(values)):
        variance[position] = decay * variance[position - 1] + (1 - decay) * squared[position - 1]
    return pd.Series(variance, index=values.index, name="ewma_variance")


def garch_distribution_table(
    returns: pd.Series,
    distributions: Iterable[str],
    mean_lags: Iterable[int],
    residual_lags: int,
    scale: float,
) -> pd.DataFrame:
    """Fit GARCH(1,1) for each innovation distribution and AR order of the mean.

    Parameters
    ----------
    returns:
        Log returns in natural units.
    distributions:
        ``arch`` innovation names: ``"normal"``, ``"t"``, ``"skewt"``.
    mean_lags:
        0 for a constant mean, ``k`` > 0 for an AR(k) mean (``arch`` has no MA mean).
    residual_lags:
        Lags of the Ljung-Box and ARCH-LM tests on the standardized residuals.
    scale:
        Multiplier applied to the returns before fitting (100 in the configuration).

    Every model is fitted on the same observations (the first ``max(mean_lags)`` are held back),
    so log-likelihood, AIC and BIC are comparable across rows. ``tail_shape`` is ``nu`` for the t
    and ``eta`` for the skewed t (lower is a heavier tail); ``skew_lambda`` is the skewed t's
    asymmetry. ``converged`` is False when the optimizer did not converge: read that row's numbers
    with care. The last two columns test whether the standardized residuals still show ARCH.
    """
    from arch import arch_model
    from statsmodels.stats.diagnostic import acorr_ljungbox, het_arch

    values = _clean(returns) * scale
    mean_lags = list(mean_lags)
    hold_back = max(mean_lags) if mean_lags else 0
    rows = []
    for lags in mean_lags:
        for distribution in distributions:
            mean = "Constant" if lags == 0 else "AR"
            model = arch_model(
                values,
                mean=mean,
                lags=lags if lags else None,
                vol="GARCH",
                p=1,
                q=1,
                dist=distribution,
                hold_back=hold_back or None,
            )
            fit = model.fit(disp="off")
            standardized = (fit.resid / fit.conditional_volatility).dropna()
            ljung_box = acorr_ljungbox(standardized**2, lags=[residual_lags], return_df=True)
            _, lm_pvalue, _, _ = het_arch(standardized, nlags=residual_lags)
            params = fit.params
            rows.append(
                {
                    "mean": "constant" if lags == 0 else f"ar({lags})",
                    "distribution": distribution,
                    "observations": int(fit.nobs),
                    "converged": bool(fit.convergence_flag == 0),
                    "log_likelihood": float(fit.loglikelihood),
                    "aic": float(fit.aic),
                    "bic": float(fit.bic),
                    "alpha_plus_beta": float(params["alpha[1]"] + params["beta[1]"]),
                    "tail_shape": _first_param(params, ("nu", "eta")),
                    "skew_lambda": _first_param(params, ("lambda",)),
                    "std_resid_sq_lb_pvalue": float(ljung_box["lb_pvalue"].iloc[0]),
                    "std_resid_arch_lm_pvalue": float(lm_pvalue),
                }
            )
    return pd.DataFrame(rows)


def _first_param(params: pd.Series, names: Sequence[str]) -> float:
    """Value of the first parameter in ``names`` that the fit has, NaN when none."""
    for name in names:
        if name in params:
            return float(params[name])
    return np.nan


def cross_correlation_table(target: pd.Series, driver: pd.Series, max_lag: int) -> pd.DataFrame:
    """Pearson correlation of ``target[t]`` with ``driver[t - lag]`` for lag = 0..max_lag.

    Both series must have the same index (raises otherwise). The lag counts rows of that index,
    not calendar days. A positive lag means the driver leads the target. Pairs with a missing
    value are dropped per lag and the count is reported.
    """
    if not target.index.equals(driver.index):
        raise ValueError("target and driver must have the same index")
    joined = pd.concat({"target": target, "driver": driver}, axis=1)
    rows = []
    for lag in range(max_lag + 1):
        pair = pd.concat(
            {"target": joined["target"], "driver": joined["driver"].shift(lag)}, axis=1
        ).dropna()
        correlation = pair["target"].corr(pair["driver"]) if len(pair) > 2 else np.nan
        rows.append({"lag": lag, "observations": len(pair), "correlation": float(correlation)})
    return pd.DataFrame(rows)
