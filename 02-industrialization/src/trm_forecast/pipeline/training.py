"""Continuous training of the path model: snapshot -> train -> evaluate (with a promotion gate).

- ``snapshot`` freezes the newest curated TRM into a train part and a validation part (the last
  ``continuous_training.validation_business_days`` days) and records the S3 version it read.
- ``train`` chooses the EWMA decay on the train part only, by the QLIKE loss of the one-step
  variance forecast (each variance uses returns up to the day before).
- ``evaluate`` runs a walk-forward over the validation part: at every ``eval_origin_step``-th
  origin both the candidate and the champion simulate paths from the returns known at that
  origin, with the same random numbers. It writes the evaluation report with the decision.

The promotion rule is fixed before running (as in notebook 1_6): lower mean pinball over the
``eval_quantiles`` than the champion, and coverage of the 10-90 % band within
``coverage_tolerance`` of ``coverage_target``. The research test partition is not involved: in
production the most recent days are the validation window. Step Functions reads the decision
and moves the champion pointer; this module never does.
"""

from __future__ import annotations

import io

import numpy as np
import pandas as pd

from trm_forecast.models.registry import MODEL_NAME, load_model_spec, model_key, simulate_levels
from trm_forecast.pipeline.lake import TRM_TABLE, RunContext, champion_version, put_metrics
from trm_forecast.storage import read_json, write_json


def _snapshot_prefix(ctx: RunContext) -> str:
    return f"datasets/training/run_id={ctx.run_id}/"


def candidate_version(ctx: RunContext) -> str:
    return f"{MODEL_NAME}/{ctx.run_id}"


def _evaluation_key(ctx: RunContext) -> str:
    return f"registry/candidates/run_id={ctx.run_id}/evaluation.json"


def _read_artifact_csv(ctx: RunContext, key: str) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(ctx.stores.artifacts.read_bytes(key)), parse_dates=["date"])


def snapshot(ctx: RunContext) -> dict:
    """Train and validation parts of the newest curated TRM, with the object version read."""
    prefix = f"curated/{TRM_TABLE}/"
    keys = [k for k in ctx.stores.data.list_keys(prefix) if k.endswith(".csv")]
    if not keys:
        raise FileNotFoundError("no curated TRM to train on; run the daily pipeline first")
    source = max(keys)
    frame = pd.read_csv(io.BytesIO(ctx.stores.data.read_bytes(source)), parse_dates=["date"])
    days = ctx.config["continuous_training"]["validation_business_days"]
    validation_start = frame["date"].iloc[-days]
    parts = {
        "train": frame.loc[frame["date"] < validation_start],
        "validation": frame.loc[frame["date"] >= validation_start],
    }
    prefix = _snapshot_prefix(ctx)
    for name, part in parts.items():
        ctx.stores.artifacts.write_bytes(
            f"{prefix}{name}.csv", part.to_csv(index=False).encode("utf-8"), "text/csv"
        )
    manifest = {
        "run_id": ctx.run_id,
        "source_key": source,
        "source_version": ctx.stores.data.version_of(source),
        "validation_start": validation_start.date().isoformat(),
        "rows": {name: len(part) for name, part in parts.items()},
        "last_date": frame["date"].iloc[-1].date().isoformat(),
        "image_tag": ctx.image_tag,
    }
    write_json(ctx.stores.artifacts, f"{prefix}manifest.json", manifest)
    return manifest


def qlike(returns: np.ndarray, decay: float, warmup: int) -> float:
    """Mean QLIKE of the EWMA one-step variance forecast (lower is better)."""
    sigma2 = float(np.var(returns[:warmup], ddof=1))
    losses = []
    for index, value in enumerate(returns):
        if index >= warmup:
            losses.append(np.log(sigma2) + value**2 / sigma2)
        sigma2 = decay * sigma2 + (1 - decay) * value**2
    return float(np.mean(losses))


def train(ctx: RunContext) -> dict:
    """Choose the EWMA decay on the train part and register the candidate spec."""
    settings = ctx.config["continuous_training"]
    trajectories = ctx.config["trajectories"]
    part = _read_artifact_csv(ctx, f"{_snapshot_prefix(ctx)}train.csv")
    returns = np.diff(np.log(part["trm"].to_numpy(dtype=float)))
    losses = {
        f"{decay:g}": qlike(returns, decay, trajectories["warmup"])
        for decay in settings["ewma_decays"]
    }
    best = min(losses, key=losses.get)
    version = candidate_version(ctx)
    spec = {
        "model": MODEL_NAME,
        "version": version,
        "ewma_decay": float(best),
        "warmup": trajectories["warmup"],
        "martingale": trajectories["martingale"],
        "trained_on": f"{_snapshot_prefix(ctx)}train.csv",
        "train_rows": len(part),
        "selection": {"criterion": "qlike", "losses": losses, "configurations": len(losses)},
        "image_tag": ctx.image_tag,
    }
    write_json(ctx.stores.artifacts, model_key(version), spec)
    return {"version": version, "ewma_decay": spec["ewma_decay"], "losses": losses}


