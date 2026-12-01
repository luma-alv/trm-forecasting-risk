---
name: trm-commits
description: Commit, branch and pull request rules of trm-forecasting-risk (conventional types, repo scopes, one concern per commit, tool output and renames alone, each commit passes ruff and pytest, PLAN.md not versioned). Use it before committing, planning the commits of a story, pushing, or writing a PR description in that repo.
---

# trm-forecasting-risk: commits, branches and pull requests

Adapted from `labsoft-gait`'s `gait-commits`. The source of truth is `CLAUDE.md` §5, at the repo
root; read it first.

- **Format:** `<type>(<scope>): <summary in English, imperative, lowercase, no final period>`,
  then a body with the why, wrapped at 72.
- **Types:** `feat`, `fix`, `refactor`, `style`, `chore`, `docs`.
- **Scopes:** `data`, `features`, `models`, `evaluation`, `business`, `analysis` (notebooks),
  `pipeline`, `app`, `infra`, `docs`.
- **One concern per commit:**
  - `ruff format` / `--fix` output goes alone in a `style` commit, with the command in the body.
  - Renames go alone in `refactor`, so git shows them as renames.
  - Each commit passes `ruff` and `pytest` on its own.
- **Before each commit:** `git status` shows only the files of the change: no `00-data/` content,
  no `.env`, no `mlruns/`, no `.bak`.
- **Plan:** outline a story's commits in `PLAN.md` (not versioned); there is no `/story` command.
- **Branches:** `feat/...`, `fix/...`, `refactor/...`.
- **Remote:** never push, merge or open a PR unless Santiago says so. Luisa shares the repo:
  warn before changes that move paths.
- **PRs:** Spanish description, with what changed, what was run (tests, notebooks, metrics with
  their split) and what is pending.
