import pandas as pd
import pytest

pytest.importorskip("holidays")

from trm_forecast.data.calendar import colombian_business_days, colombian_holidays


def test_emiliani_holidays_are_excluded_from_business_days():
    # 2026-11-02 (All Saints, moved to Monday) and 2026-11-16 (Cartagena) are holidays.
    days = colombian_business_days("2026-10-30", "2026-11-17")

    assert pd.Timestamp("2026-11-02") not in days
    assert pd.Timestamp("2026-11-16") not in days
    assert pd.Timestamp("2026-10-31") not in days  # Saturday
    assert pd.Timestamp("2026-11-03") in days
    assert len(days) == 11


def test_us_only_holidays_are_colombian_business_days():
    # US Labor Day: the FX market is closed but Colombian banks are open.
    assert pd.Timestamp("2026-09-07") in colombian_business_days("2026-09-07", "2026-09-07")


def test_holiday_range_is_inclusive_and_validated():
    assert colombian_holidays("2026-11-02", "2026-11-02").tolist() == [pd.Timestamp("2026-11-02")]
    with pytest.raises(ValueError):
        colombian_holidays("2026-11-03", "2026-11-02")
