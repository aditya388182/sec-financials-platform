"""The data lake: S3 (moto locally, AWS in production) plus a local mirror.

Every object written goes to S3 and to `<local_data_dir>/<key>`, so DuckDB can read the
Parquet straight from disk. Keys follow SPEC section 3:
  raw/date=YYYY-MM-DD/CIK##########.json.gz              companyfacts, exact bytes, gzipped
  raw/date=YYYY-MM-DD/submissions/CIK##########.json.gz  submissions, exact bytes, gzipped
  parquet/<table>/date=YYYY-MM-DD/part-0.parquet
  manifests/date=YYYY-MM-DD/<name>.json                  hand-off between tasks
"""

from __future__ import annotations

import datetime as dt
import gzip
import json
import logging
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from secfin_pipeline.settings import Settings

log = logging.getLogger("secfin.storage")


def raw_companyfacts_key(run_date: dt.date, cik: int) -> str:
    return f"raw/date={run_date.isoformat()}/CIK{cik:010d}.json.gz"


def raw_submissions_key(run_date: dt.date, cik: int) -> str:
    return f"raw/date={run_date.isoformat()}/submissions/CIK{cik:010d}.json.gz"


def parquet_key(table: str, run_date: dt.date) -> str:
    return f"parquet/{table}/date={run_date.isoformat()}/part-0.parquet"


def manifest_key(run_date: dt.date, name: str) -> str:
    return f"manifests/date={run_date.isoformat()}/{name}.json"


def gzip_bytes(data: bytes) -> bytes:
    # mtime=0 makes the gzip output deterministic, so a rerun writes identical objects.
    return gzip.compress(data, compresslevel=6, mtime=0)


class Lake:
    def __init__(self, settings: Settings, s3_client: Any | None = None, use_s3: bool = True) -> None:
        self.bucket = settings.data_bucket
        self.local_root = settings.local_data_dir
        self.use_s3 = use_s3 and settings.lake_backend != "local"
        self._s3 = s3_client
        self._settings = settings

    @property
    def s3(self) -> Any:
        if self._s3 is None:
            self._s3 = boto3.client(
                "s3",
                endpoint_url=self._settings.s3_endpoint_url,
                region_name=self._settings.aws_region,
                config=Config(retries={"max_attempts": 5, "mode": "standard"}),
            )
        return self._s3

    def ensure_bucket(self) -> None:
        if not self.use_s3:
            return
        try:
            self.s3.head_bucket(Bucket=self.bucket)
        except ClientError:
            self.s3.create_bucket(Bucket=self.bucket)

    def local_path(self, key: str) -> Path:
        return self.local_root / key

    def put(self, key: str, data: bytes) -> None:
        path = self.local_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
        if self.use_s3:
            self.s3.put_object(Bucket=self.bucket, Key=key, Body=data)

    def get(self, key: str) -> bytes:
        path = self.local_path(key)
        if path.exists():
            return path.read_bytes()
        if not self.use_s3:
            raise FileNotFoundError(key)
        body = self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return body

    def exists(self, key: str) -> bool:
        if self.local_path(key).exists():
            return True
        if not self.use_s3:
            return False
        try:
            self.s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def list_keys(self, prefix: str) -> list[str]:
        if not self.use_s3:
            # An S3 prefix is a string prefix ("a/extract_" matches "a/extract_0000.json"), not a directory.
            base = self.local_root
            root = base / prefix.rpartition("/")[0]
            found = (p.relative_to(base).as_posix() for p in root.rglob("*")
                     if p.is_file() and not p.name.endswith(".tmp"))
            return sorted(k for k in found if k.startswith(prefix))
        keys: list[str] = []
        paginator = self.s3.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            keys.extend(o["Key"] for o in page.get("Contents", []))
        return sorted(keys)

    def sync_down(self, prefix: str) -> list[Path]:
        """Make sure every object under prefix exists in the local mirror (used on Fargate)."""
        paths = []
        for key in self.list_keys(prefix):
            path = self.local_path(key)
            if not path.exists():
                self.get(key)
            paths.append(path)
        return paths

    def delete(self, key: str) -> None:
        path = self.local_path(key)
        if path.exists():
            path.unlink()
        if self.use_s3:
            self.s3.delete_object(Bucket=self.bucket, Key=key)

    def put_json(self, key: str, obj: Any) -> None:
        self.put(key, json.dumps(obj, indent=2, sort_keys=True, default=str).encode())

    def get_json(self, key: str) -> Any:
        return json.loads(self.get(key))
