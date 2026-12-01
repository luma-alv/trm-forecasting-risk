import pandas as pd
import pytest

from trm_forecast.data.banrep import (
    compare_trm_sources,
    load_banrep_tes,
    load_banrep_trm,
    tes_column_name,
    trm_on_dates,
)
from trm_forecast.data.validation import DataValidationError, DuplicateDateError

TRM_HEADER = '"Periodo(MMM DD, AAAA)","Tasa Representativa del Mercado (TRM)"'
TES_HEADER = (
    '"Periodo(MMM DD, AAAA)",'
    '"Tasa de interés Cero Cupón, Títulos de Tesorería (TES), pesos - 1 año",'
    '"Tasa de interés Cero Cupón, Títulos de Tesorería (TES), pesos - 10 años",'
    '"Tasa de interés Cero Cupón, Títulos de Tesorería (TES), UVR - 10 años"'
)


def write(tmp_path, name, lines):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    return path


def test_trm_export_parses_bom_slash_dates_and_keeps_calendar_days(tmp_path):
    path = write(
        tmp_path,
        "trm.csv",
        [TRM_HEADER, '"2026/11/06",3228.26', '"2026/11/07",3237.83', '"2026/11/08",3237.83'],
    )
    trm = load_banrep_trm(path)

    assert list(trm.columns) == ["date", "trm"]
    assert trm["date"].tolist() == list(pd.date_range("2026-11-06", periods=3))
    assert trm["trm"].tolist() == [3228.26, 3237.83, 3237.83]


@pytest.mark.parametrize(
    "rows, error",
    [
        (['"2026/11/06",3228.26', '"2026/11/08",3237.83'], DataValidationError),  # calendar gap
        (['"2026/11/06",3228.26', '"2026/11/06",3237.83'], DuplicateDateError),
        (['"06/11/2026",3228.26'], DataValidationError),  # wrong date format
        (['"2026/11/06",'], DataValidationError),  # blank TRM
        (['"2026/11/06",abc'], DataValidationError),
        (['"2026/11/06",-1'], DataValidationError),
    ],
)
def test_trm_export_rejects_invalid_records(tmp_path, rows, error):
    path = write(tmp_path, "trm.csv", [TRM_HEADER, *rows])
    with pytest.raises(error):
        load_banrep_trm(path)


def test_tes_headers_map_to_short_names():
    assert tes_column_name("Tasa de interés Cero Cupón, Títulos de Tesorería (TES), pesos - 5 años") == "tes_cop_5y"
    assert tes_column_name("Tasa de interés Cero Cupón, Títulos de Tesorería (TES), UVR - 1 año") == "tes_uvr_1y"
    with pytest.raises(DataValidationError):
        tes_column_name("Tasa de política monetaria")


def test_tes_export_keeps_missing_uvr_as_nan_and_allows_negative_real_rates(tmp_path):
    path = write(
        tmp_path,
        "tes.csv",
        [TES_HEADER, '"2003/01/03",10.46,14.47,', '"2003/01/02",10.75,14.69,-0.25'],
    )
    tes = load_banrep_tes(path)

    assert list(tes.columns) == ["date", "tes_cop_1y", "tes_cop_10y", "tes_uvr_10y"]
    assert tes["date"].is_monotonic_increasing
    assert tes.loc[0, "tes_uvr_10y"] == -0.25
    assert pd.isna(tes.loc[1, "tes_uvr_10y"])


def test_tes_export_rejects_implausible_rates(tmp_path):
    path = write(tmp_path, "tes.csv", [TES_HEADER, '"2003/01/02",1075,14.69,7.68'])
    with pytest.raises(DataValidationError):
        load_banrep_tes(path)


def test_trm_on_dates_and_source_comparison(tmp_path):
    path = write(
        tmp_path,
        "trm.csv",
        [TRM_HEADER, '"2026/11/06",3228.26', '"2026/11/07",3237.83', '"2026/11/08",3237.83'],
    )
    trm = load_banrep_trm(path)

    assert trm_on_dates(trm, ["2026-11-08"]).tolist() == [3237.83]
    with pytest.raises(DataValidationError):
        trm_on_dates(trm, ["2026-11-10"])

    certified = pd.DataFrame({"date": ["2026-11-06", "2026-11-07", "2026-12-01"], "trm": [3228.26, 3237.80, 1.0]})
    comparison = compare_trm_sources(trm, certified)
    assert comparison["date"].tolist() == list(pd.to_datetime(["2026-11-06", "2026-11-07"]))
    assert comparison["matches"].tolist() == [True, False]
