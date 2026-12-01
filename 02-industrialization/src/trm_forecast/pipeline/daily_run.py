"""Daily run: write the production forecast for the next business days to a CSV.

``python -m trm_forecast.pipeline.daily_run --output 00-data/processed/daily_forecast.csv``
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from trm_forecast.paths import project_root
from trm_forecast.predict import forecast


def run(output_path: str | Path, root: Path | None = None) -> pd.DataFrame:
    """Compute ``forecast()`` and write it to ``output_path`` (relative to the repo root)."""
    base = root if root is not None else project_root()
    result = forecast(root=base)
    output = base / output_path
    output.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(output, index=False)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the daily TRM forecast")
    parser.add_argument("--output", required=True, help="CSV path relative to the repo root")
    args = parser.parse_args()
    result = run(args.output)
    print(result.to_string(index=False))


if __name__ == "__main__":
    main()
