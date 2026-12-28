"""Paired encrypted PostgreSQL 18 + Object Storage + SHA-256 manifest backup for InfraPulse.

Uses direct unpooled PostgreSQL connections (never ``-pooler``) and read-only evidence
export from private S3-compatible object storage. Never prints DSNs, passwords, keys,
or raw encryption secrets.

Required environment variables:
  - ``DATABASE_URL_UNPOOLED``: direct TLS PostgreSQL connection string for target branch.
  - ``BACKUP_ENCRYPTION_KEY``: passphrase (>= 24 chars) used by OpenSSL AES-256-CBC PBKDF2.
  - ``AWS_ENDPOINT_URL_S3``, ``AWS_REGION``, ``AWS_ACCESS_KEY_ID``,
    ``AWS_SECRET_ACCESS_KEY``, ``S3_BUCKET`` (prefer a read-only storage credential).

Optional environment / flags:
  - ``--output-dir``: destination directory outside source control (e.g. ``backups/run-1``).
  - ``--branch-label``: non-secret branch name recorded in the manifest (default ``production``).
  - ``--use-docker-pg``: force ``docker run --rm postgres:18-alpine`` for ``pg_dump``.
  - ``--skip-objects``: dump/encrypt DB only (only for schema-only drills).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import boto3
import psycopg
from botocore.config import Config


def _normalize_direct_dsn(raw_url: str) -> str:
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("DATABASE_URL_UNPOOLED must be set.")
    if cleaned.startswith("postgresql+psycopg://"):
        cleaned = "postgresql://" + cleaned[len("postgresql+psycopg://") :]
    elif cleaned.startswith("postgres://"):
        cleaned = "postgresql://" + cleaned[len("postgres://") :]
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "postgresql" or not host:
        raise ValueError("DATABASE_URL_UNPOOLED must be a valid postgresql:// URL.")
    if "-pooler" in host:
        raise ValueError("Refusing pooled (-pooler) endpoint for pg_dump; use direct URL.")
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    sslmode = params.get("sslmode", "").lower()
    if host not in ("localhost", "127.0.0.1") and sslmode in ("disable", "allow", "prefer"):
        raise ValueError(f"Insecure sslmode='{sslmode}' is not permitted for hosted backup.")
    if host not in ("localhost", "127.0.0.1") and not sslmode:
        params["sslmode"] = "require"
    return urlunparse(parsed._replace(query=urlencode(params)))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _encrypt_file(src: Path, dst: Path) -> None:
    openssl_bin = shutil.which("openssl")
    if not openssl_bin:
        raise RuntimeError("openssl is required for AES-256-CBC backup encryption.")
    env = os.environ.copy()
    result = subprocess.run(
        [
            openssl_bin,
            "enc",
            "-aes-256-cbc",
            "-pbkdf2",
            "-iter",
            "200000",
            "-salt",
            "-in",
            str(src),
            "-out",
            str(dst),
            "-pass",
            "env:BACKUP_ENCRYPTION_KEY",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("OpenSSL backup encryption failed (stderr suppressed for safety).")


def _run_pg_dump(dsn: str, raw_dump_path: Path, *, use_docker_pg: bool) -> str:
    parsed = urlparse(dsn)
    host = parsed.hostname or "localhost"
    port = parsed.port or 5432
    db_name = (parsed.path or "/neondb").lstrip("/") or "neondb"
    user = parsed.username or ""
    password = parsed.password or ""
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    sslmode = params.get("sslmode", "prefer")

    local_pg_dump = None if use_docker_pg else shutil.which("pg_dump")
    use_docker = use_docker_pg or local_pg_dump is None
    if not use_docker and local_pg_dump is not None:
        env = os.environ.copy()
        env["PGPASSWORD"] = password
        env["PGSSLMODE"] = sslmode
        with raw_dump_path.open("wb") as out_fh:
            proc = subprocess.run(
                [
                    local_pg_dump,
                    "-Fc",
                    "--no-owner",
                    "--no-acl",
                    "-h",
                    host,
                    "-p",
                    str(port),
                    "-U",
                    user,
                    "-d",
                    db_name,
                ],
                env=env,
                stdout=out_fh,
                stderr=subprocess.PIPE,
                check=False,
            )
        if proc.returncode != 0:
            raise RuntimeError(
                f"pg_dump failed with exit code {proc.returncode} (output redacted for safety)."
            )
        return "local_pg_dump"

    docker_bin = shutil.which("docker")
    if not docker_bin:
        raise RuntimeError("Neither pg_dump nor docker is available for PostgreSQL backup.")

    container_host = "host.docker.internal" if host in ("localhost", "127.0.0.1") else host
    with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False, encoding="utf-8") as ef:
        ef.write(f"PGPASSWORD={password}\n")
        ef.write(f"PGSSLMODE={sslmode}\n")
        env_file_path = Path(ef.name)
    try:
        out_dir = raw_dump_path.parent.resolve()
        proc = subprocess.run(
            [
                docker_bin,
                "run",
                "--rm",
                "--env-file",
                str(env_file_path),
                "-v",
                f"{out_dir}:/backup",
                "postgres:18-alpine",
                "pg_dump",
                "-Fc",
                "--no-owner",
                "--no-acl",
                "-h",
                container_host,
                "-p",
                str(port),
                "-U",
                user,
                "-d",
                db_name,
                "-f",
                f"/backup/{raw_dump_path.name}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Docker postgres:18-alpine pg_dump failed (exit {proc.returncode}; redacted)."
            )
        return "docker_postgres_18_alpine"
    finally:
        env_file_path.unlink(missing_ok=True)


def _fetch_db_metadata(dsn: str) -> tuple[str | None, list[dict[str, Any]]]:
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        alembic_exists = cur.execute(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_name = 'alembic_version'"
        ).fetchone()
        rev: str | None = None
        if alembic_exists:
            row = cur.execute("SELECT version_num FROM public.alembic_version").fetchone()
            rev = str(row[0]) if row and row[0] else None

        ev_exists = cur.execute(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_name = 'evidence'"
        ).fetchone()
        evidence_rows: list[dict[str, Any]] = []
        if ev_exists:
            rows = cur.execute(
                """
                SELECT id::text, object_key, size_bytes, sha256, content_type, status
                FROM public.evidence
                WHERE status = 'STORED'
                ORDER BY uploaded_at ASC, id ASC
                """
            ).fetchall()
            for r in rows:
                evidence_rows.append(
                    {
                        "evidence_id": str(r[0]),
                        "object_key": str(r[1]),
                        "size_bytes": int(r[2]),
                        "sha256": str(r[3]).lower(),
                        "content_type": str(r[4]),
                        "status": str(r[5]),
                    }
                )
    return rev, evidence_rows


def _build_encrypted_objects_archive(
    *,
    evidence_rows: list[dict[str, Any]],
    out_enc_path: Path,
) -> tuple[list[dict[str, Any]], int]:
    endpoint = os.getenv("AWS_ENDPOINT_URL_S3", "").strip()
    region = os.getenv("AWS_REGION", "").strip()
    access_key = os.getenv("AWS_ACCESS_KEY_ID", "").strip()
    secret_key = os.getenv("AWS_SECRET_ACCESS_KEY", "").strip()
    bucket = os.getenv("S3_BUCKET", "").strip()
    if not all((endpoint, region, access_key, secret_key, bucket)):
        raise ValueError(
            "AWS_ENDPOINT_URL_S3, AWS_REGION, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, "
            "and S3_BUCKET must be set to back up evidence objects."
        )

    s3 = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=Config(
            s3={"addressing_style": "path"},
            signature_version="s3v4",
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 2, "mode": "standard"},
        ),
    )

    verified_entries: list[dict[str, Any]] = []
    total_bytes = 0
    with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as tf:
        tar_path = Path(tf.name)
    try:
        with tarfile.open(tar_path, mode="w:gz") as archive:
            for item in evidence_rows:
                obj_key = item["object_key"]
                resp = s3.get_object(Bucket=bucket, Key=obj_key)
                body = resp["Body"]
                try:
                    data = body.read()
                finally:
                    body.close()

                actual_size = len(data)
                actual_sha = hashlib.sha256(data).hexdigest()
                if actual_size != item["size_bytes"] or actual_sha != item["sha256"]:
                    raise RuntimeError(
                        f"Integrity mismatch while backing up evidence_id={item['evidence_id']}."
                    )
                tar_info = tarfile.TarInfo(name=obj_key)
                tar_info.size = actual_size
                tar_info.mode = 0o600
                archive.addfile(tar_info, io.BytesIO(data))
                total_bytes += actual_size
                verified_entries.append(
                    {
                        "evidence_id": item["evidence_id"],
                        "object_key": obj_key,
                        "size_bytes": actual_size,
                        "sha256": actual_sha,
                        "content_type": item["content_type"],
                    }
                )
        _encrypt_file(tar_path, out_enc_path)
    finally:
        tar_path.unlink(missing_ok=True)
    return verified_entries, total_bytes


def main() -> int:
    parser = argparse.ArgumentParser(description="Create paired encrypted InfraPulse backup.")
    parser.add_argument("--output-dir", required=True, help="Backup directory path.")
    parser.add_argument("--branch-label", default="production", help="Non-secret branch label.")
    parser.add_argument("--use-docker-pg", action="store_true")
    parser.add_argument("--skip-objects", action="store_true")
    args = parser.parse_args()

    enc_key = os.getenv("BACKUP_ENCRYPTION_KEY", "")
    if len(enc_key) < 24:
        print(
            "Error: BACKUP_ENCRYPTION_KEY must be set with at least 24 characters.",
            file=sys.stderr,
        )
        return 1

    dsn = _normalize_direct_dsn(os.getenv("DATABASE_URL_UNPOOLED", ""))
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")

    alembic_rev, evidence_rows = _fetch_db_metadata(dsn)

    raw_dump_path = out_dir / f"infrapulse-{timestamp}.dump"
    enc_dump_path = out_dir / f"infrapulse-{timestamp}.dump.enc"
    try:
        dump_tool = _run_pg_dump(dsn, raw_dump_path, use_docker_pg=bool(args.use_docker_pg))
        raw_dump_sha256 = _sha256_file(raw_dump_path)
        raw_dump_bytes = raw_dump_path.stat().st_size
        _encrypt_file(raw_dump_path, enc_dump_path)
    finally:
        raw_dump_path.unlink(missing_ok=True)

    enc_dump_sha256 = _sha256_file(enc_dump_path)
    objects_archive_info: dict[str, Any] | None = None
    verified_objects: list[dict[str, Any]] = []
    total_obj_bytes = 0

    if not args.skip_objects:
        enc_obj_path = out_dir / f"infrapulse-objects-{timestamp}.tar.gz.enc"
        verified_objects, total_obj_bytes = _build_encrypted_objects_archive(
            evidence_rows=evidence_rows,
            out_enc_path=enc_obj_path,
        )
        objects_archive_info = {
            "file": enc_obj_path.name,
            "encrypted_size_bytes": enc_obj_path.stat().st_size,
            "encrypted_sha256": _sha256_file(enc_obj_path),
            "object_count": len(verified_objects),
            "total_plaintext_bytes": total_obj_bytes,
        }

    manifest = {
        "schema_version": 1,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "branch_label": args.branch_label,
        "alembic_version": alembic_rev,
        "encryption": "aes-256-cbc-pbkdf2-iter-200000",
        "database_dump": {
            "file": enc_dump_path.name,
            "dump_tool": dump_tool,
            "plaintext_size_bytes": raw_dump_bytes,
            "plaintext_sha256": raw_dump_sha256,
            "encrypted_size_bytes": enc_dump_path.stat().st_size,
            "encrypted_sha256": enc_dump_sha256,
        },
        "objects_archive": objects_archive_info,
        "evidence_objects": verified_objects,
    }
    manifest_path = out_dir / f"manifest-{timestamp}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "ok",
                "manifest": manifest_path.name,
                "alembic_version": alembic_rev,
                "db_encrypted_bytes": enc_dump_path.stat().st_size,
                "objects_backed_up": len(verified_objects),
                "objects_plaintext_bytes": total_obj_bytes,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