def _pinball(actual: np.ndarray, predicted: np.ndarray, level: float) -> float:
    error = actual - predicted
    return float(np.mean(np.maximum(level * error, (level - 1) * error)))


def _score(levels: np.ndarray, actual: np.ndarray, quantiles: list[float]) -> dict:
    predicted = {level: np.quantile(levels, level, axis=0) for level in quantiles}
    low, high = predicted[min(quantiles)], predicted[max(quantiles)]
    return {
        "pinball": float(np.mean([_pinball(actual, predicted[q], q) for q in quantiles])),
        "coverage": float(np.mean((actual >= low) & (actual <= high))),
        "mae_median": float(np.mean(np.abs(actual - predicted[0.5]))),
    }


def evaluate(ctx: RunContext) -> dict:
    """Walk-forward comparison on the validation part and the promotion decision."""
    settings = ctx.config["continuous_training"]
    prefix = _snapshot_prefix(ctx)
    frame = pd.concat(
        [
            _read_artifact_csv(ctx, f"{prefix}train.csv"),
            _read_artifact_csv(ctx, f"{prefix}validation.csv"),
        ],
        ignore_index=True,
    )
    trm = frame.set_index("date")["trm"]
    validation_start = len(frame) - len(_read_artifact_csv(ctx, f"{prefix}validation.csv"))
    horizon = max(ctx.config["evaluation"]["horizons"])
    seed = ctx.config["trajectories"]["seed"]
    quantiles = settings["eval_quantiles"]
    champion = champion_version(ctx)
    specs = {
        "candidate": load_model_spec(ctx.stores.artifacts, candidate_version(ctx), ctx.config),
        "champion": load_model_spec(ctx.stores.artifacts, champion, ctx.config),
    }
    rows = []
    # an origin needs its next `horizon` days observed to be scored
    for origin in range(validation_start, len(trm) - horizon, settings["eval_origin_step"]):
        history = trm.iloc[: origin + 1]
        actual = trm.iloc[origin + 1 : origin + 1 + horizon].to_numpy(dtype=float)
        row = {"persistence_mae": float(np.mean(np.abs(actual - history.iloc[-1])))}
        for name, spec in specs.items():
            levels = simulate_levels(history, spec, horizon, settings["eval_paths"], seed)
            row |= {f"{name}_{k}": v for k, v in _score(levels, actual, quantiles).items()}
        rows.append(row)
    scores = pd.DataFrame(rows).mean()
    metrics = {
        name: {k: float(scores[f"{name}_{k}"]) for k in ("pinball", "coverage", "mae_median")}
        for name in specs
    }
    candidate = metrics["candidate"]
    promote = bool(
        candidate["pinball"] < metrics["champion"]["pinball"]
        and abs(candidate["coverage"] - settings["coverage_target"])
        <= settings["coverage_tolerance"]
    )
    decision = {
        "promote": promote,
        "candidate_version": candidate_version(ctx),
        "champion_version": champion,
        "rule": (
            "candidate pinball < champion pinball and |coverage - target| <= tolerance "
            f"(target {settings['coverage_target']}, tolerance {settings['coverage_tolerance']})"
        ),
        "metrics": metrics,
        "persistence_mae": float(scores["persistence_mae"]),
        "origins": len(rows),
        "validation_start": frame["date"].iloc[validation_start].date().isoformat(),
        "configurations_tried": len(settings["ewma_decays"]),
        "image_tag": ctx.image_tag,
    }
    write_json(ctx.stores.artifacts, _evaluation_key(ctx), decision)
    put_metrics(
        ctx,
        "TRM/Training",
        {"CandidatePinball": candidate["pinball"], "CandidateCoverage": candidate["coverage"]},
    )
    return decision


def read_decision(ctx: RunContext) -> dict:
    return read_json(ctx.stores.artifacts, _evaluation_key(ctx))


STEPS = {"snapshot": snapshot, "train": train, "evaluate": evaluate}
