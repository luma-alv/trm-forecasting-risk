"""Lake keys, the run context and the evidence every step leaves (manifests, quality reports).

Every key is deterministic from the run id and the as-of date, so a retried step overwrites the
same objects instead of duplicating them (idempotency). Layout: ``05-deployment/README.md``.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from trm_forecast.paths import load_config, project_root
from trm_forecast.storage import Stores, read_json, stores_from_env, write_json

RUN_ID_VARIABLE = "TRM_RUN_ID"
AS_OF_VARIABLE = "TRM_AS_OF"
IMAGE_TAG_VARIABLE = "TRM_IMAGE_TAG"
ENVIRONMENT_VARIABLE = "TRM_ENVIRONMENT"


class QualityError(RuntimeError):
    """A validation step found a critical problem; the run must stop before publishing."""


@dataclass(frozen=True)
class RunContext:
    config: dict
    root: Path
    stores: Stores
    run_id: str
    as_of: date
    image_tag: str
    environment: str


def context_from_env() -> RunContext:
    """Run id, as-of date (Bogota) and stores from the environment the orchestrator sets.

    ``TRM_AS_OF`` is an ISO timestamp (the scheduled time); locally it defaults to now.
    """
    root = project_root()
    config = load_config(root)
    zone = timezone(timedelta(hours=config["serving"]["utc_offset_hours"]))
    now = datetime.now(timezone.utc)
    raw = os.environ.get(AS_OF_VARIABLE, "").strip()
    moment = datetime.fromisoformat(raw.replace("Z", "+00:00")) if raw else now
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=zone)
    return RunContext(
        config=config,
        root=root,
        stores=stores_from_env(config, root),
        run_id=os.environ.get(RUN_ID_VARIABLE, "").strip() or f"local-{now:%Y%m%dT%H%M%S}",
        as_of=moment.astimezone(zone).date(),
        image_tag=os.environ.get(IMAGE_TAG_VARIABLE, "local"),
        environment=os.environ.get(ENVIRONMENT_VARIABLE, "local"),
    )


# ---------------------------------------------------------------- keys
def raw_prefix(ctx: RunContext, source: str, dataset: str) -> str:
    return f"raw/{source}/{dataset}/ingestion_date={ctx.as_of}/run_id={ctx.run_id}/"


def curated_key(ctx: RunContext, table: str) -> str:
    return f"curated/{table}/as_of_date={ctx.as_of}/part.csv"


def features_key(ctx: RunContext, table: str) -> str:
    return f"features/{table}/version=v1/as_of_date={ctx.as_of}/part.csv"


def staging_key(ctx: RunContext) -> str:
    return f"predictions/staging/run_id={ctx.run_id}/daily_forecast.json"


def archive_key(model: str, origin: str) -> str:
    return f"predictions/archive/model={model}/forecast_date={origin}/daily_forecast.json"


def history_key(model: str, origin: str) -> str:
    return f"predictions/history/model={model}/forecast_date={origin}/part.csv"


def quality_key(ctx: RunContext, stage: str) -> str:
    return f"monitoring/quality/stage={stage}/date={ctx.as_of}/run_id={ctx.run_id}/report.json"


def forecast_eval_key(ctx: RunContext) -> str:
    return f"monitoring/forecast_eval/date={ctx.as_of}/part.csv"


def run_manifest_key(ctx: RunContext) -> str:
    return f"_control/runs/run_id={ctx.run_id}/manifest.json"


def watermark_name(source: str, dataset: str) -> str:
    return f"watermarks/{source}/{dataset}"


# ---------------------------------------------------------------- raw evidence
def write_raw(
    ctx: RunContext,
    source: str,
    dataset: str,
    payload: bytes,
    provenance: dict,
    watermark_to: str,
) -> dict:
    """Store a source payload as returned, with its manifest (business data vs run metadata).

    The watermark interval goes from the last published upper bound to ``watermark_to``; it is
    only recorded here and committed by ``publish`` after validation.
    """
    previous = ctx.stores.state.get(watermark_name(source, dataset))
    prefix = raw_prefix(ctx, source, dataset)
    ctx.stores.data.write_bytes(prefix + "data.json", payload, "application/json")
    manifest = {
        "_run_id": ctx.run_id,
        "_ingested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "_source_system": source,
        "_dataset": dataset,
        "_as_of": ctx.as_of.isoformat(),
        "_image_tag": ctx.image_tag,
        "_watermark_from": json.loads(previous)["upper"] if previous else None,
        "_watermark_to": watermark_to,
        "bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "provenance": provenance,
    }
    write_json(ctx.stores.data, prefix + "_manifest.json", manifest)
    return manifest


def raw_manifest(ctx: RunContext, source: str, dataset: str) -> dict | None:
    key = raw_prefix(ctx, source, dataset) + "_manifest.json"
    return read_json(ctx.stores.data, key) if ctx.stores.data.exists(key) else None


def raw_payload(ctx: RunContext, source: str, dataset: str) -> bytes:
    return ctx.stores.data.read_bytes(raw_prefix(ctx, source, dataset) + "data.json")


# ---------------------------------------------------------------- tables and reports
def write_csv(ctx: RunContext, key: str, frame: pd.DataFrame) -> None:
    ctx.stores.data.write_bytes(key, frame.to_csv(index=False).encode("utf-8"), "text/csv")


def read_csv(ctx: RunContext, key: str, **kwargs) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(ctx.stores.data.read_bytes(key)), **kwargs)


@dataclass
class QualityReport:
    """Checks of one stage; ``critical`` ones stop the run."""

    stage: str
    checks: list[dict] = field(default_factory=list)

    def add(self, name: str, passed: bool, detail: str, severity: str = "critical") -> None:
        self.checks.append(
            {"check": name, "status": "ok" if passed else severity, "detail": detail}
        )

    @property
    def failed(self) -> list[dict]:
        return [check for check in self.checks if check["status"] == "critical"]

    def save(self, ctx: RunContext) -> dict:
        report = {
            "stage": self.stage,
            "run_id": ctx.run_id,
            "as_of": ctx.as_of.isoformat(),
            "passed": not self.failed,
            "checks": self.checks,
        }
        write_json(ctx.stores.data, quality_key(ctx, self.stage), report)
        if self.failed:
            names = ", ".join(check["check"] for check in self.failed)
            raise QualityError(f"{self.stage} validation failed: {names}")
        return report


def put_metrics(ctx: RunContext, namespace: str, values: dict[str, float]) -> None:
    """CloudWatch metrics with the environment dimension; locally they only go to the manifest."""
    if not ctx.stores.remote:
        return
    import boto3

    boto3.client("cloudwatch").put_metric_data(
        Namespace=namespace,
        MetricData=[
            {
                "MetricName": name,
                "Dimensions": [{"Name": "Environment", "Value": ctx.environment}],
                "Value": float(value),
            }
            for name, value in values.items()
        ],
    )


# curated TRM table, read by the daily steps and by training
TRM_TABLE = "trm_business_day"


def champion_version(ctx: RunContext) -> str:
    """Model version the daily pipeline serves: the SSM pointer, or the default champion."""
    return ctx.stores.state.get("model/champion") or ctx.config["lake"]["default_model_version"]
