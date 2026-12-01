from __future__ import annotations

import pandas as pd
import pytest

from trm_forecast.data.target import business_day_trm
from trm_forecast.predict import forecast, persistence_forecast


def _trm_daily() -> pd.DataFrame:
    dates = pd.date_range("2026-11-27", "2026-12-09", freq="D")
    values = [4000.0 + day for day in range(len(dates))]
    frame = pd.DataFrame({"date": dates, "trm": values})
    # 2026-12-08 is a Colombian holiday; make 2026-12-09 repeat the 2026-12-07 value
    frame.loc[frame["date"] == "2026-12-09", "trm"] = frame.loc[
        frame["date"] == "2026-12-07", "trm"
    ].iloc[0]
    return frame


def test_business_day_trm_skips_weekends_and_holidays_and_flags_repeats():
    target = business_day_trm(_trm_daily())
    assert pd.Timestamp("2026-11-28") not in target.index  # Saturday
    assert pd.Timestamp("2026-12-08") not in target.index  # Inmaculada Concepcion
    assert target.loc["2026-12-09", "known_value"]
    assert not target.loc["2026-12-07", "known_value"]


def test_persistence_forecast_uses_the_last_level_and_next_business_days():
    target = business_day_trm(_trm_daily())
    result = persistence_forecast(target, horizons=(1, 2, 3))
    assert (result["forecast"] == target["trm"].iloc[-1]).all()
    assert result["origin"].iloc[0] == pd.Timestamp("2026-12-09")
    assert result["target_date"].tolist() == list(
        pd.to_datetime(["2026-12-10", "2026-12-11", "2026-12-14"])
    )
    with pytest.raises(ValueError):
        persistence_forecast(target, horizons=(0,))


def test_forecast_reads_paths_from_the_root_config(tmp_path):
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "base.yaml").write_text(
        "evaluation:\n  horizons: [1, 2]\nbanrep:\n  trm_daily_path: 00-data/raw/trm_daily.csv\n"
    )
    raw = tmp_path / "00-data" / "raw"
    raw.mkdir(parents=True)
    daily = _trm_daily()
    lines = ['"Periodo(MMM DD, AAAA)","Tasa Representativa del Mercado (TRM)"']
    lines += [f'"{day:%Y/%m/%d}",{value:.2f}' for day, value in zip(daily["date"], daily["trm"])]
    (raw / "trm_daily.csv").write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
    result = forecast(root=tmp_path)
    assert result["horizon"].tolist() == [1, 2]
    assert result["model"].eq("persistence").all()
