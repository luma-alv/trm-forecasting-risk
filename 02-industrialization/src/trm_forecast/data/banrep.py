"""Loaders for CSV exports from Banco de la República (SUAMECA).

SUAMECA exports share one layout: a UTF-8 file with BOM, a first column
labelled ``Periodo(MMM DD, AAAA)`` whose values are actually ``YYYY/MM/DD``,
and one column per series with the full Spanish series name as header.

Two exports are supported:

- TRM: one row per *calendar* day with the TRM in force that day. Weekends and
  holidays repeat the last certified value, so the file answers "which TRM
  applies on date D", not "on which dates was a new TRM certified".
- TES zero-coupon rates: one row per trading day, in percent, for COP (pesos)
  and UVR (inflation-indexed) curves at 1, 5 and 10 years. UVR columns have
  gaps; they are kept as NaN and never filled here.

Validation is strict, like ``trm_forecast.data.validation``: bad dates,
duplicate dates, unknown columns or non-numeric cells raise errors. Nothing is
imputed, deduplicated or removed.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

from trm_forecast.data.validation import DataValidationError, DuplicateDateError

DATE_HEADER_PREFIX = "periodo"
DATE_FORMAT = "%Y/%m/%d"
TRM_HEADER = "tasa representativa del mercado (trm)"
TES_HEADER = re.compile(r"cero cup[oó]n.*\(tes\),\s*(pesos|uvr)\s*-\s*(\d+)\s*a[nñ]os?$")
TES_CURRENCY = {"pesos": "cop", "uvr": "uvr"}
# Percent bounds: UVR real rates can be slightly negative; nothing near 100%.
TES_RATE_BOUNDS = (-20.0, 100.0)


def _normalize_header(header: str) -> str:
    return unicodedata.normalize("NFC", str(header)).strip().lower()


def _read_suameca(path: str | Path) -> pd.DataFrame:
    frame = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    if frame.empty:
        raise DataValidationError(f"{path} contains no rows")
    date_column = frame.columns[0]
    if not _normalize_header(date_column).startswith(DATE_HEADER_PREFIX):
        raise DataValidationError(f"first column must be the SUAMECA period column, got '{date_column}'")
    dates = pd.to_datetime(frame[date_column].str.strip(), format=DATE_FORMAT, errors="coerce")
    if dates.isna().any():
        bad_rows = list(dates.index[dates.isna()][:5])
        raise DataValidationError(f"invalid dates in '{date_column}' at rows {bad_rows}")
    if dates.duplicated().any():
        repeated = sorted(dates[dates.duplicated(keep=False)].dt.date.astype(str).unique())[:5]
        raise DuplicateDateError(f"duplicate dates in {path}: {repeated}")
    frame = frame.drop(columns=[date_column])
    frame.insert(0, "date", dates)
    return frame


def _parse_numeric(values: pd.Series, column: str) -> pd.Series:
    text = values.str.strip()
    numeric = pd.to_numeric(text, errors="coerce")
    invalid = numeric.isna() & (text != "")
    invalid |= numeric.notna() & ~np.isfinite(numeric)
    if invalid.any():
        bad_rows = list(invalid.index[invalid][:5])
        raise DataValidationError(f"non-numeric values in '{column}' at rows {bad_rows}")
    return numeric.astype(float)


def tes_column_name(header: str) -> str:
    """Map a SUAMECA TES header to ``tes_<cop|uvr>_<n>y``."""
    match = TES_HEADER.search(_normalize_header(header))
    if match is None:
        raise DataValidationError(f"unrecognized TES column '{header}'")
    currency, years = match.groups()
    return f"tes_{TES_CURRENCY[currency]}_{int(years)}y"


def load_banrep_trm(path: str | Path) -> pd.DataFrame:
    """Load the calendar-daily SUAMECA TRM export as ``date, trm``.

    Every calendar day between the first and last date must be present and
    every value must be positive; a gap or a blank cell raises an error.
    """
    frame = _read_suameca(path)
    if [_normalize_header(column) for column in frame.columns[1:]] != [TRM_HEADER]:
        raise DataValidationError(f"expected a single TRM column, got {list(frame.columns[1:])}")
    trm = _parse_numeric(frame.iloc[:, 1], "trm")
    if trm.isna().any() or (trm <= 0).any():
        bad_rows = list(trm.index[trm.isna() | (trm <= 0)][:5])
        raise DataValidationError(f"missing or non-positive TRM at rows {bad_rows}")
    result = pd.DataFrame({"date": frame["date"], "trm": trm}).sort_values("date", ignore_index=True)
    expected_days = (result["date"].iloc[-1] - result["date"].iloc[0]).days + 1
    if expected_days != len(result):
        raise DataValidationError(
            f"calendar-daily TRM has {expected_days - len(result)} missing calendar days"
        )
    return result


def load_banrep_tes(path: str | Path) -> pd.DataFrame:
    """Load the SUAMECA zero-coupon TES export as ``date, tes_<curve>_<n>y``.

    Rates stay in percent. Blank cells become NaN; rows are kept even when a
    curve is missing so that coverage can be audited.
    """
    frame = _read_suameca(path)
    renamed = {column: tes_column_name(column) for column in frame.columns[1:]}
    if len(set(renamed.values())) != len(renamed):
        raise DataValidationError(f"TES columns map to duplicate names: {renamed}")
    result = pd.DataFrame({"date": frame["date"]})
    low, high = TES_RATE_BOUNDS
    for original, name in renamed.items():
        values = _parse_numeric(frame[original], name)
        out_of_bounds = values.notna() & ((values < low) | (values > high))
        if out_of_bounds.any():
            bad_rows = list(values.index[out_of_bounds][:5])
            raise DataValidationError(f"'{name}' outside {TES_RATE_BOUNDS} percent at rows {bad_rows}")
        result[name] = values
    ordered = ["date", *sorted(result.columns[1:], key=_tes_sort_key)]
    return result[ordered].sort_values("date", ignore_index=True)


def _tes_sort_key(name: str) -> tuple[str, int]:
    _, currency, years = name.split("_")
    return currency, int(years.rstrip("y"))


def trm_on_dates(trm_daily: pd.DataFrame, dates) -> pd.Series:
    """TRM in force on each requested date, from the calendar-daily export.

    Raises if a requested date falls outside the export instead of
    extrapolating.
    """
    series = trm_daily.set_index("date")["trm"]
    requested = pd.DatetimeIndex(pd.to_datetime(dates)).normalize()
    missing = requested.difference(series.index)
    if len(missing):
        raise DataValidationError(f"no TRM in force for {len(missing)} dates, e.g. {missing[:3].date.tolist()}")
    return series.reindex(requested).rename("trm")


def compare_trm_sources(trm_daily: pd.DataFrame, certified: pd.DataFrame, tolerance: float = 0.005) -> pd.DataFrame:
    """Compare certified TRM records (e.g. ``ceyp-9c7c``) with the BanRep export.

    ``certified`` needs ``date`` (validity start) and ``trm``. Returns one row
    per certified date inside the BanRep range with both values and whether
    they match within ``tolerance`` COP.
    """
    banrep = trm_daily.set_index("date")["trm"]
    dates = pd.to_datetime(certified["date"]).dt.normalize()
    inside = dates.between(banrep.index.min(), banrep.index.max())
    result = pd.DataFrame(
        {
            "date": dates[inside].to_numpy(),
            "trm_certified": pd.to_numeric(certified.loc[inside, "trm"]).to_numpy(),
        }
    )
    result["trm_banrep"] = banrep.reindex(result["date"]).to_numpy()
    result["difference"] = result["trm_certified"] - result["trm_banrep"]
    result["matches"] = result["difference"].abs() <= tolerance
    return result
