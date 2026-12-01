---
name: trm-notebook-style
description: Notebook rules N1-N13 of trm-forecasting-risk (01-experimentation/notebooks): cell 0 with questions and artifact table, one config cell, logic in the package, end-to-end execution with outputs, comparison against the random walk with split/origins/horizons. Use it before creating or editing a notebook in that repo.
---

# trm-forecasting-risk: notebook style

Adapted from `labsoft-gait`'s `gait-notebook-style`. The source of truth is `CLAUDE.md` §3.3
(rules N1–N13) and §6 (rigor), at the repo root; read both first.

## Checklist (N1–N13)

- **N1:** name `1_N_<input>_<action>.ipynb`, one notebook per stage (`1_1_raw_data_profiling`, `1_2_raw_data_processing`, `1_3_dataset_statistical_models`, `1_4_dataset_deep_learning`, `1_5_predictions_comparison`).
- **N2:** cell 0 is markdown: title, the questions it answers, and a `| Artifact | Path |`
  table of inputs and outputs.
- **N3:** cell 1 is the only config cell: imports, then
  `project_root = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / 'configs/base.yaml').exists())`,
  `config`, seeds and thresholds.
- **N4:** read from `00-data/` with paths from the config.
- **N5:** write only what cell 0 declares, only to `00-data/processed/` or
  `01-experimentation/reports/`.
- **N6:** no reusable `def` in notebooks; logic goes into
  `01-experimentation/utils/` with its test (never import `trm_forecast` from a notebook).
- **N7:** one `## N. Title` cell per step, method and decision before the code; close with
  `## Limitations`.
- **N8:** cells of about 90 lines at most.
- **N9:** English.
- **N10:** run with `uv run jupyter nbconvert --to notebook --execute --inplace <nb>` and commit
  with outputs; don't commit re-runs that only change timestamps.
- **N11:** descriptive statistics on train; selection on validation; test once, frozen, and
  only after asking.
- **N12:** print the comparison when a result must match a reference.
- **N13:** every forecast or business result prints its comparison against the random walk on
  the same origins and horizons, and states split, origins and horizons.

Run the `notebook-style-reviewer` agent before committing notebook changes.
