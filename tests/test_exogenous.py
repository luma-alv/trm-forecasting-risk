import numpy as np
import pandas as pd
import pytest

from trm_forecast.features.exogenous import align_asof, tes_derived_features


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
