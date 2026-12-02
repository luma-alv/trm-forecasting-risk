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
| `01-experimentation/` | sandbox: package `utils/`, notebooks `1_1`…`1_5`, `reports/`, `mlruns/` (ignored) | only `utils` and third-party libraries | yes, except `mlruns/` |
| `02-industrialization/` | production package `trm_forecast` (ingestion, target, features at the origin, promoted model, `predict`, daily pipeline, `Dockerfile`) | only `trm_forecast` | yes |
| `03-serving/` | FastAPI | only `trm_forecast.predict` | yes |
| `04-application/` | Vue 3 + TS + Chart.js app, Labsoft's frontend rules without login | nothing from the project; calls 03 over HTTP (`/api/`) | yes, except `node_modules/` and `dist/` |
| `05-deployment/` | AWS deployment | — | yes |
| root | `configs/base.json` (single source of parameters), `docs/`, `CLAUDE.md`, `README.md`, `.claude/`, workspace `pyproject.toml` and `uv.lock` | — | yes |

## Rules

- **Independence:**
  - 01 never imports `trm_forecast`, and 02 and 03 never import `utils`.
  - Check with `grep -r "from utils" 02-industrialization 03-serving` and
    `grep -r trm_forecast 01-experimentation`; both must be empty.
- **Promotion:**
  - When notebook `1_5` chooses a model, copy its code from `01-experimentation/utils`
    into `02-industrialization/src/trm_forecast`, and make `pipeline.daily_run` and `predict` use it.
  - Promotion is one-way, 01 → 02, and the copies may diverge.
- **Paths:**
  - Paths in `configs/base.json` are relative to the repo root.
  - Both packages find the root with `paths.project_root()`, and notebooks search parents for
    `configs/base.json`.
  - Never use the working directory or an absolute path.
- **Data and secrets:**
  - Nothing under `00-data/` is committed except `.gitkeep`.
  - `.env` (`FRED_API_KEY`) is never read, printed or committed.
- **Install:** `uv sync --all-packages --all-extras` from the root.
- **Tests:** none for now (CLAUDE.md §3.2, 2026-12-01).
- **Lint:** `uv run ruff check .` from the root.
- **Docs follow paths:** a change of path, command or output updates `README.md` and `CLAUDE.md`
  §4 in the same change.
- **Ask first:** creating, moving or renaming folders or notebooks needs approval.
