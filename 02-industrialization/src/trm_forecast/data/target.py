"""The forecasting target: the TRM in force on each Colombian business day.

One row per Colombian business day (Monday to Friday, no Colombian holiday) with the TRM in force
that day, taken from the calendar-daily SUAMECA export. A business day whose TRM equals the
previous business day's is flagged ``known_value``: the FX market was closed (a US holiday, the
first business day of the year), so its TRM was known in advance and a forecast for it is not a
real forecast. Such days stay in the series; nothing is dropped or imputed. Decision of
2026-12-01 (open decision 1 in CLAUDE.md).
"""

from __future__ import annotations

import pandas as pd

from trm_forecast.data.banrep import trm_on_dates
from trm_forecast.data.calendar import colombian_business_days
from trm_forecast.data.validation import DataValidationError, DuplicateDateError


def trm_daily_from_certifications(certified: pd.DataFrame, last_day) -> pd.DataFrame:
    """Calendar-daily ``date, trm`` from TRM certifications (``ceyp-9c7c``).

    ``certified`` is the output of ``ingestion.normalize_download``: one row per certification,
    dated by its first day of validity. A certification is in force from that day until the day
    before the next one, and the last one until ``last_day`` (its ``vigenciahasta``). That is the
    definition of the TRM in force, not an imputation: every day gets the value certified for it.
    The result has the shape of ``load_banrep_trm`` so ``business_day_trm`` accepts it.
    """
    dates = pd.to_datetime(certified["date"]).dt.normalize()
    if dates.duplicated().any():
        raise DuplicateDateError("two TRM certifications start on the same day")
    series = pd.Series(certified["trm"].to_numpy(dtype=float), index=dates).sort_index()
    last = pd.Timestamp(last_day).normalize()
    if last < series.index[-1]:
        raise DataValidationError("last_day is before the last certification")
    days = pd.date_range(series.index[0], last, freq="D")
    return pd.DataFrame({"date": days, "trm": series.reindex(days, method="ffill").to_numpy()})


def business_day_trm(trm_daily: pd.DataFrame) -> pd.DataFrame:
    """Columns ``trm`` and ``known_value``, indexed by Colombian business day.

    ``trm_daily`` is the output of ``load_banrep_trm`` (``date, trm``, every calendar day).
    """
    days = colombian_business_days(trm_daily["date"].min(), trm_daily["date"].max())
    trm = trm_on_dates(trm_daily, days)
    frame = pd.DataFrame({"trm": trm, "known_value": trm.eq(trm.shift(1))}, index=days)
    frame.index.name = "date"
    return frame
