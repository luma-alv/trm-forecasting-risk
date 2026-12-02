"""Leakage-aware alignment of exogenous daily series to forecast origins.

An exogenous value observed on date ``d`` is treated as available from
``d + min_lag_days`` onwards. For each forecast origin, each column takes its
latest *non-missing* value that was already available, so a gap in one column
never pulls in a value from the future or from another column. Values older
than ``max_age_days`` calendar days become NaN instead of being carried
forward indefinitely.

Lags can also vary by the weekday of the observation, or come per observation
from a release calendar (``available_from``), as for FRED series.

The default ``min_lag_days=1`` means "known by the start of the next day".
For a TES rate observed on day d this assumes the BanRep zero-coupon curve for
d is published before the next session; check that assumption against the
source before relying on same-week effects.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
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


def _is_weekday_lags(lag) -> bool:
    return isinstance(lag, Sequence) and not isinstance(lag, str)


def _lag_days(lag, dates: pd.Series, column: str) -> pd.Series:
    """Calendar-day lag per observation: one int, or seven ints by weekday."""
    if _is_weekday_lags(lag):
        if len(lag) != 7:
            raise ValueError(f"weekday min_lag_days needs 7 values Mon..Sun ({column})")
        lags = [int(value) for value in lag]
        if min(lags) < 0:
            raise ValueError(f"min_lag_days must be non-negative ({column})")
        return dates.dt.day_of_week.map(dict(enumerate(lags)))
    if lag < 0:
        raise ValueError(f"min_lag_days must be non-negative ({column})")
    return pd.Series(int(lag), index=dates.index)


def _largest_lag(lag) -> int:
    return max(int(value) for value in lag) if _is_weekday_lags(lag) else int(lag)


def change_features(frame: pd.DataFrame, log_return_columns=(), diff_columns=()) -> pd.DataFrame:
    """Add ``r_<column>`` (log return) and ``d_<column>`` (difference).

    Each change is taken between consecutive *non-missing* observations of
    its own column, so a holiday gap gives a multi-day change instead of NaN
    and a gap in one column never affects another. The change carries the
    later observation date; ``align_asof`` makes it available only when that
    observation and every earlier one are available.
    """
    result = frame.sort_values("date", ignore_index=True).copy()
    for prefix, columns in (("r", log_return_columns), ("d", diff_columns)):
        for column in columns:
            observed = result[column].dropna()
            if prefix == "r":
                if (observed <= 0).any():
                    raise ValueError(f"log returns need positive values ({column})")
                change = np.log(observed).diff()
            else:
                change = observed.diff()
            result[f"{prefix}_{column}"] = change.reindex(result.index)
    return result


def _base_series(column: str) -> str:
    return column[2:] if column[:2] in {"r_", "d_"} else column


def for_columns(per_series: Mapping, columns) -> dict:
    """Map ``X``, ``r_X`` and ``d_X`` columns to the setting of series ``X``."""
    result = {}
    for column in columns:
        base = _base_series(column)
        if base not in per_series:
            raise ValueError(f"no setting for column {column!r} (series {base!r})")
        result[column] = per_series[base]
    return result


def align_asof(
    origins,
    exogenous: pd.DataFrame,
    columns=None,
    min_lag_days: int | Sequence[int] | Mapping[str, int | Sequence[int]] = 1,
    max_age_days: int | None | Mapping[str, int | None] = 7,
    return_age: bool = False,
    available_from: Mapping[str, pd.Series] | None = None,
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
        same-day data that is published after the TRM decision is taken. Either
        one int, seven ints indexed by the observation weekday (Mon..Sun), or a
        per-column mapping of either.
    max_age_days:
        Values observed more than this many calendar days before the origin
        become NaN. ``None`` disables the limit. Also accepts a per-column
        mapping.
    return_age:
        Add ``age_days__<column>`` with the calendar age of each used value.
    available_from:
        Optional per-column Series (index: observation date, values: first
        date the value may be used, e.g. from ALFRED first releases). Dates it
        does not cover fall back to ``min_lag_days``.

    Availability is made non-decreasing in the observation date (running
    maximum): a value is used only once it and every earlier observation of
    its column are available. This keeps the as-of join leak-free when lags
    vary by weekday or by release.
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
    available_from = available_from or {}
    unknown = set(available_from).difference(columns)
    if unknown:
        raise ValueError(f"available_from has unknown columns {sorted(unknown)}")
    for column in columns:
        if max_ages[column] is not None and max_ages[column] < _largest_lag(min_lags[column]):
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
        observed = observed.sort_values("date", ignore_index=True)
        lag = _lag_days(min_lags[column], observed["date"], column)
        availability = observed["date"] + pd.to_timedelta(lag, unit="D")
        if column in available_from:
            release = pd.Series(available_from[column])
            release.index = pd.DatetimeIndex(release.index).normalize()
            if release.index.has_duplicates:
                raise ValueError(f"available_from has repeated dates ({column})")
            known = pd.to_datetime(observed["date"].map(release))
            if (known < observed["date"]).any():
                raise ValueError(f"available_from precedes the observation date ({column})")
            availability = known.fillna(availability)
        observed["available_from"] = availability.cummax()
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


def align_fred(
    origins,
    series: Mapping[str, pd.DataFrame],
    first_releases: Mapping[str, pd.Series],
    settings: Mapping,
    return_age: bool = False,
) -> pd.DataFrame:
    """Levels and changes of FRED series known at each origin.

    ``series`` maps series ids to latest-vintage ``date``/``value`` frames and
    ``first_releases`` maps (some of) them to ALFRED first-release dates.
    ``settings`` is the ``fred`` section of ``configs/base.json``. Each value
    is used from its first release + ``use_delay_days`` when ALFRED tracks it,
    otherwise from its date + the weekday fallback lag.
    """
    from trm_forecast.data.fred import fred_wide, release_available_from

    wide = fred_wide(series)
    features = change_features(wide, settings["log_return_series"], settings["diff_series"])
    columns = [column for column in features.columns if column != "date"]
    fallback = settings["fallback_min_lag_days"]
    max_age = {name: max(lags) + settings["stale_after_days"] for name, lags in fallback.items()}
    released = {
        name: release_available_from(first, settings["use_delay_days"])
        for name, first in first_releases.items()
    }
    tracked = [column for column in columns if _base_series(column) in released]
    return align_asof(
        origins,
        features,
        columns,
        min_lag_days=for_columns(fallback, columns),
        max_age_days=for_columns(max_age, columns),
        return_age=return_age,
        available_from=for_columns(released, tracked),
    )
