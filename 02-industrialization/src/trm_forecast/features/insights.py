"""Descriptive context for the client: the TRM's recent move and that of its drivers.

Nothing here forecasts. ``trm_summary`` describes the last ``window`` business days of the TRM
and its current volatility against its own history. ``driver_summaries`` reports, for each FRED
series, its change over the same window and the correlation of its daily changes with the TRM's
over the last ``correlation_days`` matched days.

The TRM in force on a business day averages the trades of the previous business day, so each TRM
change is matched with the driver change of the business day before its validity date. A
correlation is association, not cause; the app says so. Prices and indices change in log
returns (reported in %), rates in differences (reported in percentage points).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

import numpy as np
import pandas as pd

# fewer matched days than this and the correlation is not reported
MIN_CORRELATION_PAIRS = 60


def trm_summary(
    trm: pd.Series, window: int, ewma_decay: float, trading_days_per_year: int
) -> dict[str, float]:
    """Change over ``window`` business days and RiskMetrics EWMA volatility of the TRM.

    ``volatility_percentile`` is the share of past days whose EWMA variance was at or below
    today's (100 = the most volatile day of the history).
    """
    values = trm.to_numpy(dtype=float)
    if len(values) <= window + 1:
        raise ValueError("the TRM history must be longer than the window")
    returns = pd.Series(np.diff(np.log(values)))
    variance = (returns**2).ewm(alpha=1.0 - ewma_decay, adjust=False).mean()
    current = float(variance.iloc[-1])
    return {
        "change_pct": float(100.0 * (values[-1] / values[-1 - window] - 1.0)),
        "volatility_annual_pct": float(100.0 * np.sqrt(current * trading_days_per_year)),
        "volatility_percentile": float(100.0 * (variance <= current).mean()),
    }


def driver_summaries(
    trm: pd.Series,
    drivers: Mapping[str, pd.Series],
    log_return_series: Collection[str],
    window: int,
    correlation_days: int,
) -> list[dict[str, object]]:
    """One summary per driver with at least ``window + 1`` observations.

    Parameters
    ----------
    trm:
        TRM in force, indexed by Colombian business day.
    drivers:
        FRED series by id, indexed by observation date (missing values allowed).
    log_return_series:
        Ids whose changes are log returns; the others change in differences.
    window, correlation_days:
        Observations for the recent change, and matched days for the correlation.
    """
    # the TRM valid on business day i+1 summarizes trading on business day i
    traded = pd.Series(trm.to_numpy(dtype=float)[1:], index=trm.index[:-1])
    trm_change = np.log(traded).diff().rename("trm")
    summaries = []
    for series_id, raw in drivers.items():
        series = raw.dropna().astype(float)
        if len(series) <= window:
            continue
        is_log = series_id in log_return_series
        if is_log and (series <= 0).any():
            raise ValueError(f"{series_id} has non-positive values; it cannot use log returns")
        last, previous = float(series.iloc[-1]), float(series.iloc[-1 - window])
        change = 100.0 * (last / previous - 1.0) if is_log else last - previous
        changes = (np.log(series).diff() if is_log else series.diff()).rename("driver")
        pairs = pd.concat([trm_change, changes], axis=1, join="inner").dropna()
        pairs = pairs.iloc[-correlation_days:]
        correlation = None
        if len(pairs) >= MIN_CORRELATION_PAIRS:
            correlation = float(pairs["trm"].corr(pairs["driver"]))
        summaries.append(
            {
                "series_id": series_id,
                "date": series.index[-1].date().isoformat(),
                "value": last,
                "change": float(change),
                "change_unit": "pct" if is_log else "points",
                "correlation": correlation,
                "correlation_days": len(pairs),
            }
        )
    return summaries
