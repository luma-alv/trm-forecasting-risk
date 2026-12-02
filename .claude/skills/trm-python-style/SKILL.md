---
name: trm-python-style
description: Python style of trm-forecasting-risk (01-experimentation/utils, 02-industrialization/src/trm_forecast, 03-serving, 04-application): function modules with type hints, double quotes, 100 columns, strict validation, parameters only from configs/base.json, no print/logging in library code, no automated tests for now. Use it before creating or editing a .py file in that repo.
---

# trm-forecasting-risk: Python style

Adapted from `labsoft-gait`'s `gait-python-style`. The source of truth is `CLAUDE.md` §3.1
(style) and §3.2 (no tests), at the repo root; read both first.

- **Structure:**
  - Function modules grouped by responsibility, with `@dataclass(frozen=True)` for configs and
    results. No `*Util` classes and no `__all__`.
  - `from __future__ import annotations` and type hints on public signatures.
  - Double quotes, 100 columns, `ruff format`.
- **Data integrity:** strict validation with explicit errors; never impute, deduplicate or drop
  silently.
- **Parameters:** parameters, paths, splits, horizons, seeds and thresholds come from
  `configs/base.json` through `paths.load_config()` of the zone's own package. Paths are built from
  `project_root()`.
- **Output:** no `print`/`logging` in library code (CLI `main()` only); return dataclasses or
  DataFrames.
- **Heavy libraries:** `statsmodels`, `arch` and `torch` are imported inside the function that
  uses them (extra `models`).
- **No automated tests for now** (Santiago, 2026-12-01), as in Labsoft. Do not add `tests/`
  folders or pytest; correctness is checked by the reviewers and by running the notebooks.
- **Checks:** run `uv run ruff check .` and `uv run ruff format --check .` (root).
- **Review:** run the `python-code-reviewer` agent (and `leakage-reviewer` for features, models
  or evaluation) before committing.
