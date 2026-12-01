---
name: trm-project-structure
description: Zones, independence rules, what is versioned and where every file goes in trm-forecasting-risk (00-data, 01-experimentation sandbox, 02-industrialization production, 03-serving, 04-application, 05-deployment). Use it before creating, moving or renaming a file or folder, deciding where code or an output goes, promoting a model, or committing in that repo.
---

# trm-forecasting-risk: project structure

Adapted from `labsoft-gait`'s `gait-project-structure`. The source of truth is `CLAUDE.md` §4 at
the repo root; read it first. If this skill and `CLAUDE.md` disagree, `CLAUDE.md` wins.

## Zones

| Zone | Holds | Imports | Versioned |
|---|---|---|---|
| `00-data/` | `raw/`, `interim/`, `processed/` (the model dataset), `models/` | — | only `.gitkeep` |
| `01-experimentation/` | sandbox: package `utils/`, `tests/`, notebooks `1_1`…`1_5`, `reports/`, `mlruns/` (ignored) | only `utils` and third-party libraries | yes, except `mlruns/` |
| `02-industrialization/` | production package `trm_forecast` (ingestion, target, features at the origin, promoted model, `predict.forecast`, daily pipeline), `tests/` | only `trm_forecast` | yes |
| `03-serving/` | FastAPI, `tests/` | only `trm_forecast.predict` | yes |
| `04-application/` | Streamlit | nothing from the project; calls 03 over HTTP (`TRM_API_URL`) | yes |
| `05-deployment/` | AWS deployment | — | yes |
| root | `configs/base.yaml` (single source of parameters), `docs/`, `CLAUDE.md`, `README.md`, `.claude/`, workspace `pyproject.toml` and `uv.lock` | — | yes |

## Rules

- **Independence:**
  - 01 never imports `trm_forecast`, and 02 and 03 never import `utils`.
  - Check with `grep -r "from utils" 02-industrialization 03-serving` and
    `grep -r trm_forecast 01-experimentation`; both must be empty.
- **Promotion:**
  - When notebook `1_5` chooses a model, copy its code and tests from `01-experimentation/utils`
    into `02-industrialization/src/trm_forecast`, and make `predict.forecast` call it.
  - Promotion is one-way, 01 → 02, and the copies may diverge.
- **Paths:**
  - Paths in `configs/base.yaml` are relative to the repo root.
  - Both packages find the root with `paths.project_root()`, and notebooks search parents for
    `configs/base.yaml`.
  - Never use the working directory or an absolute path.
- **Data and secrets:**
  - Nothing under `00-data/` is committed except `.gitkeep`.
  - `.env` (`FRED_API_KEY`) is never read, printed or committed.
- **Install:** `uv sync --all-packages --all-extras` from the root.
- **Tests:** `uv run pytest` inside each of 01, 02 and 03.
- **Lint:** `uv run ruff check .` from the root.
- **Docs follow paths:** a change of path, command or output updates `README.md` and `CLAUDE.md`
  §4 in the same change.
- **Ask first:** creating, moving or renaming folders or notebooks needs approval.
