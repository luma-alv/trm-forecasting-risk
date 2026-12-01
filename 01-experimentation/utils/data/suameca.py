"""Readers for SUAMECA downloads that are not CSV exports.

- ``load_suameca_json``: a series from the SUAMECA REST service
  (``consultaInformacionSerie?idSerie=<id>``), saved as returned: a list with one object whose
  ``data`` holds ``[epoch_ms, value]`` pairs stamped at midnight in Bogota. One row per
  observation date; nothing is filled.
- ``load_monthly_trade``: a BanRep foreign-trade workbook (``sec_ext_009`` exports FOB,
  ``sec_ext_010`` imports CIF). The year is written only on each January row and months are
  Spanish names; each row becomes the month-end date it describes. Footnote rows are dropped; a
  month with a non-numeric value, or a value next to an unknown month label, raises.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from utils.data.validation import DataValidationError, DuplicateDateError

BOGOTA = "America/Bogota"
MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
    "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}  # fmt: skip
# BanRep labels April 2008 of sec_ext_010 as "April"; English names are accepted as aliases
MONTHS |= {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}  # fmt: skip
YEAR = re.compile(r"(19|20)\d{2}")


def load_suameca_json(path: str | Path, name: str) -> pd.DataFrame:
    """Columns ``date`` and ``name`` from a SUAMECA REST-service JSON file."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, list) or len(payload) != 1 or "data" not in payload[0]:
        raise DataValidationError(f"{path} is not a single SUAMECA series")
    points = payload[0]["data"]
    if not points:
        raise DataValidationError(f"{path} has no data points")
    stamps = pd.to_datetime([point[0] for point in points], unit="ms", utc=True)
    local = stamps.tz_convert(BOGOTA)
    if (local.hour != 0).any() or (local.minute != 0).any():
        raise DataValidationError(f"{path} has timestamps that are not Bogota midnights")
    frame = pd.DataFrame(
        {"date": local.tz_localize(None).normalize(), name: [float(point[1]) for point in points]}
    )
    if frame["date"].duplicated().any():
        raise DuplicateDateError(f"duplicate dates in {path}")
    return frame.sort_values("date", ignore_index=True)


def load_monthly_trade(path: str | Path, value_column: int, name: str) -> pd.DataFrame:
    """Columns ``date`` (month end) and ``name`` from a BanRep trade workbook.

    ``value_column`` is the 0-based column of the series in the sheet (the total is column 2 in
    both ``sec_ext_009`` and ``sec_ext_010``). Values are millions of USD.
    """
    sheet = pd.read_excel(path, sheet_name=0, header=None)
    rows, year = [], None
    for _, row in sheet.iterrows():
        match = YEAR.search(str(row.iloc[0])) if pd.notna(row.iloc[0]) else None
        if match:
            year = int(match.group(0))
        label = str(row.iloc[1]).strip().lower() if pd.notna(row.iloc[1]) else ""
        value = pd.to_numeric(row.iloc[value_column], errors="coerce")
        if label and label not in MONTHS and pd.notna(value) and year is not None:
            raise DataValidationError(f"unknown month label {row.iloc[1]!r} in {path}")
        month = MONTHS.get(label)
        if month is None or year is None:
            continue
        if pd.isna(value):
            raise DataValidationError(f"non-numeric value for {year}-{month:02d} in {path}")
        rows.append({"date": pd.Timestamp(year, month, 1) + pd.offsets.MonthEnd(0), name: value})
    frame = pd.DataFrame(rows)
    if frame.empty:
        raise DataValidationError(f"no monthly rows found in {path}")
    if frame["date"].duplicated().any():
        raise DuplicateDateError(f"duplicate months in {path}")
    return frame.sort_values("date", ignore_index=True)
