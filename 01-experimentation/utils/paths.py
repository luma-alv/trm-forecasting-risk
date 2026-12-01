"""Locate the repository root and read the shared configuration.

The repository root is the first directory, from a starting directory upwards, that contains
``configs/base.yaml``. Every path written in that file (``00-data/...``) is relative to the root,
so commands work the same from the root, from ``02-industrialization`` or from a notebook folder.
"""

from __future__ import annotations

from pathlib import Path

CONFIG_RELATIVE_PATH = Path("configs") / "base.yaml"


def project_root(start: Path | str | None = None) -> Path:
    """Return the nearest directory at or above ``start`` that holds ``configs/base.yaml``."""
    here = Path(start).resolve() if start is not None else Path.cwd().resolve()
    for candidate in (here, *here.parents):
        if (candidate / CONFIG_RELATIVE_PATH).is_file():
            return candidate
    raise FileNotFoundError(f"no {CONFIG_RELATIVE_PATH.as_posix()} in {here} or its parents")


def load_config(root: Path | None = None) -> dict:
    """Read ``configs/base.yaml`` from the repository root."""
    import yaml

    base = root if root is not None else project_root()
    with open(base / CONFIG_RELATIVE_PATH, encoding="utf-8") as handle:
        return yaml.safe_load(handle)
