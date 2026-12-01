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


def business_day_trm(trm_daily: pd.DataFrame) -> pd.DataFrame:
    """Columns ``trm`` and ``known_value``, indexed by Colombian business day.

    ``trm_daily`` is the output of ``load_banrep_trm`` (``date, trm``, every calendar day).
    """
    days = colombian_business_days(trm_daily["date"].min(), trm_daily["date"].max())
    trm = trm_on_dates(trm_daily, days)
    frame = pd.DataFrame({"trm": trm, "known_value": trm.eq(trm.shift(1))}, index=days)
    frame.index.name = "date"
    return frame
