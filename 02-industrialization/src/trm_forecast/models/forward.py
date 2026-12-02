"""Indicative USD/COP forward from covered interest parity.

A forward fixes today the rate of a future settlement. It is not a forecast of the TRM: it is the
spot plus the cost of holding pesos instead of dollars until that day,

    F = S * (1 + i_COP * d / basis) / (1 + i_USD * d / basis)

with ``d`` the calendar days from the origin to the settlement day, simple money-market rates and
an ACT/``basis`` day count (IBR and the Fed funds rate are both quoted on a 360-day basis). With
COP rates above USD rates the forward is above the spot: an exporter who fixes it receives more
pesos later, an importer pays more, and in present value both equal settling today.

It is indicative: banks quote forwards from the NDF market, whose points also carry the
cross-currency basis and their margin, and the rates here are overnight, not term rates.
"""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd


def forward_levels(
    spot: float,
    origin: pd.Timestamp,
    settlement_days: Sequence[pd.Timestamp],
    cop_rate_pct: float,
    usd_rate_pct: float,
    basis_days: int,
) -> list[float]:
    """Forward rate (COP per USD) for each settlement day after ``origin``."""
    if spot <= 0:
        raise ValueError("spot must be positive")
    levels = []
    for day in settlement_days:
        days = (pd.Timestamp(day) - pd.Timestamp(origin)).days
        if days < 0:
            raise ValueError("settlement days must not precede the origin")
        fraction = days / basis_days
        levels.append(
            spot * (1 + cop_rate_pct / 100 * fraction) / (1 + usd_rate_pct / 100 * fraction)
        )
    return levels
