import io
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse

import numpy as np
import pandas as pd
import pytest

from trm_forecast.data.fred import (
    API_KEY_VARIABLE,
    FREDSourceConfig,
    download_fred_series,
    first_release_dates,
    fred_wide,
    load_first_releases,
    load_fred_api_key,
    load_fred_series,
    normalize_fred_observations,
    publication_lag_days,
    publication_lags_by_weekday,
    raw_frame,
    release_available_from,
    release_lags,
    save_first_releases,
    save_fred_download,
    summarize_publication_lags,
)
from trm_forecast.data.ingestion import EmptyResponseError, IngestionError, IngestionHTTPError
from trm_forecast.data.validation import DataValidationError, DuplicateDateError

KEY = "abcdef0123456789abcdef0123456789"
CONFIG = FREDSourceConfig(endpoint="https://example.test/fred/series/observations")


def obs(date, value, realtime_start="2026-11-09", realtime_end="2026-11-09"):
    return {
        "date": date,
        "value": value,
        "realtime_start": realtime_start,
        "realtime_end": realtime_end,
    }


def fake_get(*pages):
    """Return each page in turn; record every requested URL."""

    def getter(url, timeout):
        getter.urls.append(url)
        observations = pages[len(getter.urls) - 1]
        count = sum(len(page) for page in pages)
        return json.dumps({"count": count, "observations": observations}).encode("utf-8")

    getter.urls = []
    return getter


def query(url):
    return {key: values[0] for key, values in parse_qs(urlparse(url).query).items()}


def test_download_sends_series_dates_and_key_but_never_stores_the_key():
    getter = fake_get([obs("2024-01-02", "5.33"), obs("2024-01-03", ".")])
    download = download_fred_series(
        "DFF", KEY, "2024-01-01", "2024-01-31", config=CONFIG, http_get=getter
    )
    params = query(getter.urls[0])
    assert params["series_id"] == "DFF"
    assert params["observation_start"] == "2024-01-01"
    assert params["observation_end"] == "2024-01-31"
    assert params["api_key"] == KEY
    assert params["file_type"] == "json"
    assert KEY not in json.dumps(download.metadata())
    assert "api_key" not in download.params


def test_saved_files_do_not_contain_the_key(tmp_path):
    download = download_fred_series(
        "DFF", KEY, config=CONFIG, http_get=fake_get([obs("2024-01-02", "5.33")])
    )
    csv_path = save_fred_download(download, tmp_path)
    for path in tmp_path.iterdir():
        assert KEY not in path.read_text(encoding="utf-8")
    frame = load_fred_series(csv_path)
    assert frame["value"].tolist() == [5.33]


def test_download_pages_until_count_is_reached():
    config = FREDSourceConfig(endpoint=CONFIG.endpoint, page_size=2)
    getter = fake_get(
        [obs("2024-01-02", "1"), obs("2024-01-03", "2")],
        [obs("2024-01-04", "3")],
    )
    download = download_fred_series("DGS10", KEY, config=config, http_get=getter)
    assert [query(url)["offset"] for url in getter.urls] == ["0", "2"]
    assert len(download.observations) == 3


def test_short_page_before_count_is_an_error():
    def getter(url, timeout):
        return json.dumps({"count": 5, "observations": [obs("2024-01-02", "1")]}).encode()

    with pytest.raises(IngestionError, match="1 of 5"):
        download_fred_series("DGS10", KEY, config=CONFIG, http_get=getter)


def test_empty_response_is_an_explicit_error():
    with pytest.raises(EmptyResponseError):
        download_fred_series("DFF", KEY, config=CONFIG, http_get=fake_get([]))


def test_http_error_reports_fred_message_without_the_key():
    def failing_get(url, timeout):
        body = json.dumps({"error_code": 400, "error_message": f"Bad Request. api_key={KEY}"})
        raise HTTPError(url, 400, "Bad Request", {}, io.BytesIO(body.encode()))

    with pytest.raises(IngestionHTTPError, match="HTTP 400: Bad Request") as info:
        download_fred_series("NOPE", KEY, config=CONFIG, http_get=failing_get)
    assert KEY not in str(info.value)
    assert info.value.__cause__ is None


