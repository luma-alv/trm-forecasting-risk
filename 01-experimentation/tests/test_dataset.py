from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from utils.data.dataset import build_model_dataset, change_columns
from utils.data.validation import DataValidationError

BANREP = {"min_lag_days": 1, "max_age_days": 7}
FRED = {
    "use_delay_days": 1,
    "stale_after_days": 7,
    "fallback_min_lag_days": {"DGS10": [2] * 7},
    "log_return_series": [],
    "diff_series": ["DGS10"],
}


def _inputs(shock_after: str | None = None):
    days = pd.date_range("2024-01-01", "2024-03-31", freq="D")
    trm_daily = pd.DataFrame({"date": days, "trm": 4000 + np.arange(len(days), dtype=float)})
    weekdays = pd.bdate_range("2024-01-01", "2024-03-29")
    tes = pd.DataFrame(
        {
            "date": weekdays,
            "tes_cop_1y": 10 + np.arange(len(weekdays)) * 0.01,
            "tes_cop_10y": 11 + np.arange(len(weekdays)) * 0.02,
        }
    )
    fred = pd.DataFrame({"date": weekdays, "value": 4 + np.arange(len(weekdays)) * 0.01})
    if shock_after is not None:
        tes.loc[tes["date"] > shock_after, ["tes_cop_1y", "tes_cop_10y"]] += 5
        fred.loc[fred["date"] > shock_after, "value"] += 5
    return trm_daily, tes, {"DGS10": fred}


def test_dataset_has_one_row_per_business_day_with_target_and_features():
    trm_daily, tes, fred = _inputs()
    dataset = build_model_dataset(trm_daily, tes, fred, {}, BANREP, FRED, "2024-01-15")
    assert dataset.index.min() >= pd.Timestamp("2024-01-15")
    assert (dataset.index.dayofweek < 5).all()
    assert pd.Timestamp("2024-03-25") not in dataset.index  # San Jose holiday (Monday)
    assert {"trm", "known_value", "tes_cop_10y", "d_tes_cop_10y", "DGS10", "d_DGS10"} <= set(
        dataset.columns
    )
    assert "d_DGS10" in change_columns(dataset) and "DGS10" not in change_columns(dataset)
    assert dataset.loc["2024-01-15", "trm"] == trm_daily.set_index("date").loc["2024-01-15", "trm"]


def test_exogenous_values_after_an_origin_do_not_change_its_row():
    origin = "2024-02-15"
    baseline = build_model_dataset(*_inputs(), {}, BANREP, FRED, "2024-01-15")
    shocked = build_model_dataset(*_inputs(shock_after=origin), {}, BANREP, FRED, "2024-01-15")
    exogenous = [c for c in baseline.columns if c not in {"trm", "known_value"}]
    pd.testing.assert_frame_equal(baseline.loc[:origin, exogenous], shocked.loc[:origin, exogenous])
    assert not baseline.loc["2024-03-01":, "DGS10"].equals(shocked.loc["2024-03-01":, "DGS10"])


def test_monthly_trade_is_used_only_after_its_publication_lag():
    trm_daily, tes, fred = _inputs()
    months = pd.date_range("2023-01-31", "2024-02-29", freq="ME")
    trade = pd.DataFrame({"date": months, "exports": 100 + np.arange(len(months), dtype=float)})
    settings = BANREP | {"trade_publication_lag_days": 60, "trade_max_age_days": 105}
    dataset = build_model_dataset(
        trm_daily, tes, fred, {}, settings, FRED, "2024-01-15", monthly_trade={"exports": trade}
    )
    assert {"exports", "r_exports", "r_exports_yoy"} <= set(dataset.columns)
    # a month is used from month end + 60 days: on 2024-01-15 the latest is October 2023, and
    # the January 2024 value (month end 2024-01-31) is used only from 2024-03-31 on
    assert (dataset.loc[:"2024-03-29", "exports"] != trade["exports"].iloc[-2]).all()
    assert (
        dataset.loc["2024-01-15", "exports"] == trade.set_index("date").loc["2023-10-31", "exports"]
    )
    assert dataset["age_days__exports"].min() >= 60
    # changing a later month leaves every earlier origin untouched (leakage)
    shocked = trade.copy()
    shocked.loc[shocked["date"] >= "2024-01-31", "exports"] *= 3
    other = build_model_dataset(
        trm_daily, tes, fred, {}, settings, FRED, "2024-01-15", monthly_trade={"exports": shocked}
    )
    cols = ["exports", "r_exports", "r_exports_yoy"]
    pd.testing.assert_frame_equal(dataset.loc[:"2024-03-29", cols], other.loc[:"2024-03-29", cols])


def test_daily_rates_enter_with_a_change_column():
    trm_daily, tes, fred = _inputs()
    days = pd.date_range("2024-01-01", "2024-03-31", freq="D")
    ibr = pd.DataFrame({"date": days, "ibr": 12 - np.arange(len(days)) * 0.01})
    dataset = build_model_dataset(
        trm_daily, tes, fred, {}, BANREP, FRED, "2024-01-15", daily_rates={"ibr": ibr}
    )
    # observed on 2024-01-14, used from 2024-01-15 (min_lag_days = 1)
    assert dataset.loc["2024-01-15", "ibr"] == pytest.approx(
        ibr.set_index("date").loc["2024-01-14", "ibr"]
    )
    assert dataset.loc["2024-01-16", "d_ibr"] == pytest.approx(-0.01)


TRADE_SETTINGS = BANREP | {"trade_publication_lag_days": 60, "trade_max_age_days": 105}


@pytest.mark.parametrize(
    "broken",
    [
        lambda t: t.drop(index=5),  # a missing month would shift diff(12)
        lambda t: t.assign(exports=t["exports"].where(t.index != 3, 0.0)),  # log(0)
        lambda t: t.iloc[::-1],  # unsorted rows would reverse diff()
    ],
    ids=["missing_month", "non_positive", "unsorted"],
)
def test_monthly_trade_that_cannot_be_differenced_raises(broken):
    trm_daily, tes, fred = _inputs()
    months = pd.date_range("2023-01-31", "2024-02-29", freq="ME")
    trade = pd.DataFrame({"date": months, "exports": 100 + np.arange(len(months), dtype=float)})
    with pytest.raises(DataValidationError):
        build_model_dataset(
            trm_daily, tes, fred, {}, TRADE_SETTINGS, FRED, "2024-01-15",
            monthly_trade={"exports": broken(trade)},
        )  # fmt: skip


def test_daily_rates_with_duplicate_dates_raise():
    trm_daily, tes, fred = _inputs()
    days = pd.date_range("2024-01-01", "2024-03-31", freq="D")
    ibr = pd.DataFrame({"date": days, "ibr": 12.0})
    with pytest.raises(DataValidationError):
        build_model_dataset(
            trm_daily, tes, fred, {}, BANREP, FRED, "2024-01-15",
            daily_rates={"ibr": pd.concat([ibr, ibr.tail(1)])},
        )  # fmt: skip
