import numpy as np
import pandas as pd
import pytest

from trm_forecast.features.exogenous import (
    align_asof,
    align_fred,
    change_features,
    for_columns,
    tes_derived_features,
)


def make_exogenous():
    return pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-10-01", "2026-10-02", "2026-10-05"]),
            "a": [1.0, 2.0, 3.0],
            "b": [10.0, np.nan, 30.0],
        }
    )


def test_same_day_value_is_not_available_at_the_origin():
    aligned = align_asof(["2026-10-02"], make_exogenous())
    assert aligned.loc["2026-10-02", "a"] == 1.0


def test_missing_value_falls_back_to_last_available_value_of_that_column_only():
    aligned = align_asof(["2026-10-03"], make_exogenous(), return_age=True)
    assert aligned.loc["2026-10-03", "a"] == 2.0
    assert aligned.loc["2026-10-03", "b"] == 10.0
    assert aligned.loc["2026-10-03", "age_days__b"] == 2


def test_future_changes_do_not_alter_past_alignment():
    origins = pd.to_datetime(["2026-10-02", "2026-10-05", "2026-10-06"])
    base = align_asof(origins, make_exogenous())
    changed = make_exogenous()
    changed.loc[changed["date"] == "2026-10-05", ["a", "b"]] = [999.0, 999.0]
    after = align_asof(origins, changed)

    pd.testing.assert_frame_equal(base.loc[:"2026-10-05"], after.loc[:"2026-10-05"])
    assert after.loc["2026-10-06", "a"] == 999.0


def test_stale_values_become_missing_and_origins_before_data_are_missing():
    aligned = align_asof(["2026-09-30", "2026-10-20"], make_exogenous(), max_age_days=7)
    assert aligned.isna().all().all()


def test_invalid_alignment_arguments_raise():
    with pytest.raises(ValueError):
        align_asof(["2026-10-02"], make_exogenous(), min_lag_days=-1)
    with pytest.raises(ValueError):
        align_asof(["2026-10-02", "2026-10-02"], make_exogenous())
    duplicated = pd.concat([make_exogenous(), make_exogenous().iloc[[0]]])
    with pytest.raises(ValueError):
        align_asof(["2026-10-02"], duplicated)


def test_tes_derived_features_use_same_row_values():
    tes = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-10-02", "2026-10-01"]),
            "tes_cop_1y": [9.5, 9.0],
            "tes_cop_10y": [12.0, 11.0],
            "tes_uvr_10y": [np.nan, 5.0],
        }
    )
    features = tes_derived_features(tes)

    assert features["date"].is_monotonic_increasing
    assert features["tes_cop_slope_10y_1y"].tolist() == [2.0, 2.5]
    assert features.loc[0, "tes_breakeven_10y"] == 6.0
    assert pd.isna(features.loc[1, "tes_breakeven_10y"])
    assert features.loc[1, "d_tes_cop_10y"] == 1.0
    assert "tes_breakeven_5y" not in features


def test_per_column_lags_and_ages():
    exogenous = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
            "fast": [1.0, 2.0, 3.0],
            "slow": [10.0, 20.0, 30.0],
        }
    )
    origins = pd.to_datetime(["2024-01-04", "2024-01-10"])
    aligned = align_asof(
        origins,
        exogenous,
        min_lag_days={"fast": 1, "slow": 3},
        max_age_days={"fast": 2, "slow": None},
    )
    assert aligned["fast"].iloc[0] == 3.0
    assert aligned["slow"].iloc[0] == 10.0
    assert np.isnan(aligned["fast"].iloc[1])
    assert aligned["slow"].iloc[1] == 30.0
    with pytest.raises(ValueError, match="no value for columns"):
        align_asof(origins, exogenous, min_lag_days={"fast": 1})
    with pytest.raises(ValueError, match="at least min_lag_days"):
        align_asof(origins, exogenous, min_lag_days={"fast": 1, "slow": 5}, max_age_days=4)


def test_weekday_lags_use_the_observation_weekday():
    exogenous = pd.DataFrame(
        {"date": pd.to_datetime(["2024-01-01", "2024-01-05"]), "x": [1.0, 5.0]}  # Mon, Fri
    )
    lags = [7, 1, 1, 1, 3, 1, 1]
    aligned = align_asof(
        pd.to_datetime(["2024-01-07", "2024-01-08"]), exogenous, min_lag_days=lags, max_age_days=10
    )
    assert np.isnan(aligned["x"].iloc[0])  # Monday value not out yet on Sunday
    assert aligned["x"].iloc[1] == 5.0  # Monday release brings both values
    with pytest.raises(ValueError, match="7 values"):
        align_asof(["2024-01-08"], exogenous, min_lag_days=[1, 2])