def test_invalid_json_is_an_explicit_error():
    with pytest.raises(IngestionError, match="invalid JSON"):
        download_fred_series("DFF", KEY, config=CONFIG, http_get=lambda url, timeout: b"<html>")


def test_missing_marker_becomes_nan_and_other_text_raises():
    raw = pd.DataFrame([obs("2024-01-02", "5.33"), obs("2024-01-01", ".")])
    frame = normalize_fred_observations(raw)
    assert frame["date"].tolist() == [pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-02")]
    assert np.isnan(frame["value"].iloc[0])
    with pytest.raises(DataValidationError, match="non-numeric"):
        normalize_fred_observations(pd.DataFrame([obs("2024-01-02", "N/A")]))


def test_duplicate_dates_raise_unless_they_are_distinct_vintages():
    rows = [
        obs("2024-01-02", "1.0", "2024-01-03", "2024-01-09"),
        obs("2024-01-02", "1.1", "2024-01-10", "9999-12-31"),
    ]
    with pytest.raises(DuplicateDateError):
        normalize_fred_observations(pd.DataFrame(rows))
    vintages = normalize_fred_observations(pd.DataFrame(rows), vintages=True)
    assert vintages["value"].tolist() == [1.0, 1.1]
    assert pd.isna(vintages["realtime_end"].iloc[1])


def test_raw_frame_requires_fred_fields():
    download = download_fred_series(
        "DFF", KEY, config=CONFIG, http_get=fake_get([{"date": "2024-01-02", "value": "1"}])
    )
    with pytest.raises(DataValidationError, match="lack fields"):
        raw_frame(download)


def test_fred_wide_outer_joins_and_keeps_gaps():
    dff = pd.DataFrame({"date": pd.to_datetime(["2024-01-02", "2024-01-03"]), "value": [5.3, 5.3]})
    vix = pd.DataFrame(
        {"date": pd.to_datetime(["2024-01-03", "2024-01-04"]), "value": [13.0, 14.0]}
    )
    wide = fred_wide({"DFF": dff, "VIXCLS": vix})
    assert list(wide.columns) == ["date", "DFF", "VIXCLS"]
    assert len(wide) == 3
    assert np.isnan(wide.loc[0, "VIXCLS"]) and np.isnan(wide.loc[2, "DFF"])


def test_api_key_comes_from_environment_first_then_env_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(f"# comment\n{API_KEY_VARIABLE}='from-file'\n", encoding="utf-8")
    monkeypatch.delenv(API_KEY_VARIABLE, raising=False)
    assert load_fred_api_key(env_file) == "from-file"
    monkeypatch.setenv(API_KEY_VARIABLE, "from-env")
    assert load_fred_api_key(env_file) == "from-env"
    monkeypatch.delenv(API_KEY_VARIABLE)
    with pytest.raises(IngestionError, match=API_KEY_VARIABLE):
        load_fred_api_key(tmp_path / "missing.env")


def test_initial_release_request_passes_realtime_window_and_output_type():
    getter = fake_get([obs("2024-01-05", "17.1", "2024-01-08", "9999-12-31")])
    download_fred_series(
        "DEXMXUS",
        KEY,
        realtime_start="2007-01-01",
        realtime_end="9999-12-31",
        output_type=4,
        config=CONFIG,
        http_get=getter,
    )
    params = query(getter.urls[0])
    assert params["realtime_end"] == "9999-12-31"
    assert params["output_type"] == "4"
    with pytest.raises(ValueError, match="output_type"):
        download_fred_series("DEXMXUS", KEY, output_type=7, config=CONFIG, http_get=getter)


def test_first_release_dates_take_the_earliest_vintage_across_windows():
    def getter(url, timeout):
        window = query(url)["realtime_start"]
        if window == "2019-06-01":
            body = json.dumps({"error_message": "The series does not exist in ALFRED but may"})
            raise HTTPError(url, 400, "Bad Request", {}, io.BytesIO(body.encode()))
        rows = {
            # 2020-01-02 is the first tracked vintage: tracking start, not a release.
            "2020-01-01": [
                obs("2019-12-31", "1.0", "2020-01-02", "9999-12-31"),
                obs("2020-03-02", "2.0", "2020-03-03", "9999-12-31"),
                obs("2020-03-03", ".", "2020-03-04", "9999-12-31"),
            ],
            "2024-01-01": [
                obs("2020-03-02", "2.1", "2024-01-01", "9999-12-31"),
                obs("2024-05-03", "3.0", "2024-05-06", "9999-12-31"),
            ],
        }[window]
        return json.dumps({"count": len(rows), "observations": rows}).encode()

    first = first_release_dates("DEXMXUS", KEY, "2019-06-01", http_get=getter, config=CONFIG)
    assert first.name == "DEXMXUS"
    assert first.to_dict() == {
        pd.Timestamp("2020-03-02"): pd.Timestamp("2020-03-03"),
        pd.Timestamp("2024-05-03"): pd.Timestamp("2024-05-06"),
    }
    assert release_lags(first).tolist() == [1, 3]


def test_other_alfred_errors_are_not_skipped():
    def getter(url, timeout):
        raise HTTPError(url, 500, "Server Error", {}, io.BytesIO(b"{}"))

    with pytest.raises(IngestionHTTPError, match="500"):
        first_release_dates("DFF", KEY, "2024-01-01", http_get=getter, config=CONFIG)


def test_release_is_usable_the_day_after_and_never_before_its_date():
    first = pd.Series(
        pd.to_datetime(["2024-05-06", "2024-05-24"]),
        index=pd.to_datetime(["2024-05-03", "2024-05-27"]),
    )
    usable = release_available_from(first, use_delay_days=1)
    assert usable.tolist() == [pd.Timestamp("2024-05-07"), pd.Timestamp("2024-05-28")]


def test_first_releases_round_trip(tmp_path):
    first = pd.Series(
        pd.to_datetime(["2024-05-06"]), index=pd.to_datetime(["2024-05-03"]), name="DEXBZUS"
    )
    path = save_first_releases(first, tmp_path)
    assert path.name == "DEXBZUS_first_release.csv"
    loaded = load_first_releases(path)
    assert loaded.name == "DEXBZUS"
    assert loaded.to_dict() == first.to_dict()


def test_publication_lag_is_a_quantile_plus_the_use_delay():
    lags = pd.Series([1] * 99 + [6], index=pd.bdate_range("2024-01-01", periods=100))
    assert publication_lag_days(lags, quantile=0.5) == 2
    assert publication_lag_days(lags, quantile=1.0) == 7
    with pytest.raises(DataValidationError, match="negative"):
        publication_lag_days(pd.Series([-1, 1]))
    with pytest.raises(ValueError, match="no publication lags"):
        publication_lag_days(pd.Series([], dtype=float))


def test_weekday_lags_follow_the_weekly_release_and_fall_back_when_sparse():
    dates = pd.bdate_range("2024-01-01", periods=200)
    # Weekly Monday release: Monday values wait a week, Friday values 3 days.
    lags = pd.Series(np.where(dates.day_of_week == 4, 3, 7 - dates.day_of_week), index=dates)
    by_day = publication_lags_by_weekday(lags, quantile=1.0, use_delay_days=1)
    assert by_day[:5] == [8, 7, 6, 5, 4]
    assert by_day[5:] == [8, 8]  # no weekend observations: all-days rule


def test_summary_counts_negative_lags_without_using_them():
    dates = pd.bdate_range("2024-01-01", periods=100)
    first = pd.Series(dates + pd.Timedelta(days=1), index=dates, name="VIXCLS")
    first.iloc[0] = dates[0] - pd.Timedelta(days=3)
    table = summarize_publication_lags({"VIXCLS": first}, quantile=1.0)
    assert table.loc["VIXCLS", "n_negative"] == 1
    assert table.loc["VIXCLS", "max"] == 1
    assert table.loc["VIXCLS", "Mon"] == 2
