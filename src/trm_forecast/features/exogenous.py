"""Leakage-aware alignment of exogenous daily series to forecast origins.

An exogenous value observed on date ``d`` is treated as available from
``d + min_lag_days`` onwards. For each forecast origin, each column takes its
latest *non-missing* value that was already available, so a gap in one column
never pulls in a value from the future or from another column. Values older
than ``max_age_days`` calendar days become NaN instead of being carried
forward indefinitely.

The default ``min_lag_days=1`` means "known by the start of the next day".
For a TES rate observed on day d this assumes the BanRep zero-coupon curve for
d is published before the next session; check that assumption against the
source before relying on same-week effects.
"""

from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

TES_BREAKEVEN_TENORS = (5, 10)


def tes_derived_features(tes: pd.DataFrame) -> pd.DataFrame:
    """Add curve slope, breakeven inflation and daily changes to TES rates.

    All inputs are on the same observation row, so derived columns carry the
    same observation date and no look-ahead. Units are percentage points.
    Changes are taken between consecutive TES observation rows; a missing
    value on either row gives NaN.
    """
    required = {"date", "tes_cop_1y", "tes_cop_10y"}
    missing = required.difference(tes.columns)
    if missing:
        raise ValueError(f"missing TES columns: {sorted(missing)}")
    result = tes.sort_values("date", ignore_index=True).copy()
    result["tes_cop_slope_10y_1y"] = result["tes_cop_10y"] - result["tes_cop_1y"]
    for tenor in TES_BREAKEVEN_TENORS:
        cop, uvr = f"tes_cop_{tenor}y", f"tes_uvr_{tenor}y"
        if {cop, uvr}.issubset(result.columns):
            result[f"tes_breakeven_{tenor}y"] = result[cop] - result[uvr]
    level_columns = [column for column in result.columns if column != "date"]
    for column in level_columns:
        result[f"d_{column}"] = result[column].diff()
    return result


def _per_column(value, columns: list[str], name: str) -> dict:
    if isinstance(value, Mapping):
        missing = set(columns).difference(value)
        if missing:
            raise ValueError(f"{name} has no value for columns {sorted(missing)}")
        return {column: value[column] for column in columns}
    return dict.fromkeys(columns, value)


def align_asof(
    origins,
    exogenous: pd.DataFrame,
    columns=None,
    min_lag_days: int | Mapping[str, int] = 1,
    max_age_days: int | None | Mapping[str, int | None] = 7,
    return_age: bool = False,
) -> pd.DataFrame:
    """Value of each exogenous column known at each origin.

    Parameters
    ----------
    origins:
        Forecast origin dates.
    exogenous:
        Frame with a ``date`` column (observation date) and value columns.
    columns:
        Columns to align; defaults to every column except ``date``.
    min_lag_days:
        Calendar days between observation and availability. Must be >= 1 for
        same-day data that is published after the TRM decision is taken. A
        mapping gives one value per column (sources publish with different
        lags).
    max_age_days:
        Values observed more than this many calendar days before the origin
        become NaN. ``None`` disables the limit. Also accepts a per-column
        mapping.
    return_age:
        Add ``age_days__<column>`` with the calendar age of each used value.
    """
    if exogenous["date"].duplicated().any():
        raise ValueError("exogenous dates must be unique")
    columns = (
        [column for column in exogenous.columns if column != "date"]
        if columns is None
        else list(columns)
    )
    min_lags = _per_column(min_lag_days, columns, "min_lag_days")
    max_ages = _per_column(max_age_days, columns, "max_age_days")
    for column in columns:
        if min_lags[column] < 0:
            raise ValueError(f"min_lag_days must be non-negative ({column})")
        if max_ages[column] is not None and max_ages[column] < min_lags[column]:
            raise ValueError(f"max_age_days must be at least min_lag_days ({column})")
    origin_index = pd.DatetimeIndex(pd.to_datetime(origins)).normalize()
    if origin_index.has_duplicates:
        raise ValueError("origins must be unique")
    left = pd.DataFrame({"origin": origin_index}).sort_values("origin", ignore_index=True)
    result = left.set_index("origin")
    for column in columns:
        max_age = max_ages[column]
        observed = exogenous.loc[exogenous[column].notna(), ["date", column]].copy()
        observed["date"] = pd.to_datetime(observed["date"]).dt.normalize()
        observed["available_from"] = observed["date"] + pd.Timedelta(days=min_lags[column])
        observed = observed.sort_values("available_from")
        merged = pd.merge_asof(
            left, observed, left_on="origin", right_on="available_from", direction="backward"
        )
        age = (merged["origin"] - merged["date"]).dt.days
        values = merged[column]
        if max_age is not None:
            values = values.where(age <= max_age)
        result[column] = values.to_numpy()
        if return_age:
            result[f"age_days__{column}"] = age.to_numpy()
    return result
