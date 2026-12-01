---
name: trm-python-style
description: Python style of trm-forecasting-risk (02-industrialization/src/trm_forecast, 03-serving, 04-application): function modules with type hints, double quotes, 100 columns, strict validation, parameters only from configs/base.yaml, no print/logging in library code, mandatory tests with leakage tests. Use it before creating or editing a .py file in that repo.
---

# trm-forecasting-risk: Python style

Adapted from `labsoft-gait`'s `gait-python-style`. The source of truth is `CLAUDE.md` §3.1
(style) and §3.2 (tests), at the repo root; read both first.

- **Structure:**
  - Function modules grouped by responsibility, with `@dataclass(frozen=True)` for configs and
    results. No `*Util` classes and no `__all__`.
  - `from __future__ import annotations` and type hints on public signatures.
  - Double quotes, 100 columns, `ruff format`.
- **Data integrity:** strict validation with explicit errors; never impute, deduplicate or drop
  silently.
- **Parameters:** parameters, paths, splits, horizons, seeds and thresholds come from
  `configs/base.yaml` through `trm_forecast.paths.load_config()`. Paths are built from
  `project_root()`.
- **Output:** no `print`/`logging` in library code (CLI `main()` only); return dataclasses or
  DataFrames.
- **Heavy libraries:** `statsmodels`, `arch` and `torch` are imported inside the function that
  uses them (extra `models`).
- **Tests are mandatory, a deliberate difference from Labsoft:**
  - One `02-industrialization/tests/test_<module>.py` per module, with no network.
  - A leakage test for anything that builds features, aligns data or forecasts: changing data
    after the origin does not change the result at the origin.
- **Checks:** run `uv run ruff check .` and `uv run ruff format --check .` (root), and
  `cd 02-industrialization && uv run pytest`.
- **Review:** run the `python-code-reviewer` agent (and `leakage-reviewer` for features, models
  or evaluation) before committing.
