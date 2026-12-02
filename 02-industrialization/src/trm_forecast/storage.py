"""Where the pipeline keeps data and state: a local folder or S3, behind one small interface.

Keys are lake paths such as ``raw/fred/DGS10/ingestion_date=2026-12-02/run_id=x/data.json``
(layout in ``05-deployment/README.md``). ``TRM_STORAGE=s3`` stores them in ``TRM_DATA_BUCKET``
(data) and ``TRM_ARTIFACTS_BUCKET`` (models), and keeps state (watermarks, champion pointer) in
SSM Parameter Store under ``TRM_SSM_PREFIX``. Anything else stores them under
``lake.local_data_root`` and ``lake.local_artifacts_root``, with state as JSON files, so
docker-compose and local runs need no AWS account.

Nothing is deleted here: a rerun overwrites the same deterministic key (S3 versioning keeps the
previous object).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

STORAGE_VARIABLE = "TRM_STORAGE"
DATA_BUCKET_VARIABLE = "TRM_DATA_BUCKET"
ARTIFACTS_BUCKET_VARIABLE = "TRM_ARTIFACTS_BUCKET"
SSM_PREFIX_VARIABLE = "TRM_SSM_PREFIX"
# local state lives next to the data, outside the lake zones
LOCAL_STATE_PREFIX = "_control/state"


class Storage(Protocol):
    def read_bytes(self, key: str) -> bytes: ...

    def write_bytes(self, key: str, data: bytes, content_type: str) -> None: ...

    def exists(self, key: str) -> bool: ...

    def list_keys(self, prefix: str) -> list[str]: ...

    def version_of(self, key: str) -> str | None: ...

    def uri(self, key: str) -> str: ...


class StateStore(Protocol):
    def get(self, name: str) -> str | None: ...

    def put(self, name: str, value: str) -> None: ...


@dataclass(frozen=True)
class LocalStorage:
    """Keys as files under ``root``; missing keys raise ``FileNotFoundError``."""

    root: Path

    def read_bytes(self, key: str) -> bytes:
        return (self.root / key).read_bytes()

    def write_bytes(self, key: str, data: bytes, content_type: str) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_bytes(data)
        # readers never see a half-written file
        os.replace(temporary, path)

    def exists(self, key: str) -> bool:
        return (self.root / key).is_file()

    def list_keys(self, prefix: str) -> list[str]:
        base = self.root / prefix
        if not base.exists():
            return []
        return sorted(
            path.relative_to(self.root).as_posix()
            for path in base.rglob("*")
            if path.is_file() and not path.name.endswith(".tmp")
        )

    def version_of(self, key: str) -> str | None:
        return None

    def uri(self, key: str) -> str:
        return (self.root / key).as_posix()


class S3Storage:
    """Keys as objects in one bucket; missing keys raise ``FileNotFoundError``."""

    def __init__(self, bucket: str, client: Any | None = None) -> None:
        if client is None:
            import boto3

            client = boto3.client("s3")
        self.bucket = bucket
        self.client = client

    def read_bytes(self, key: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except self.client.exceptions.NoSuchKey as exc:
            raise FileNotFoundError(self.uri(key)) from exc
        return response["Body"].read()

    def write_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def exists(self, key: str) -> bool:
        return self._head(key) is not None

    def list_keys(self, prefix: str) -> list[str]:
        paginator = self.client.get_paginator("list_objects_v2")
        keys = []
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            keys.extend(item["Key"] for item in page.get("Contents", []))
        return sorted(keys)

    def version_of(self, key: str) -> str | None:
        head = self._head(key)
        return None if head is None else head.get("VersionId")

    def etag(self, key: str) -> str:
        head = self._head(key)
        if head is None:
            raise FileNotFoundError(self.uri(key))
        return head["ETag"]

    def uri(self, key: str) -> str:
        return f"s3://{self.bucket}/{key}"

    def _head(self, key: str) -> dict | None:
        from botocore.exceptions import ClientError

        try:
            return self.client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
                return None
            raise


@dataclass(frozen=True)
class LocalState:
    """State values as small files under the data storage."""

    storage: LocalStorage

    def get(self, name: str) -> str | None:
        key = f"{LOCAL_STATE_PREFIX}/{name}"
        return self.storage.read_bytes(key).decode("utf-8") if self.storage.exists(key) else None

    def put(self, name: str, value: str) -> None:
        self.storage.write_bytes(
            f"{LOCAL_STATE_PREFIX}/{name}", value.encode("utf-8"), "text/plain"
        )


class SSMState:
    """State values as String parameters under ``prefix`` (for example ``/trm/dev``)."""

    def __init__(self, prefix: str, client: Any | None = None) -> None:
        if client is None:
            import boto3

            client = boto3.client("ssm")
        self.prefix = prefix.rstrip("/")
        self.client = client

    def get(self, name: str) -> str | None:
        try:
            response = self.client.get_parameter(Name=f"{self.prefix}/{name}")
        except self.client.exceptions.ParameterNotFound:
            return None
        return response["Parameter"]["Value"]

    def put(self, name: str, value: str) -> None:
        self.client.put_parameter(
            Name=f"{self.prefix}/{name}", Value=value, Type="String", Overwrite=True
        )


@dataclass(frozen=True)
class Stores:
    data: Storage
    artifacts: Storage
    state: StateStore
    remote: bool


def uses_s3() -> bool:
    return os.environ.get(STORAGE_VARIABLE, "local").strip().lower() == "s3"


def stores_from_env(config: dict, root: Path) -> Stores:
    """S3 + SSM when ``TRM_STORAGE=s3``, otherwise local folders from ``lake``."""
    if uses_s3():
        return Stores(
            data=S3Storage(required_env(DATA_BUCKET_VARIABLE)),
            artifacts=S3Storage(required_env(ARTIFACTS_BUCKET_VARIABLE)),
            state=SSMState(required_env(SSM_PREFIX_VARIABLE)),
            remote=True,
        )
    data = LocalStorage(root / config["lake"]["local_data_root"])
    return Stores(
        data=data,
        artifacts=LocalStorage(root / config["lake"]["local_artifacts_root"]),
        state=LocalState(data),
        remote=False,
    )


def read_json(storage: Storage, key: str) -> Any:
    return json.loads(storage.read_bytes(key).decode("utf-8"))


def write_json(storage: Storage, key: str, value: Any) -> None:
    storage.write_bytes(key, json.dumps(value).encode("utf-8"), "application/json")


def required_env(variable: str) -> str:
    """Value of a variable that ``TRM_STORAGE=s3`` needs; raises if it is missing."""
    value = os.environ.get(variable, "").strip()
    if not value:
        raise OSError(f"{variable} must be set when {STORAGE_VARIABLE}=s3")
    return value
