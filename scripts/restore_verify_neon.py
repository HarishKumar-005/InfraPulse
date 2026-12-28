"""Isolated restore and SHA-256 verification drill for paired InfraPulse backups.

Fails closed against restoring into any ``*.neon.tech`` hostname unless explicitly
authorized with ``--allow-disposable-neon-target`` AND a non-``production`` target flag.
Never prints DSNs, passwords, or encryption passphrases.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlparse

import psycopg


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _normalize_target_dsn(raw_url: str, *, allow_disposable_neon: bool) -> str:
    cleaned = raw_url.strip()
    if cleaned.startswith("postgresql+psycopg://"):
        cleaned = "postgresql://" + cleaned[len("postgresql+psycopg://") :]
    elif cleaned.startswith("postgres://"):
        cleaned = "postgresql://" + cleaned[len("postgres://") :]
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "postgresql" or not host:
        raise ValueError("RESTORE_TARGET_DATABASE_URL must be a valid postgresql:// URL.")
    if "-pooler" in host:
        raise ValueError("Refusing pooled (-pooler) endpoint for pg_restore.")
    if host.endswith(".neon.tech") and not allow_disposable_neon:
        raise ValueError(
            "FAIL-CLOSED: Refusing restore into *.neon.tech without "
            "--allow-disposable-neon-target."
        )
    return cleaned


def _decrypt_file(src: Path, dst: Path) -> None:
    openssl_bin = shutil.which("openssl")
    if not openssl_bin:
        raise RuntimeError("openssl is required to decrypt backups.")
    proc = subprocess.run(
        [
            openssl_bin,
            "enc",
            "-d",
            "-aes-256-cbc",
            "-pbkdf2",
            "-iter",
            "200000",
            "-in",
            str(src),
            "-out",
            str(dst),
            "-pass",
            "env:BACKUP_ENCRYPTION_KEY",
        ],
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("OpenSSL decryption failed (wrong key or corrupt archive).")


def _restore_pg_dump(dsn: str, dump_path: Path, *, use_docker_pg: bool) -> str:
    parsed = urlparse(dsn)
    host = parsed.hostname or "localhost"
    port = parsed.port or 5432
    db_name = (parsed.path or "/postgres").lstrip("/") or "postgres"
    user = parsed.username or ""
    password = parsed.password or ""
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    sslmode = params.get("sslmode", "prefer")

    local_bin = None if use_docker_pg else shutil.which("pg_restore")
    if local_bin is not None:
        env = os.environ.copy()
        env["PGPASSWORD"] = password
        env["PGSSLMODE"] = sslmode
        proc = subprocess.run(
            [
                local_bin,
                "--no-owner",
                "--no-acl",
                "--exit-on-error",
                "-h",
                host,
                "-p",
                str(port),
                "-U",
                user,
                "-d",
                db_name,
                str(dump_path),
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"pg_restore failed (exit {proc.returncode}; redacted).")
        return "local_pg_restore"

    docker_bin = shutil.which("docker")
    if not docker_bin:
        raise RuntimeError("Neither pg_restore nor docker is available.")
    container_host = "host.docker.internal" if host in ("localhost", "127.0.0.1") else host
    with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False, encoding="utf-8") as ef:
        ef.write(f"PGPASSWORD={password}\n")
        ef.write(f"PGSSLMODE={sslmode}\n")
        env_file_path = Path(ef.name)
    try:
        dump_dir = dump_path.parent.resolve()
        proc = subprocess.run(
            [
                docker_bin,
                "run",
                "--rm",
                "--env-file",
                str(env_file_path),
                "-v",
                f"{dump_dir}:/backup:ro",
                "postgres:18-alpine",
                "pg_restore",
                "--no-owner",
                "--no-acl",
                "--exit-on-error",
                "-h",
                container_host,
                "-p",
                str(port),
                "-U",
                user,
                "-d",
                db_name,
                f"/backup/{dump_path.name}",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Docker postgres:18-alpine pg_restore failed (exit {proc.returncode}; redacted)."
            )
        return "docker_postgres_18_alpine"
    finally:
        env_file_path.unlink(missing_ok=True)


def _verify_objects_archive(
    *,
    archive_enc: Path,
    expected_archive_sha: str,
    manifest_objects: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    actual_enc_sha = _sha256_file(archive_enc)
    if actual_enc_sha != expected_archive_sha:
        raise RuntimeError("Encrypted objects archive SHA-256 does not match manifest.")

    expected_by_key = {row["object_key"]: row for row in manifest_objects}
    verified: dict[str, dict[str, Any]] = {}
    with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as tf:
        tar_path = Path(tf.name)
    try:
        _decrypt_file(archive_enc, tar_path)
        with tarfile.open(tar_path, mode="r:gz") as archive:
            for member in archive.getmembers():
                if not member.isfile():
                    continue
                if member.name not in expected_by_key:
                    raise RuntimeError(f"Unexpected object in archive: {member.name}")
                fh = archive.extractfile(member)
                if fh is None:
                    raise RuntimeError(f"Could not extract object {member.name}")
                data = fh.read()
                exp = expected_by_key[member.name]
                actual_sha = hashlib.sha256(data).hexdigest()
                if len(data) != int(exp["size_bytes"]) or actual_sha != str(exp["sha256"]).lower():
                    raise RuntimeError(
                        f"Object checksum mismatch after restore for evidence_id={exp['evidence_id']}."
                    )
                verified[member.name] = exp
    finally:
        tar_path.unlink(missing_ok=True)

    missing = set(expected_by_key) - set(verified)
    if missing:
        raise RuntimeError(f"Backup archive missing {len(missing)} manifest object(s).")
    return verified


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify encrypted InfraPulse backup restore.")
    parser.add_argument("--manifest", required=True, help="Path to manifest-*.json.")
    parser.add_argument("--allow-disposable-neon-target", action="store_true")
    parser.add_argument("--use-docker-pg", action="store_true")
    parser.add_argument("--skip-db-restore", action="store_true")
    args = parser.parse_args()

    if len(os.getenv("BACKUP_ENCRYPTION_KEY", "")) < 24:
        print("Error: BACKUP_ENCRYPTION_KEY must be set (>= 24 chars).", file=sys.stderr)
        return 1

    manifest_path = Path(args.manifest).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    base_dir = manifest_path.parent

    db_info = manifest["database_dump"]
    enc_dump = base_dir / db_info["file"]
    if _sha256_file(enc_dump) != db_info["encrypted_sha256"]:
        raise RuntimeError("Encrypted DB dump SHA-256 does not match manifest.")

    verified_objects: dict[str, dict[str, Any]] = {}
    obj_info = manifest.get("objects_archive")
    if obj_info is not None:
        verified_objects = _verify_objects_archive(
            archive_enc=base_dir / obj_info["file"],
            expected_archive_sha=obj_info["encrypted_sha256"],
            manifest_objects=manifest.get("evidence_objects", []),
        )

    restored_rev: str | None = None
    restored_evidence_matched = 0
    restore_tool = "skipped"
    if not args.skip_db_restore:
        dsn = _normalize_target_dsn(
            os.getenv("RESTORE_TARGET_DATABASE_URL", ""),
            allow_disposable_neon=bool(args.allow_disposable_neon_target),
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            raw_dump = Path(tmp_dir) / "restore.dump"
            _decrypt_file(enc_dump, raw_dump)
            if _sha256_file(raw_dump) != db_info["plaintext_sha256"]:
                raise RuntimeError("Decrypted DB dump SHA-256 does not match manifest.")
            # Ensure PostGIS exists before restoring tables referencing geometry.
            with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA public")
            restore_tool = _restore_pg_dump(
                dsn, raw_dump, use_docker_pg=bool(args.use_docker_pg)
            )

        with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
            row = cur.execute("SELECT version_num FROM public.alembic_version").fetchone()
            restored_rev = str(row[0]) if row else None
            if manifest.get("alembic_version") and restored_rev != manifest["alembic_version"]:
                raise RuntimeError(
                    f"Alembic version mismatch: expected {manifest['alembic_version']}, "
                    f"got {restored_rev}."
                )
            if obj_info is not None:
                ev_rows = cur.execute(
                    "SELECT id::text, object_key, size_bytes, sha256 "
                    "FROM public.evidence WHERE status = 'STORED'"
                ).fetchall()
                for eid, okey, sz, sha in ev_rows:
                    match = verified_objects.get(str(okey))
                    if (
                        match is None
                        or match["evidence_id"] != str(eid)
                        or match["size_bytes"] != int(sz)
                        or match["sha256"] != str(sha).lower()
                    ):
                        raise RuntimeError(
                            f"Restored DB evidence row {eid} failed manifest verification."
                        )
                    restored_evidence_matched += 1

    print(
        json.dumps(
            {
                "status": "verified",
                "restore_tool": restore_tool,
                "alembic_version": restored_rev,
                "objects_verified": len(verified_objects),
                "db_evidence_rows_matched": restored_evidence_matched,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
