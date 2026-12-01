from __future__ import annotations

import pandas as pd
from fastapi.testclient import TestClient

import api


def _fake_forecast(horizons, root=None):
    horizons = list(horizons)
    return pd.DataFrame(
        {
            "origin": pd.Timestamp("2026-12-01"),
            "horizon": horizons,
            "target_date": pd.bdate_range("2026-12-02", periods=len(horizons)),
            "forecast": 4000.0,
            "model": "persistence",
        }
    )


def test_forecast_endpoint_returns_requested_horizons(monkeypatch):
    monkeypatch.setattr(api, "forecast", _fake_forecast)
    client = TestClient(api.app)
    response = client.get("/forecast", params={"horizon": 3})
    assert response.status_code == 200
    body = response.json()
    assert body["origin"] == "2026-12-01"
    assert [row["horizon"] for row in body["forecast"]] == [1, 2, 3]


def test_forecast_endpoint_rejects_horizons_outside_one_to_ten():
    client = TestClient(api.app)
    assert client.get("/forecast", params={"horizon": 11}).status_code == 400
    assert client.get("/health").json() == {"status": "ok"}
