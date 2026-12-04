"""Reusable, non-secret infrastructure connectivity check for InfraPulse.

Reads configuration from environment variables / pydantic-settings and never
prints passwords, secret keys, tokens, or presigned URLs.

Usage (inside backend container):
    python scripts/verify_infra.py --mode full
    python scripts/verify_infra.py --mode pre-restart
    python scripts/verify_infra.py --mode post-restart
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import boto3
from botocore import UNSIGNED
from botocore.client import Config
from botocore.exceptions import ClientError
from sqlalchemy import create_engine, text

PROBE_KEY = "infrapulse-connectivity-check/day2-probe.txt"
PROBE_PAYLOAD = b"InfraPulse Day 2 connectivity and persistence probe payload\n"


def _resolve_settings() -> dict[str, Any]:
    """Load DB and S3 settings via app.core.config when importable, else os.environ."""
    try:
        from app.core.config import Settings
    except ImportError:
        repo_backend = Path.cwd() / "backend"
        if repo_backend.is_dir() and str(repo_backend) not in sys.path:
            sys.path.insert(0, str(repo_backend))
        try:
            from app.core.config import Settings  # type: ignore[no-redef]
        except ImportError:
            Settings = None  # type: ignore[assignment,misc]

    if Settings is not None:
        s = Settings()
        return {
            "database_url": s.DATABASE_URL,
            "s3_endpoint": s.S3_ENDPOINT_URL,
            "s3_region": s.S3_REGION,
            "s3_bucket": s.S3_BUCKET,
            "s3_access_key": s.S3_ACCESS_KEY_ID,
            "s3_secret_key": s.S3_SECRET_ACCESS_KEY,
        }

    return {
        "database_url": os.environ["DATABASE_URL"],
        "s3_endpoint": os.environ.get("S3_ENDPOINT_URL", "http://localhost:8333"),
        "s3_region": os.environ.get("S3_REGION", "us-east-1"),
        "s3_bucket": os.environ.get("S3_BUCKET", "infrapulse-evidence"),
        "s3_access_key": os.environ["S3_ACCESS_KEY_ID"],
        "s3_secret_key": os.environ["S3_SECRET_ACCESS_KEY"],
    }


def verify_postgres(database_url: str) -> None:
    """Verify PostgreSQL connectivity, PostGIS extension, and spatial smoke queries."""
    engine = create_engine(database_url, pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        select_1 = conn.execute(text("SELECT 1")).scalar_one()
        postgis_full = conn.execute(text("SELECT PostGIS_Full_Version()")).scalar_one()
        srid = conn.execute(
            text("SELECT ST_SRID(ST_GeomFromText('POINT(0 0)', 4326))")
        ).scalar_one()
        is_valid = conn.execute(
            text("SELECT ST_IsValid(ST_GeomFromText('POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))', 4326))")
        ).scalar_one()
        intersects = conn.execute(
            text(
                "SELECT ST_Intersects("
                "ST_GeomFromText('POLYGON((0 0, 2 0, 2 2, 0 2, 0 0))', 4326), "
                "ST_GeomFromText('POLYGON((2 1, 3 1, 3 2, 2 2, 2 1))', 4326)"
                ")"
            )
        ).scalar_one()
    engine.dispose()

    assert select_1 == 1
    assert srid == 4326
    assert is_valid is True
    assert intersects is True
    print(f"DB_OK: select_1={select_1} srid={srid} is_valid={is_valid} intersects={intersects}")
    print(f"POSTGIS_VERSION: {postgis_full}")


def _s3_clients(cfg: dict[str, Any]) -> tuple[Any, Any]:
    s3_auth = boto3.client(
        "s3",
        endpoint_url=cfg["s3_endpoint"],
        aws_access_key_id=cfg["s3_access_key"],
        aws_secret_access_key=cfg["s3_secret_key"],
        region_name=cfg["s3_region"],
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    s3_anon = boto3.client(
        "s3",
        endpoint_url=cfg["s3_endpoint"],
        region_name=cfg["s3_region"],
        config=Config(signature_version=UNSIGNED, s3={"addressing_style": "path"}),
    )
    return s3_auth, s3_anon


def verify_s3_pre_restart(cfg: dict[str, Any]) -> None:
    """Create/verify private bucket, deny anonymous access, and upload/verify SHA-256."""
    s3_auth, s3_anon = _s3_clients(cfg)
    bucket = cfg["s3_bucket"]

    try:
        s3_auth.head_bucket(Bucket=bucket)
        bucket_status = "exists"
    except ClientError:
        s3_auth.create_bucket(Bucket=bucket)
        bucket_status = "created"

    s3_auth.put_bucket_acl(Bucket=bucket, ACL="private")
    buckets = [b["Name"] for b in s3_auth.list_buckets().get("Buckets", [])]
    assert bucket in buckets
    print(f"S3_BUCKET_OK: bucket={bucket} status={bucket_status} listed=True")

    expected_sha = hashlib.sha256(PROBE_PAYLOAD).hexdigest()
    s3_auth.put_object(
        Bucket=bucket,
        Key=PROBE_KEY,
        Body=PROBE_PAYLOAD,
        ContentType="text/plain",
    )
    downloaded = s3_auth.get_object(Bucket=bucket, Key=PROBE_KEY)["Body"].read()
    assert downloaded == PROBE_PAYLOAD
    actual_sha = hashlib.sha256(downloaded).hexdigest()
    assert actual_sha == expected_sha
    print(f"S3_UPLOAD_DOWNLOAD_OK: key={PROBE_KEY} bytes={len(downloaded)} sha256={actual_sha}")

    for label, fn in [
        ("anon_list", lambda: s3_anon.list_objects_v2(Bucket=bucket)),
        ("anon_get", lambda: s3_anon.get_object(Bucket=bucket, Key=PROBE_KEY)),
        ("anon_put", lambda: s3_anon.put_object(Bucket=bucket, Key="unauth/test.txt", Body=b"x")),
    ]:
        try:
            fn()
        except ClientError as exc:
            http_status = exc.response["ResponseMetadata"]["HTTPStatusCode"]
            code = exc.response["Error"]["Code"]
            assert http_status in (401, 403), f"{label} returned unexpected HTTP {http_status}"
            print(f"S3_ANON_DENIED: {label} http={http_status} code={code}")
        else:
            raise AssertionError(f"Security failure: {label} succeeded anonymously")

    raw_url = f"{cfg['s3_endpoint'].rstrip('/')}/{bucket}/{PROBE_KEY}"
    try:
        with urllib.request.urlopen(raw_url, timeout=5.0) as resp:
            status_code = resp.status
    except urllib.error.HTTPError as exc:
        status_code = exc.code
    assert status_code in (401, 403), f"Expected 401/403, got {status_code}"
    print(f"S3_ANON_DENIED: raw_http_get status={status_code}")


def verify_s3_post_restart(cfg: dict[str, Any]) -> None:
    """Verify probe survived restart with matching SHA-256, then clean up probe object."""
    s3_auth, _ = _s3_clients(cfg)
    bucket = cfg["s3_bucket"]
    expected_sha = hashlib.sha256(PROBE_PAYLOAD).hexdigest()

    downloaded = s3_auth.get_object(Bucket=bucket, Key=PROBE_KEY)["Body"].read()
    assert downloaded == PROBE_PAYLOAD
    actual_sha = hashlib.sha256(downloaded).hexdigest()
    assert actual_sha == expected_sha
    print(f"S3_PERSISTENCE_OK: key={PROBE_KEY} sha256_match=True sha256={actual_sha}")

    s3_auth.delete_object(Bucket=bucket, Key=PROBE_KEY)
    s3_auth.head_bucket(Bucket=bucket)
    print(f"S3_CLEANUP_OK: temporary probe deleted; bucket={bucket} preserved")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify InfraPulse DB and S3 connectivity.")
    parser.add_argument(
        "--mode",
        choices=("full", "pre-restart", "post-restart"),
        default="full",
    )
    args = parser.parse_args()
    cfg = _resolve_settings()

    if args.mode in ("full", "pre-restart"):
        verify_postgres(cfg["database_url"])
        verify_s3_pre_restart(cfg)
    if args.mode in ("full", "post-restart"):
        verify_s3_post_restart(cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
