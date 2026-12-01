"""Streamlit dashboard. It only talks to 03-serving over HTTP; it imports no project package.

Run with ``uv run streamlit run 04-application/dashboard.py`` while the API is up. The API URL
comes from the ``TRM_API_URL`` environment variable (default ``http://localhost:8000``).
"""

from __future__ import annotations

import os

import httpx
import pandas as pd
import streamlit as st

API_URL = os.environ.get("TRM_API_URL", "http://localhost:8000")
TIMEOUT_SECONDS = 10


def main() -> None:
    st.title("TRM settlement-day forecast")
    horizon = st.slider("Business days ahead", 1, 10, 10)
    try:
        response = httpx.get(
            f"{API_URL}/forecast", params={"horizon": horizon}, timeout=TIMEOUT_SECONDS
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        st.error(f"The forecast API is not reachable at {API_URL}: {exc}")
        return
    body = response.json()
    table = pd.DataFrame(body["forecast"]).set_index("date")
    st.caption(f"Origin {body['origin']} · model: {body['model']}")
    st.line_chart(table["trm"])
    st.dataframe(table)


if __name__ == "__main__":
    main()
