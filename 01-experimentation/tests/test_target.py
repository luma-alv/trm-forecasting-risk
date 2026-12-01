from __future__ import annotations

import pandas as pd

from utils.data.target import business_day_trm


def _trm_daily() -> pd.DataFrame:
    dates = pd.date_range("2026-11-27", "2026-12-09", freq="D")
    values = [4000.0 + day for day in range(len(dates))]
    frame = pd.DataFrame({"date": dates, "trm": values})
    # 2026-12-08 is a Colombian holiday; make 2026-12-09 repeat the 2026-12-07 value
    frame.loc[frame["date"] == "2026-12-09", "trm"] = frame.loc[
        frame["date"] == "2026-12-07", "trm"
    ].iloc[0]
    return frame


def test_business_day_trm_skips_weekends_and_holidays_and_flags_repeats():
    target = business_day_trm(_trm_daily())
    assert pd.Timestamp("2026-11-28") not in target.index  # Saturday
    assert pd.Timestamp("2026-12-08") not in target.index  # Inmaculada Concepcion
    assert target.loc["2026-12-09", "known_value"]
    assert not target.loc["2026-12-07", "known_value"]
