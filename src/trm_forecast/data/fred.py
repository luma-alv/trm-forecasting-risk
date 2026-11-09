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


def main() -> None:
    import yaml

    with open("configs/base.yaml", encoding="utf-8") as handle:
        settings = yaml.safe_load(handle)["fred"]
    paths = download_all(settings["series"], settings["raw_dir"], settings["start_date"])
    for series_id, path in paths.items():
        frame = load_fred_series(path)
        print(
            f"{series_id}: {len(frame)} rows, {frame['value'].isna().sum()} missing, "
            f"{frame['date'].min().date()} -> {frame['date'].max().date()}"
        )


if __name__ == "__main__":
    main()
