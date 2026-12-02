"""FRED/ALFRED series ingestion.

Downloading, normalization and storage are separate steps, as in
``ingestion.py``. ``download_fred_series`` returns the unmodified FRED
observations plus request metadata; ``normalize_fred_observations`` produces a
strict ``date``/``value`` table (FRED's ``"."`` marker becomes NaN, anything
else non-numeric raises). The API key is read from the environment or ``.env``
and is never stored: request parameters are redacted before they are returned
or written to disk.

Without ``realtime_start``/``realtime_end`` FRED returns the latest vintage,
one row per date. With them (ALFRED) a date can appear once per vintage, and
the rows keep their ``realtime_start``/``realtime_end`` columns.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd

from .ingestion import EmptyResponseError, IngestionError, IngestionHTTPError, PaginationError
from .validation import DataValidationError, DuplicateDateError

DEFAULT_ENDPOINT = "https://api.stlouisfed.org/fred/series/observations"
API_KEY_VARIABLE = "FRED_API_KEY"
MISSING_MARKER = "."
OPEN_ENDED = "9999-12-31"
REDACTED = "***"
RAW_COLUMNS = ["date", "value", "realtime_start", "realtime_end"]


@dataclass(frozen=True)
class FREDSourceConfig:
    """FRED endpoint and request behavior."""

    endpoint: str = DEFAULT_ENDPOINT
    timeout_seconds: float = 30.0
    page_size: int = 100_000
    max_pages: int = 20


@dataclass(frozen=True)
class FREDDownload:
    """Raw FRED observations and provenance metadata (no API key)."""

    series_id: str
    observations: list[dict[str, Any]]
    retrieved_at: datetime
    endpoint: str
    params: Mapping[str, str]

    def metadata(self) -> dict[str, Any]:
        return {
            "series_id": self.series_id,
            "retrieved_at": self.retrieved_at.isoformat(),
            "endpoint": self.endpoint,
            "params": dict(self.params),
            "n_observations": len(self.observations),
        }


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        values[key] = value.strip().strip("'\"")
    return values


def load_fred_api_key(env_path: str | Path | None = ".env") -> str:
    """Return the FRED API key from the environment or a ``.env`` file.

    The environment variable wins. The key is never logged or echoed; a missing
    key raises without revealing any file content.
    """
    key = os.environ.get(API_KEY_VARIABLE, "").strip()
    if not key and env_path is not None and Path(env_path).exists():
        key = _read_env_file(Path(env_path)).get(API_KEY_VARIABLE, "").strip()
    if not key:
        raise IngestionError(f"{API_KEY_VARIABLE} is not set in the environment or {env_path}")
    return key


def _iso_date(value: date | datetime | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and value.strip() == OPEN_ENDED:
        return OPEN_ENDED
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        raise ValueError(f"invalid date: {value!r}")
    return parsed.date().isoformat()


def _redact(params: Mapping[str, str]) -> dict[str, str]:
    return {key: (REDACTED if key == "api_key" else value) for key, value in params.items()}


def _default_http_get(url: str, timeout: float) -> bytes:
    request = Request(
        url, headers={"Accept": "application/json", "User-Agent": "trm-forecasting-risk/0.1"}
    )
    with urlopen(request, timeout=timeout) as response:  # nosec B310: fixed FRED endpoint
        return response.read()


def _http_error_message(exc: HTTPError, api_key: str) -> str:
    detail = ""
    try:
        body = json.loads(exc.read().decode("utf-8"))
        detail = str(body.get("error_message", ""))
    except Exception:  # noqa: BLE001 - the body is optional context only
        detail = ""
    message = f"FRED returned HTTP {exc.code}" + (f": {detail}" if detail else "")
    return message.replace(api_key, REDACTED) if api_key else message


def _decode_page(payload: bytes | str) -> dict[str, Any]:
    try:
        decoded = json.loads(payload.decode("utf-8") if isinstance(payload, bytes) else payload)
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
        raise IngestionError("FRED returned invalid JSON") from exc
    if not isinstance(decoded, dict) or not isinstance(decoded.get("observations"), list):
        raise IngestionError("FRED response has no 'observations' list")
    if "count" not in decoded:
        raise IngestionError("FRED response has no 'count'")
    return decoded


def download_fred_series(
    series_id: str,
    api_key: str,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    *,
    realtime_start: date | datetime | str | None = None,
    realtime_end: date | datetime | str | None = None,
    output_type: int | None = None,
    config: FREDSourceConfig | None = None,
    http_get: Callable[[str, float], bytes] | None = None,
) -> FREDDownload:
    """Download raw observations for one FRED series.

    Pages with ``offset`` until FRED's reported ``count`` is reached. A short
    page before that point, or more than ``max_pages`` pages, is an error
    rather than a silently truncated series. ``output_type=4`` with a realtime
    window returns only each observation's initial release, whose
    ``realtime_start`` is the first publication date in ALFRED (FRED caps a
    full vintage request at 2000 vintage dates).
    """
    if output_type is not None and output_type not in {1, 2, 3, 4}:
        raise ValueError("output_type must be 1, 2, 3 or 4")
    if not series_id or not series_id.strip():
        raise ValueError("series_id must be non-empty")
    if not api_key:
        raise ValueError("api_key must be non-empty")
    config = config or FREDSourceConfig()
    if config.page_size <= 0 or config.max_pages <= 0:
        raise ValueError("page_size and max_pages must be positive")
    getter = http_get or _default_http_get
    base: dict[str, str] = {"series_id": series_id, "file_type": "json", "sort_order": "asc"}
    for name, value in (
        ("observation_start", start_date),
        ("observation_end", end_date),
        ("realtime_start", realtime_start),
        ("realtime_end", realtime_end),
    ):
        iso = _iso_date(value)
        if iso is not None:
            base[name] = iso
    if output_type is not None:
        base["output_type"] = str(output_type)
    if base.get("observation_start", "") > base.get("observation_end", "9999-12-31"):
        raise ValueError("start_date cannot be after end_date")

    retrieved_at = datetime.now(timezone.utc)
    observations: list[dict[str, Any]] = []
    expected: int | None = None
    for page_number in range(config.max_pages):
        params = {
            **base,
            "limit": str(config.page_size),
            "offset": str(page_number * config.page_size),
        }
        url = f"{config.endpoint}?{urlencode({**params, 'api_key': api_key})}"
        try:
            payload = getter(url, config.timeout_seconds)
        except HTTPError as exc:
            raise IngestionHTTPError(_http_error_message(exc, api_key)) from None
        except (URLError, TimeoutError, OSError) as exc:
            reason = str(getattr(exc, "reason", exc)).replace(api_key, REDACTED)
            raise IngestionError(f"FRED request for {series_id} failed: {reason}") from None
        page = _decode_page(payload)
        expected = int(page["count"])
        observations.extend(page["observations"])
        if len(observations) >= expected:
            break
        if len(page["observations"]) < config.page_size:
            raise IngestionError(
                f"FRED returned {len(observations)} of {expected} observations for {series_id}"
            )
    else:
        raise PaginationError(f"FRED did not finish {series_id} after {config.max_pages} pages")
    if not observations:
        raise EmptyResponseError(f"FRED returned no observations for {series_id}")
    if len(observations) != expected:
        raise IngestionError(
            f"FRED reported {expected} observations for {series_id} but returned "
            f"{len(observations)}"
        )
    return FREDDownload(series_id, observations, retrieved_at, config.endpoint, _redact(base))


def raw_frame(download: FREDDownload) -> pd.DataFrame:
    """Observations as strings, exactly as FRED returned them."""
    frame = pd.DataFrame(download.observations)
    missing = set(RAW_COLUMNS).difference(frame.columns)
    if missing:
        raise DataValidationError(f"FRED observations lack fields {sorted(missing)}")
    return frame[RAW_COLUMNS].astype(str)


def normalize_fred_observations(raw: pd.DataFrame, *, vintages: bool = False) -> pd.DataFrame:
    """Strict ``date``/``value`` table from raw FRED observations.

    ``"."`` (no observation, e.g. a US holiday) becomes NaN; any other
    non-numeric value raises. Without ``vintages`` a repeated date raises; with
    it the key is (``date``, ``realtime_start``) and realtime columns are kept.
    """
    missing = set(RAW_COLUMNS).difference(raw.columns)
    if missing:
        raise DataValidationError(f"FRED observations lack fields {sorted(missing)}")
    frame = pd.DataFrame()
    for column in ("date", "realtime_start", "realtime_end"):
        text = raw[column].astype(str).str.strip()
        # ALFRED marks a vintage that is still current with 9999-12-31; it is
        # outside the Timestamp range, so it becomes NaT ("open-ended").
        open_ended = (text == OPEN_ENDED) & (column == "realtime_end")
        parsed = pd.to_datetime(text.where(~open_ended), format="%Y-%m-%d", errors="coerce")
        if (parsed.isna() & ~open_ended).any():
            bad_rows = list(raw.index[parsed.isna()][:5])
            raise DataValidationError(f"invalid FRED {column} at rows {bad_rows}")
        frame[column] = parsed
    text = raw["value"].astype(str).str.strip()
    is_marker = text == MISSING_MARKER
    numbers = pd.to_numeric(text.where(~is_marker), errors="coerce")
    bad = numbers.isna() & ~is_marker
    if bad.any():
        bad_rows = list(raw.index[bad][:5])
        raise DataValidationError(f"non-numeric FRED values at rows {bad_rows}")
    if not np.isfinite(numbers[~is_marker]).all():
        raise DataValidationError("non-finite FRED values")
    frame["value"] = numbers.astype(float)
    key = ["date", "realtime_start"] if vintages else ["date"]
    duplicated = frame.duplicated(key, keep=False)
    if duplicated.any():
        examples = frame.loc[duplicated, "date"].dt.date.unique()[:3].tolist()
        raise DuplicateDateError(f"duplicate FRED observations for {examples}")
    frame = frame.sort_values(key, ignore_index=True)
    columns = ["date", "value", "realtime_start", "realtime_end"] if vintages else ["date", "value"]
    return frame[columns]


def save_fred_download(download: FREDDownload, raw_dir: str | Path) -> Path:
    """Write ``<series_id>.csv`` (raw strings) and ``<series_id>.json`` metadata."""
    directory = Path(raw_dir)
    directory.mkdir(parents=True, exist_ok=True)
    csv_path = directory / f"{download.series_id}.csv"
    raw_frame(download).to_csv(csv_path, index=False)
    metadata_path = directory / f"{download.series_id}.json"
    metadata_path.write_text(json.dumps(download.metadata(), indent=2), encoding="utf-8")
    return csv_path


def load_fred_series(path: str | Path, *, vintages: bool = False) -> pd.DataFrame:
    """Read a stored raw series through the same strict normalizer."""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(file_path)
    raw = pd.read_csv(file_path, dtype=str, keep_default_na=False)
    return normalize_fred_observations(raw, vintages=vintages)


def fred_wide(series: Mapping[str, pd.DataFrame]) -> pd.DataFrame:
    """Outer-join latest-vintage series into ``date`` + one column per series.

    Missing cells stay NaN; ``align_asof`` handles them column by column.
    """
    if not series:
        raise ValueError("no series to combine")
    columns = []
    for name, frame in series.items():
        if frame["date"].duplicated().any():
            raise DuplicateDateError(f"{name} has repeated dates; pass latest-vintage series")
        columns.append(frame.set_index("date")["value"].rename(name))
    wide = pd.concat(columns, axis=1, join="outer").sort_index()
    wide.index.name = "date"
    return wide.reset_index()


def first_release_dates(
    series_id: str,
    api_key: str,
    start_date: date | datetime | str,
    *,
    window_years: int = 4,
    config: FREDSourceConfig | None = None,
    http_get: Callable[[str, float], bytes] | None = None,
) -> pd.Series:
    """First ALFRED vintage date of each non-missing observation.

    FRED caps a vintage request at 2000 vintage dates, so the realtime axis is
    split into windows of ``window_years``; the earliest ``realtime_start``
    across windows is the first release. Windows before the series entered
    ALFRED are skipped. Observations first seen on the earliest tracked
    vintage are dropped: that date is when ALFRED started tracking, not when
    the value was published. The result is indexed by observation date.
    """
    start = pd.Timestamp(_iso_date(start_date))
    edges = list(pd.date_range(start, pd.Timestamp.today(), freq=f"{window_years}YS"))
    edges = [start] + [edge for edge in edges if edge > start]
    parts = []
    for index, window_start in enumerate(edges):
        is_last = index == len(edges) - 1
        window_end = OPEN_ENDED if is_last else edges[index + 1] - pd.Timedelta(days=1)
        try:
            download = download_fred_series(
                series_id,
                api_key,
                start,
                realtime_start=window_start,
                realtime_end=window_end,
                output_type=4,
                config=config,
                http_get=http_get,
            )
        except EmptyResponseError:
            continue
        except IngestionHTTPError as exc:
            if "does not exist in ALFRED" in str(exc):
                continue
            raise
        raw = raw_frame(download).drop_duplicates()
        parts.append(normalize_fred_observations(raw, vintages=True))
    if not parts:
        raise EmptyResponseError(f"ALFRED has no vintages for {series_id}")
    vintages = pd.concat(parts, ignore_index=True)
    vintages = vintages[vintages["value"].notna()]
    first = vintages.groupby("date")["realtime_start"].min()
    first = first[first > vintages["realtime_start"].min()]
    return first.rename(series_id)


def release_lags(first_release: pd.Series) -> pd.Series:
    """Calendar days from each observation date (index) to its first release."""
    index = pd.DatetimeIndex(first_release.index)
    return (pd.to_datetime(first_release) - index.to_series(index=first_release.index)).dt.days


def release_available_from(first_release: pd.Series, use_delay_days: int = 1) -> pd.Series:
    """First morning on which each released value can be used.

    A value first seen on vintage date R was published during R, so it is
    usable from R + ``use_delay_days``. A vintage dated before its own
    observation (an ALFRED recording artifact on US holidays) is moved to the
    observation date first, so availability never precedes the data.
    """
    if use_delay_days < 0:
        raise ValueError("use_delay_days must be non-negative")
    released = pd.to_datetime(first_release)
    observed = pd.Series(pd.DatetimeIndex(first_release.index), index=first_release.index)
    return released.where(released >= observed, observed) + pd.Timedelta(days=use_delay_days)


def save_first_releases(first_release: pd.Series, raw_dir: str | Path) -> Path:
    """Write ``<series_id>_first_release.csv`` (``date``, ``first_release``)."""
    directory = Path(raw_dir)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{first_release.name}_first_release.csv"
    frame = pd.DataFrame({"date": first_release.index, "first_release": first_release.to_numpy()})
    frame.to_csv(path, index=False, date_format="%Y-%m-%d")
    return path


def load_first_releases(path: str | Path) -> pd.Series:
    """Read a stored first-release file; dates must be unique and parseable."""
    frame = pd.read_csv(path, dtype=str)
    if list(frame.columns) != ["date", "first_release"]:
        raise DataValidationError(f"unexpected first-release columns in {path}")
    parsed = {
        column: pd.to_datetime(frame[column], format="%Y-%m-%d", errors="coerce")
        for column in frame.columns
    }
    if any(values.isna().any() for values in parsed.values()):
        raise DataValidationError(f"invalid dates in {path}")
    if parsed["date"].duplicated().any():
        raise DuplicateDateError(f"repeated observation dates in {path}")
    name = Path(path).name.removesuffix("_first_release.csv")
    return pd.Series(parsed["first_release"].to_numpy(), index=parsed["date"], name=name)


WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MIN_WEEKDAY_OBS = 30


def publication_lag_days(lags: pd.Series, quantile: float = 0.99, use_delay_days: int = 1) -> int:
    """``min_lag_days`` for ``align_asof`` from first-release lags.

    ``lags`` holds calendar days between each observation date (index) and
    its first ALFRED vintage date. A value first seen on vintage date R was
    published at some time during R, so a decision taken on the morning of a
    day can only use it from R + ``use_delay_days``. The rule is the ceiling
    of the ``quantile`` of the lags plus that delay. The maximum is not used:
    a single outage would push every origin onto stale data.
    """
    if not 0 < quantile <= 1:
        raise ValueError("quantile must be in (0, 1]")
    if use_delay_days < 0:
        raise ValueError("use_delay_days must be non-negative")
    values = pd.Series(lags, dtype=float).dropna()
    if values.empty:
        raise ValueError("no publication lags to summarize")
    if (values < 0).any():
        raise DataValidationError("negative publication lags: a value released before its date")
    return int(np.ceil(values.quantile(quantile))) + use_delay_days


def publication_lags_by_weekday(
    lags: pd.Series, quantile: float = 0.99, use_delay_days: int = 1
) -> list[int]:
    """``publication_lag_days`` for observations dated Monday ... Sunday.

    Calendar-day lags depend on the weekday of the observation (a Friday value
    is released on Monday; a weekly release makes Monday values the oldest),
    so one number per series either leaks or wastes days. Weekdays with fewer
    than ``MIN_WEEKDAY_OBS`` observations use the all-days rule.
    """
    values = pd.Series(lags, dtype=float).dropna()
    overall = publication_lag_days(values, quantile, use_delay_days)
    weekday = pd.DatetimeIndex(values.index).day_of_week
    result = []
    for day in range(7):
        subset = values[weekday == day]
        enough = len(subset) >= MIN_WEEKDAY_OBS
        result.append(publication_lag_days(subset, quantile, use_delay_days) if enough else overall)
    return result


def summarize_publication_lags(
    first_releases: Mapping[str, pd.Series], quantile: float = 0.99, use_delay_days: int = 1
) -> pd.DataFrame:
    """Per-series first-release lag summary and fallback ``min_lag_days`` by weekday.

    ALFRED dates some observations before their own date (e.g. VIX on US
    holidays carries the previous Friday's vintage date). Those negative lags
    are vintage-recording artifacts, not publication delays; they are left
    out of the quantiles and counted in ``n_negative``.
    """
    rows = []
    for series_id, first_release in first_releases.items():
        all_lags = release_lags(first_release)
        lags = all_lags[all_lags >= 0]
        by_weekday = publication_lags_by_weekday(lags, quantile, use_delay_days)
        rows.append(
            {
                "series_id": series_id,
                "tracked_from": all_lags.index.min().date(),
                "n_obs": len(lags),
                "n_negative": int((all_lags < 0).sum()),
                "median": lags.median(),
                "p90": lags.quantile(0.9),
                "p99": lags.quantile(0.99),
                "max": lags.max(),
                **dict(zip(WEEKDAYS, by_weekday)),
            }
        )
    return pd.DataFrame(rows).set_index("series_id")


def download_all(
    series_ids: Iterable[str],
    raw_dir: str | Path,
    start_date: date | datetime | str | None = None,
    *,
    api_key: str | None = None,
    config: FREDSourceConfig | None = None,
    http_get: Callable[[str, float], bytes] | None = None,
) -> dict[str, Path]:
    """Download and store each series; stops at the first failure."""
    key = api_key or load_fred_api_key()
    paths = {}
    for series_id in series_ids:
        download = download_fred_series(
            series_id, key, start_date, config=config, http_get=http_get
        )
        raw_frame(download)  # schema check before anything is written
        paths[series_id] = save_fred_download(download, raw_dir)
    return paths


def main(argv: list[str] | None = None) -> None:
    """Download the configured series, or with ``--lags`` their ALFRED first releases."""
    import argparse

    from trm_forecast.paths import load_config, project_root

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--lags", action="store_true", help="download first-release dates")
    args = parser.parse_args(argv)
    root = project_root()
    settings = load_config(root)["fred"]
    raw_dir = root / settings["raw_dir"]
    key = load_fred_api_key(root / ".env")
    if args.lags:
        first_releases = {}
        for series_id in settings["series"]:
            first = first_release_dates(series_id, key, settings["start_date"])
            save_first_releases(first, raw_dir)
            first_releases[series_id] = first
        table = summarize_publication_lags(
            first_releases, settings["lag_quantile"], settings["use_delay_days"]
        )
        table.to_csv(raw_dir / "publication_lags.csv")
        print(table.to_string())
        print("\nfallback_min_lag_days for configs/base.json (Mon..Sun):")
        for series_id, row in table[list(WEEKDAYS)].astype(int).iterrows():
            print(f"    {series_id}: {row.tolist()}")
        return
    paths = download_all(settings["series"], raw_dir, settings["start_date"], api_key=key)
    for series_id, path in paths.items():
        frame = load_fred_series(path)
        print(
            f"{series_id}: {len(frame)} rows, {frame['value'].isna().sum()} missing, "
            f"{frame['date'].min().date()} -> {frame['date'].max().date()}"
        )


if __name__ == "__main__":
    main()
