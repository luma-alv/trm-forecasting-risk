"""Model registry: versioned path-model specs in the artifacts store and how to simulate them.

A version is ``<model_name>/<tag>`` (for example ``paths_ewma/v1``). Its spec lives at
``models/model_name=<name>/version=<tag>/model.json`` and is never rewritten; the champion is
only a pointer (state ``model/champion``), so promotion and rollback move the pointer. The
default version (``lake.default_model_version``) is the model chosen in notebooks 1_3 and 1_5;
until a training run writes it, its spec comes from ``trajectories`` in the configuration.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from trm_forecast.models.trajectories import VarianceRecursion, filtered_paths
from trm_forecast.storage import Storage, read_json

MODEL_NAME = "paths_ewma"


def model_key(version: str) -> str:
    name, tag = version.split("/", 1)
    return f"models/model_name={name}/version={tag}/model.json"


def default_spec(config: dict, version: str) -> dict:
    settings = config["trajectories"]
    return {
        "model": MODEL_NAME,
        "version": version,
        "ewma_decay": settings["ewma_decay"],
        "warmup": settings["warmup"],
        "martingale": settings["martingale"],
        "source": "configs/base.json trajectories",
    }


def load_model_spec(artifacts: Storage, version: str, config: dict) -> dict:
    """The spec of ``version``; the default version falls back to the configuration."""
    try:
        return read_json(artifacts, model_key(version))
    except FileNotFoundError:
        if version == config["lake"]["default_model_version"]:
            return default_spec(config, version)
        raise


def simulate_levels(
    trm: pd.Series, spec: dict, horizon: int, n_paths: int, seed: int
) -> np.ndarray:
    """Array (n_paths, horizon) of TRM levels after the last date of ``trm`` under ``spec``.

    One seed per origin (``[seed, origin ordinal]``), as in the walk-forward evaluation of 1_3,
    so the same origin and spec always give the same paths.
    """
    if spec["model"] != MODEL_NAME:
        raise ValueError(f"unknown path model {spec['model']}")
    returns = np.diff(np.log(trm.to_numpy(dtype=float)))
    rng = np.random.default_rng([seed, trm.index[-1].toordinal()])
    paths = filtered_paths(
        returns,
        VarianceRecursion.ewma(spec["ewma_decay"]),
        spec["warmup"],
        horizon,
        n_paths,
        rng,
        spec["martingale"],
    )
    return float(trm.iloc[-1]) * np.exp(paths)
