---
name: trm-project-structure
description: Zones, data contract, what is versioned and where every file goes in trm-forecasting-risk (00-data, 01-experimentation, 02-industrialization, 03-serving, 04-application, 05-deployment). Use it before creating, moving or renaming a file or folder, deciding where an output is written, or committing in that repo.
---

# trm-forecasting-risk: project structure

Adapted from `labsoft-gait`'s `gait-project-structure`. The source of truth is `CLAUDE.md` §4 at
the repo root; read it first. If this skill and `CLAUDE.md` disagree, `CLAUDE.md` wins.

## Zones

| Zone | Holds | Versioned |
|---|---|---|
| `00-data/` | `raw/` (as downloaded), `interim/` (normalized), `processed/` (features per origin), `models/` | only `.gitkeep` |
| `01-experimentation/` | `notebooks/NN_<topic>.ipynb`, `reports/`, `mlruns/` (ignored) | notebooks with outputs, reports |
| `02-industrialization/` | the `trm_forecast` package (`src/`), `tests/`, its `pyproject.toml` | yes |
| `03-serving/` | FastAPI API | yes |
| `04-application/` | Streamlit dashboard | yes |
| `05-deployment/` | AWS deployment | yes |
| root | `configs/base.yaml` (single source of parameters), `docs/`, `CLAUDE.md`, `README.md`, `.claude/`, workspace `pyproject.toml` and `uv.lock` | yes |

## Rules

- **Differences from Labsoft (adapted):**
  - 01 has no copy of `utils/`. Notebooks import `trm_forecast` from 02, installed in editable
    mode through the uv workspace.
  - There are no `2_N_` steps mirroring each notebook.
- **Paths:**
  - Paths in `configs/base.yaml` are relative to the repo root.
  - Code finds the root with `trm_forecast.paths.project_root()` and the config with
    `load_config()`.
  - Notebooks find the root by searching parents for `configs/base.yaml`.
  - Never use the working directory, never an absolute path.
- **Data and secrets:** nothing under `00-data/` is committed except `.gitkeep`; `.env`
  (`FRED_API_KEY`) is never read, printed or committed.
- **Install:** `uv sync --all-packages --all-extras` from the root.
- **Tests:** `cd 02-industrialization && uv run pytest`.
- **Lint:** `uv run ruff check . && uv run ruff format --check .` from the root.
- **Docs follow paths:** a change of path, command or output updates `README.md` and `CLAUDE.md`
  §4 in the same change.
- **Ask first:** creating, moving or renaming folders or notebooks needs approval.
