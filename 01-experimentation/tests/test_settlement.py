from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from utils.business.settlement import choose_settlement_day, evaluate_settlement

HORIZONS = (1, 2, 3)


def test_waits_only_for_an_expected_benefit_above_the_edge():
    p_best = np.array([0.5, 0.1, 0.4])
    assert choose_settlement_day(p_best, np.array([0.0, 3.0, 1.0]), min_edge=2.0) == 1
    assert choose_settlement_day(p_best, np.array([0.0, 3.0, 1.0]), min_edge=3.0) == 0
    assert choose_settlement_day(p_best, np.array([0.0, -1.0, -2.0]), min_edge=0.0) == 0


def test_probability_breaks_ties_in_expected_benefit():
    assert choose_settlement_day([0.2, 0.3, 0.5], [0.0, 2.0, 2.0], 0.0) == 2


def test_a_flat_forecast_settles_on_day_one():
    assert choose_settlement_day([0.45, 0.1, 0.45], [0.0, 0.0, 0.0], 0.0) == 0


def test_invalid_inputs_raise():
    with pytest.raises(ValueError):
        choose_settlement_day([0.5, 0.5], [0.0], 0.0)
    with pytest.raises(ValueError):
        choose_settlement_day([0.5, 0.5], [0.0, np.nan], 0.0)
    with pytest.raises(ValueError):
        choose_settlement_day([0.5, 0.5], [0.0, 1.0], -1.0)


def test_evaluate_settlement_reads_actuals_only_after_the_choice():
    rows = [
        {"model": "m", "forecast_origin": "2024-01-02", "horizon": h, "status": "ok",
         "actual": actual, "p_best_importer": 1 / 3, "p_best_exporter": 1 / 3,
         "expected_benefit_importer": benefit, "expected_benefit_exporter": -benefit}
        for h, actual, benefit in zip(HORIZONS, [4000.0, 3990.0, 4010.0], [0.0, 5.0, 1.0])
    ]  # fmt: skip
    rows.append(rows[0] | {"forecast_origin": "2024-01-03"})  # incomplete origin: skipped
    result = evaluate_settlement(pd.DataFrame(rows), HORIZONS, usd_amount=100, min_edge=0.0)
    importer = result.set_index("operation").loc["importer"]
    exporter = result.set_index("operation").loc["exporter"]
    assert len(result) == 2
    assert importer["chosen_horizon"] == 2 and importer["gross_cop_benefit"] == pytest.approx(1000)
    assert exporter["chosen_horizon"] == 1 and exporter["gross_cop_benefit"] == 0
