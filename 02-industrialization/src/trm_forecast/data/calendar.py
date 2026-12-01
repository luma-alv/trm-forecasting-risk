"""Colombian business-day calendar.

A Colombian business day is Monday-Friday excluding Colombian public holidays
(``holidays.CO``, which applies the Ley Emiliani Monday moves). This is the
candidate set of settlement days for an import or export payment.

It is *not* the set of days on which a new TRM is certified: the FX market
also closes when the US market is closed, so the TRM in force on the next
Colombian business day repeats. That difference is audited in
``notebooks/10_banrep_tes_exogenous.ipynb``.
"""
from __future__ import annotations

import pandas as pd


def _holidays_module():
    try:
        import holidays
    except ImportError as exc:  # pragma: no cover - exercised only without the dependency
        raise ImportError("install the 'holidays' package to build the Colombian calendar") from exc
    return holidays


def colombian_holidays(start, end) -> pd.DatetimeIndex:
    """Colombian public holidays between ``start`` and ``end`` (inclusive)."""
    start, end = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
    if end < start:
        raise ValueError("end must be on or after start")
    calendar = _holidays_module().CO(years=range(start.year, end.year + 1))
    dates = pd.DatetimeIndex(sorted(pd.Timestamp(day) for day in calendar))
    return dates[(dates >= start) & (dates <= end)]


def colombian_business_days(start, end) -> pd.DatetimeIndex:
    """Monday-Friday dates between ``start`` and ``end`` that are not Colombian holidays."""
    weekdays = pd.bdate_range(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize())
    return weekdays.difference(colombian_holidays(start, end)).rename("date")
