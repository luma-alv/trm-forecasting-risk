from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from utils.data import suameca
from utils.data.suameca import load_monthly_trade, load_suameca_json
from utils.data.validation import DataValidationError, DuplicateDateError

BOGOTA_MIDNIGHT_MS = 1199250000000  # 2008-01-02 00:00 in Bogota (UTC-5)
DAY_MS = 86_400_000


def _write_json(tmp_path, points):
    path = tmp_path / "series.json"
    path.write_text(json.dumps([{"id": 241, "nombre": "IBR", "data": points}]), encoding="utf-8")
    return path


def test_suameca_json_becomes_dated_rows(tmp_path):
    path = _write_json(tmp_path, [[BOGOTA_MIDNIGHT_MS, 8.95], [BOGOTA_MIDNIGHT_MS + DAY_MS, 8.97]])
    frame = load_suameca_json(path, "ibr_overnight")
    assert frame["date"].tolist() == list(pd.to_datetime(["2008-01-02", "2008-01-03"]))
    assert frame["ibr_overnight"].tolist() == [8.95, 8.97]


def test_suameca_json_rejects_duplicates_and_non_midnight_stamps(tmp_path):
    with pytest.raises(DuplicateDateError):
        load_suameca_json(_write_json(tmp_path, [[BOGOTA_MIDNIGHT_MS, 1.0]] * 2), "x")
    with pytest.raises(DataValidationError):
        load_suameca_json(_write_json(tmp_path, [[BOGOTA_MIDNIGHT_MS + 3_600_000, 1.0]]), "x")


def _sheet(rows):
    header = [["EXPORTACIONES TOTALES", None, None], [None, None, None], ["Período", None, "Total"]]
    footer = [[None, None, None], ["(pr) Preliminar.", None, None], ["Fuente: DANE", None, None]]
    return pd.DataFrame(header + rows + footer)


def test_monthly_trade_fills_the_year_and_uses_month_ends(monkeypatch):
    rows = [
        ["2007", "Diciembre", 10.0],
        ["2008", "Enero", 11.0],
        [None, "Febrero", 12.0],
        [None, "April", 13.0],
    ]
    monkeypatch.setattr(suameca.pd, "read_excel", lambda *a, **k: _sheet(rows))
    frame = load_monthly_trade("ignored.xls", 2, "exports")
    assert frame["date"].tolist() == list(
        pd.to_datetime(["2007-12-31", "2008-01-31", "2008-02-29", "2008-04-30"])
    )
    assert frame["exports"].tolist() == [10.0, 11.0, 12.0, 13.0]


def test_monthly_trade_rejects_a_missing_value(monkeypatch):
    rows = [["2008", "Enero", np.nan]]
    monkeypatch.setattr(suameca.pd, "read_excel", lambda *a, **k: _sheet(rows))
    with pytest.raises(DataValidationError):
        load_monthly_trade("ignored.xls", 2, "exports")


def test_monthly_trade_rejects_an_unknown_month_label(monkeypatch):
    rows = [["2008", "Enero", 11.0], [None, "Marz0", 12.0]]
    monkeypatch.setattr(suameca.pd, "read_excel", lambda *a, **k: _sheet(rows))
    with pytest.raises(DataValidationError):
        load_monthly_trade("ignored.xls", 2, "exports")