def test_availability_is_monotone_so_a_late_release_holds_back_later_values():
    exogenous = pd.DataFrame(
        {"date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]), "x": [1.0, 2.0, 3.0]}
    )
    released = pd.Series(
        pd.to_datetime(["2024-01-02", "2024-01-09", "2024-01-04"]),
        index=pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
    )
    origins = pd.to_datetime(["2024-01-05", "2024-01-09"])
    aligned = align_asof(
        origins, exogenous, min_lag_days=1, max_age_days=None, available_from={"x": released}
    )
    # 2024-01-03 was released on the 4th, but 2024-01-02 only on the 9th.
    assert aligned["x"].tolist() == [1.0, 3.0]
    with pytest.raises(ValueError, match="precedes"):
        align_asof(origins, exogenous, available_from={"x": released - pd.Timedelta(days=3)})
    with pytest.raises(ValueError, match="unknown columns"):
        align_asof(origins, exogenous, available_from={"y": released})


def test_changes_skip_gaps_within_each_column():
    frame = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
            "fx": [10.0, np.nan, 11.0],
            "rate": [5.0, 5.25, 5.5],
        }
    )
    changes = change_features(frame, log_return_columns=["fx"], diff_columns=["rate"])
    assert np.isnan(changes["r_fx"].iloc[1])
    assert changes["r_fx"].iloc[2] == pytest.approx(np.log(1.1))
    assert changes["d_rate"].tolist()[1:] == [0.25, 0.25]
    with pytest.raises(ValueError, match="positive"):
        change_features(frame.assign(fx=-1.0), log_return_columns=["fx"])


def test_for_columns_maps_changes_to_their_series():
    mapping = for_columns({"DGS10": 3}, ["DGS10", "d_DGS10"])
    assert mapping == {"DGS10": 3, "d_DGS10": 3}
    with pytest.raises(ValueError, match="no setting"):
        for_columns({"DGS10": 3}, ["r_VIXCLS"])


FRED_SETTINGS = {
    "use_delay_days": 1,
    "stale_after_days": 7,
    "fallback_min_lag_days": {"DGS10": [2] * 7, "DEXMXUS": [9] * 7},
    "log_return_series": ["DEXMXUS"],
    "diff_series": ["DGS10"],
}


def make_fred(days=40):
    dates = pd.bdate_range("2024-01-01", periods=days)
    values = np.linspace(1.0, 2.0, days)
    series = {
        "DGS10": pd.DataFrame({"date": dates, "value": values}),
        "DEXMXUS": pd.DataFrame({"date": dates, "value": 17 + values}),
    }
    # DGS10 is tracked in ALFRED (released next day); DEXMXUS is not.
    first = {"DGS10": pd.Series(dates + pd.Timedelta(days=1), index=dates)}
    return series, first


def test_align_fred_uses_releases_when_tracked_and_fallback_lags_otherwise():
    series, first = make_fred()
    origin = pd.Timestamp("2024-01-17")  # Wednesday
    aligned = align_fred([origin], series, first, FRED_SETTINGS, return_age=True)
    assert aligned.loc[origin, "age_days__DGS10"] == 2  # Monday value, out Tuesday
    assert aligned.loc[origin, "age_days__DEXMXUS"] == 9
    assert {"d_DGS10", "r_DEXMXUS"}.issubset(aligned.columns)


def test_align_fred_past_rows_do_not_change_when_future_data_changes():
    series, first = make_fred()
    origins = pd.bdate_range("2024-01-08", "2024-02-02")
    before = align_fred(origins, series, first, FRED_SETTINGS)
    changed = {name: frame.copy() for name, frame in series.items()}
    cutoff = pd.Timestamp("2024-01-19")
    for frame in changed.values():
        frame.loc[frame["date"] >= cutoff, "value"] *= 3
    after = align_fred(origins, changed, first, FRED_SETTINGS)
    past = origins[origins <= cutoff]
    pd.testing.assert_frame_equal(before.loc[past], after.loc[past])
    assert not before.equals(after)
