from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from utils.evaluation.diagnostics import (
    arch_lm_table,
    cross_correlation_table,
    ewma_variance,
    garch_distribution_table,
    ljung_box_table,
    log_returns,
    normality_table,
    variance_by_period,
    variance_halves,
)

SEED = 7


def _dates(n: int) -> pd.DatetimeIndex:
    return pd.bdate_range("2010-01-01", periods=n)


def _white_noise(n: int = 2000) -> pd.Series:
    rng = np.random.default_rng(SEED)
    return pd.Series(rng.normal(0.0, 0.01, n), index=_dates(n))


def _garch_returns(n: int = 3000) -> pd.Series:
    """GARCH(1,1) with strong persistence: omega=1e-6, alpha=0.1, beta=0.85."""
    rng = np.random.default_rng(SEED)
    shocks = rng.standard_normal(n)
    variance = np.empty(n)
    returns = np.empty(n)
    variance[0] = 1e-6 / (1 - 0.95)
    for t in range(n):
        if t:
            variance[t] = 1e-6 + 0.1 * returns[t - 1] ** 2 + 0.85 * variance[t - 1]
        returns[t] = np.sqrt(variance[t]) * shocks[t]
    return pd.Series(returns, index=_dates(n))


def test_log_returns_drop_first_and_reject_non_positive_levels():
    levels = pd.Series([100.0, 110.0, 99.0], index=_dates(3))
    returns = log_returns(levels)
    assert len(returns) == 2
    assert returns.iloc[0] == pytest.approx(np.log(1.1))
    with pytest.raises(ValueError):
        log_returns(pd.Series([1.0, 0.0, 2.0]))


def test_ljung_box_does_not_reject_white_noise_but_rejects_squared_garch():
    noise = ljung_box_table(_white_noise(), lags=[10])
    assert set(noise["transform"]) == {"returns", "squared", "absolute"}
    assert (noise["lb_pvalue"] > 0.01).all()
    garch = ljung_box_table(_garch_returns(), lags=[10]).set_index("transform")
    assert garch.loc["squared", "lb_pvalue"] < 1e-6


def test_arch_lm_separates_white_noise_from_garch():
    assert arch_lm_table(_white_noise(), lags=[5])["lm_pvalue"].iloc[0] > 0.01
    assert arch_lm_table(_garch_returns(), lags=[5])["lm_pvalue"].iloc[0] < 1e-6


def test_normality_detects_heavy_tails():
    rng = np.random.default_rng(SEED)
    normal = normality_table(pd.Series(rng.normal(size=3000)))
    heavy = normality_table(pd.Series(rng.standard_t(3, size=3000)))
    assert normal["jb_pvalue"].iloc[0] > 0.01
    assert heavy["jb_pvalue"].iloc[0] < 1e-6
    assert heavy["excess_kurtosis"].iloc[0] > 1


def test_missing_values_are_dropped_and_counted_not_imputed():
    series = _white_noise(100)
    series.iloc[[3, 50]] = np.nan
    assert normality_table(series)["observations"].iloc[0] == 98


def test_variance_by_period_and_halves():
    rng = np.random.default_rng(SEED)
    index = _dates(1000)
    scale = np.where(np.arange(1000) < 500, 0.01, 0.03)
    returns = pd.Series(rng.normal(size=1000) * scale, index=index)
    yearly = variance_by_period(returns, freq="YE")
    assert yearly["observations"].sum() == 1000
    halves = variance_halves(returns)
    assert halves["ratio_second_to_first"].iloc[0] == pytest.approx(9, rel=0.25)
    with pytest.raises(TypeError):
        variance_by_period(pd.Series([0.1, 0.2, 0.3]))


def test_ewma_variance_uses_only_past_returns():
    returns = pd.Series([0.01, -0.02, 0.03, 0.0, 0.05], index=_dates(5))
    variance = ewma_variance(returns, decay=0.9, warmup=2)
    assert variance.iloc[:2].isna().all()
    first = np.mean([0.01**2, 0.02**2])
    assert variance.iloc[2] == pytest.approx(first)
    assert variance.iloc[3] == pytest.approx(0.9 * first + 0.1 * 0.03**2)
    # leakage: changing the last return leaves every earlier variance unchanged
    shocked = returns.copy()
    shocked.iloc[-1] = 0.5
    pd.testing.assert_series_equal(ewma_variance(shocked, 0.9, 2), variance)


def test_ewma_variance_validates_inputs():
    with pytest.raises(ValueError):
        ewma_variance(_white_noise(50), decay=1.0, warmup=5)
    with pytest.raises(ValueError):
        ewma_variance(_white_noise(5), decay=0.9, warmup=5)
    with pytest.raises(ValueError):
        ewma_variance(_white_noise(50), decay=0.9, warmup=0)
    gappy = _white_noise(50)
    gappy.iloc[10] = np.nan
    with pytest.raises(ValueError):
        ewma_variance(gappy, decay=0.9, warmup=5)


def test_garch_distribution_table_rows_and_shape_parameters():
    n = 1500
    table = garch_distribution_table(
        _garch_returns(n),
        distributions=["normal", "t", "skewt"],
        mean_lags=[0, 1],
        residual_lags=10,
        scale=100.0,
    ).set_index(["mean", "distribution"])
    assert len(table) == 6
    assert set(table.index.get_level_values("mean")) == {"constant", "ar(1)"}
    assert table["converged"].all()
    # every model is fitted on the same sample, so the information criteria are comparable
    assert (table["observations"] == n - 1).all()
    assert table.xs("normal", level="distribution")["tail_shape"].isna().all()
    assert table.xs("t", level="distribution")["tail_shape"].notna().all()
    assert table.xs("skewt", level="distribution")["tail_shape"].notna().all()
    assert table.xs("skewt", level="distribution")["skew_lambda"].notna().all()
    assert table.xs("t", level="distribution")["skew_lambda"].isna().all()
    # a correctly specified GARCH leaves no ARCH effects in the standardized residuals
    assert (table["std_resid_arch_lm_pvalue"] > 0.01).all()
    assert (table["std_resid_sq_lb_pvalue"] > 0.01).all()


def test_cross_correlation_finds_the_lead_of_the_driver():
    rng = np.random.default_rng(SEED)
    driver = pd.Series(rng.normal(size=500), index=_dates(500))
    target = driver.shift(2) + 0.1 * pd.Series(rng.normal(size=500), index=driver.index)
    table = cross_correlation_table(target, driver, max_lag=4).set_index("lag")
    assert table["correlation"].idxmax() == 2
    assert table.loc[2, "correlation"] > 0.9
    assert table.loc[0, "observations"] == 498
    with pytest.raises(ValueError):
        cross_correlation_table(target.iloc[1:], driver, max_lag=4)
