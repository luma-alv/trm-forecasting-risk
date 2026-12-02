"""The model dataset: one row per Colombian business-day origin.

Each row holds the target (``trm``, the TRM in force that business day, and ``known_value``) and,
for every exogenous driver, the value known at the origin under the availability rules of
``configs/base.json``: TES curve features with ``banrep.min_lag_days`` and FRED series from their
ALFRED first release (or the weekday fallback lag). Levels, changes (``r_`` log returns, ``d_``
differences) and ``age_days__`` columns are kept; a value that is too old is NaN, never filled.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

from utils.data.target import business_day_trm
from utils.data.validation import DataValidationError
from utils.features.exogenous import align_asof, align_fred, tes_derived_features

CHANGE_PREFIXES = ("r_", "d_")


def build_model_dataset(
    trm_daily: pd.DataFrame,
    tes: pd.DataFrame,
    fred_series: Mapping[str, pd.DataFrame],
    fred_first_releases: Mapping[str, pd.Series],
    banrep_settings: Mapping,
    fred_settings: Mapping,
    start: str | pd.Timestamp,
    daily_rates: Mapping[str, pd.DataFrame] | None = None,
    monthly_trade: Mapping[str, pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """Target plus every exogenous feature known at each business-day origin from ``start`` on.

    Parameters
    ----------
    trm_daily:
        Calendar-daily SUAMECA TRM (``load_banrep_trm``).
    tes:
        SUAMECA TES zero-coupon export (``load_banrep_tes``).
    fred_series, fred_first_releases:
        Latest-vintage FRED frames and ALFRED first-release dates per series id.
    banrep_settings, fred_settings:
        The ``banrep`` and ``fred`` sections of ``configs/base.json``.
    start:
        First origin (normally the start of the train partition).
    daily_rates:
        Optional daily BanRep rates (IBR, policy rate) as ``date`` + one column each; aligned with
        ``banrep.min_lag_days`` / ``max_age_days`` and differenced into ``d_<name>``.
    monthly_trade:
        Optional monthly trade totals (``date`` = month end) as ``date`` + one column each; used
        from month end + ``banrep.trade_publication_lag_days``, with ``r_<name>`` (log change on
        the previous month) and ``r_<name>_yoy`` (log change on the same month a year earlier).
    """
    target = business_day_trm(trm_daily)
    target = target.loc[target.index >= pd.Timestamp(start)]
    origins = target.index
    tes_aligned = align_asof(
        origins,
        tes_derived_features(tes),
        min_lag_days=banrep_settings["min_lag_days"],
        max_age_days=banrep_settings["max_age_days"],
        return_age=True,
    )
    fred_aligned = align_fred(
        origins, fred_series, fred_first_releases, fred_settings, return_age=True
    )
    dataset = target.join(tes_aligned).join(fred_aligned)
    for name, frame in (daily_rates or {}).items():
        _check_observations(frame, name, monthly=False)
        observed = frame.assign(**{f"d_{name}": frame[name].diff()})
        aligned = align_asof(
            origins,
            observed,
            min_lag_days=banrep_settings["min_lag_days"],
            max_age_days=banrep_settings["max_age_days"],
            return_age=True,
        )
        dataset = dataset.join(aligned)
    for name, frame in (monthly_trade or {}).items():
        _check_observations(frame, name, monthly=True)
        log_value = np.log(frame[name])
        observed = frame.assign(
            **{f"r_{name}": log_value.diff(), f"r_{name}_yoy": log_value.diff(12)}
        )
        aligned = align_asof(
            origins,
            observed,
            min_lag_days=banrep_settings["trade_publication_lag_days"],
            max_age_days=banrep_settings["trade_max_age_days"],
            return_age=True,
        )
        dataset = dataset.join(aligned)
    dataset.index.name = "origin"
    return dataset


def _check_observations(frame: pd.DataFrame, name: str, monthly: bool) -> None:
    """Raise unless ``frame`` can be differenced by position.

    ``diff`` compares rows, not dates, so dates must be unique and increasing. Monthly series must
    also have no missing month (``diff(12)`` would compare the wrong months) and positive values
    (they are logged).
    """
    dates = pd.DatetimeIndex(frame["date"])
    if not dates.is_monotonic_increasing or dates.has_duplicates:
        raise DataValidationError(f"{name}: dates must be unique and increasing")
    if not monthly:
        return
    expected = pd.date_range(dates[0], dates[-1], freq="ME")
    if len(expected) != len(dates) or not (expected == dates).all():
        raise DataValidationError(f"{name}: monthly dates must be consecutive month ends")
    if (frame[name] <= 0).any():
        raise DataValidationError(f"{name}: monthly values must be positive to take logs")


def change_columns(dataset: pd.DataFrame) -> list[str]:
    """Columns that are changes of a driver (``r_`` or ``d_``): the candidate model inputs."""
    return [column for column in dataset.columns if column.startswith(CHANGE_PREFIXES)]
