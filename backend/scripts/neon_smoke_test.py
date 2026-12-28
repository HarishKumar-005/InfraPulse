"""Opt-in live Neon integration smoke test (DB pooler + advisory locks + PostGIS + S3).

Lives strictly under ``backend/scripts/`` so default ``pytest`` never invokes it.
Refuses to run unless ``--confirm-host`` matches the target PostgreSQL hostname and
either ``--disposable-branch`` or ``--allow-production-smoke`` is explicitly provided.
Never prints DSNs, passwords, keys, or tokens.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import psycopg
from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.storage.s3_compatible_storage import (
    S3CompatibleStorageClient,
    StorageObjectNotFoundError,
)


def _check_db_invariants(pooled_url: str, expected_head: str) -> dict[str, object]:
    engine = create_engine(
        pooled_url,
        pool_pre_ping=True,
        pool_size=4,
        max_overflow=2,
        pool_recycle=300,
        future=True,
    )
    try:
        with engine.connect() as conn:
            role_name = conn.execute(text("SELECT current_user")).scalar_one()
            pg_ver = conn.execute(text("SELECT current_setting('server_version')")).scalar_one()
            postgis_ver = conn.execute(
                text("SELECT extversion FROM pg_extension WHERE extname = 'postgis'")
            ).scalar_one()
            alembic_rev = conn.execute(
                text("SELECT version_num FROM public.alembic_version")
            ).scalar_one()

            # Spatial function smoke checks (SRID 4326, boundary contact, DWithin, Distance, Area)
            srid = conn.execute(
                text("SELECT ST_SRID(ST_GeomFromText('POINT(80.2707 13.0827)', 4326))")
            ).scalar_one()
            intersects = conn.execute(
                text(
                    "SELECT ST_Intersects("
                    "ST_GeomFromText("
                    "'POLYGON((80.24 13.06, 80.25 13.06, 80.25 13.07, 80.24 13.07, 80.24 13.06))', "
                    "4326), "
                    "ST_GeomFromText("
                    "'POLYGON((80.25 13.06, 80.26 13.06, 80.26 13.07, 80.25 13.07, 80.25 13.06))', "
                    "4326))"
                )
            ).scalar_one()
            dwithin = conn.execute(
                text(
                    "SELECT ST_DWithin("
                    "ST_GeomFromText('POINT(80.24 13.06)', 4326)::geography, "
                    "ST_GeomFromText('POINT(80.2401 13.06)', 4326)::geography, 50)"
                )
            ).scalar_one()
            distance_m = float(
                conn.execute(
                    text(
                        "SELECT ST_Distance("
                        "ST_GeomFromText('POINT(80.24 13.06)', 4326)::geography, "
                        "ST_GeomFromText('POINT(80.241 13.06)', 4326)::geography)"
                    )
                ).scalar_one()
            )
            area_m2 = float(
                conn.execute(
                    text(
                        "SELECT ST_Area("
                        "ST_GeomFromText("
                        "'POLYGON((80.24 13.06, 80.241 13.06, "
                        "80.241 13.061, 80.24 13.061, 80.24 13.06))', "
                        "4326)::geography)"
                    )
                ).scalar_one()
            )

            # GiST indexes check
            gist_count = int(
                conn.execute(
                    text(
                        "SELECT count(*) FROM pg_indexes "
                        "WHERE schemaname = 'public' AND indexdef ILIKE '%USING gist%'"
                    )
                ).scalar_one()
            )

            # ENABLE ALWAYS trigger check
            trig_rows = conn.execute(
                text(
                    """
                    SELECT c.relname, t.tgname, t.tgenabled::text
                    FROM pg_trigger t
                    JOIN pg_class c ON c.oid = t.tgrelid
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = 'public'
                      AND NOT t.tgisinternal
                      AND t.tgname IN (
                          'trg_audit_events_immutable',
                          'trg_audit_events_no_truncate',
                          'trg_static_zones_immutable_boundary',
                          'trg_payment_auth_events_immutable',
                          'trg_payment_auth_events_no_truncate',
                          'trg_payment_exec_events_immutable',
                          'trg_payment_exec_events_no_truncate'
                      )
                    ORDER BY c.relname, t.tgname
                    """
                )
            ).fetchall()

            # Least-privilege & neon_auth isolation checks
            neon_auth_usage = conn.execute(
                text(
                    "SELECT CASE WHEN EXISTS ("
                    "  SELECT 1 FROM information_schema.schemata WHERE schema_name = 'neon_auth'"
                    ") THEN has_schema_privilege(current_user, 'neon_auth', 'USAGE') ELSE false END"
                )
            ).scalar_one()
            audit_mut = conn.execute(
                text(
                    "SELECT has_table_privilege(current_user, 'public.audit_events', 'UPDATE') "
                    "OR has_table_privilege(current_user, 'public.audit_events', 'DELETE') "
                    "OR has_table_privilege(current_user, 'public.audit_events', 'TRUNCATE')"
                )
            ).scalar_one()
            capture_del = conn.execute(
                text(
                    "SELECT has_table_privilege(current_user, 'public.capture_sessions', 'DELETE')"
                )
            ).scalar_one()
            tbl_count = int(
                conn.execute(
                    text(
                        "SELECT count(*) FROM information_schema.tables "
                        "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' "
                        "AND table_name NOT IN ('spatial_ref_sys')"
                    )
                ).scalar_one()
            )

        assert role_name == "infrapulse_runtime", f"Unexpected runtime role: {role_name}"
        assert alembic_rev == expected_head, f"Expected {expected_head}, got {alembic_rev}"
        assert srid == 4326 and intersects is True and dwithin is True
        assert distance_m > 0 and area_m2 > 0
        assert gist_count >= 4, f"Expected >= 4 GiST indexes, got {gist_count}"
        assert len(trig_rows) == 7, f"Expected 7 ENABLE ALWAYS triggers, got {len(trig_rows)}"
        assert all(row[2] == "A" for row in trig_rows), f"Non-ALWAYS trigger found: {trig_rows}"
        assert neon_auth_usage is False, "Runtime role must not have USAGE on neon_auth"
        assert audit_mut is False, "Runtime role must not mutate audit_events"
        assert capture_del is False, "Runtime role must not DELETE from capture_sessions"

        # Verify transaction-scoped advisory lock mutual exclusion through PgBouncer pooler
        dsn = pooled_url.replace("postgresql+psycopg://", "postgresql://")
        events: list[tuple[str, float]] = []
        holder_locked = threading.Event()
        lock_ns, lock_key = 2001, 424242

        def worker(name: str, hold_s: float) -> None:
            with psycopg.connect(dsn, autocommit=False) as c:
                if name == "waiter":
                    holder_locked.wait(timeout=5.0)
                c.execute("SELECT pg_advisory_xact_lock(%s, %s)", (lock_ns, lock_key))
                events.append((f"{name}_acquired", time.monotonic()))
                if name == "holder":
                    holder_locked.set()
                    time.sleep(hold_s)
                events.append((f"{name}_releasing", time.monotonic()))
                c.commit()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(worker, "holder", 0.35)
            f2 = pool.submit(worker, "waiter", 0.0)
            f1.result()
            f2.result()

        times = dict(events)
        lock_wait_s = times["waiter_acquired"] - times["holder_acquired"]
        assert lock_wait_s >= 0.25, (
            f"Advisory lock failed to serialize through pooler (delta={lock_wait_s:.3f}s)"
        )

        return {
            "role": role_name,
            "postgres_version": pg_ver,
            "postgis_version": postgis_ver,
            "alembic_version": alembic_rev,
            "public_table_count": tbl_count,
            "gist_index_count": gist_count,
            "enable_always_triggers": len(trig_rows),
            "distance_m": round(distance_m, 2),
            "area_m2": round(area_m2, 2),
            "pooler_advisory_lock_wait_s": round(lock_wait_s, 3),
            "neon_auth_runtime_access": False,
        }
    finally:
        engine.dispose()


def _check_storage_roundtrip(settings: Settings) -> dict[str, object]:
    storage = S3CompatibleStorageClient(settings)
    storage.ensure_bucket_exists(allow_create=False)

    probe_key = f"infrapulse-smoke/{uuid.uuid4()}.bin"
    payload = b"\xff\xd8\xff\xe0InfraPulse-Neon-S3-Smoke-" + uuid.uuid4().bytes
    expected_sha = hashlib.sha256(payload).hexdigest()

    try:
        storage.put_object(
            object_key=probe_key,
            data=payload,
            content_type="application/octet-stream",
        )
        head_len = storage.head_object(object_key=probe_key)
        assert head_len == len(payload), f"ContentLength mismatch: {head_len} != {len(payload)}"
        fetched = storage.get_object(object_key=probe_key)
        assert fetched == payload, "Downloaded bytes do not match uploaded bytes"
        actual_sha = hashlib.sha256(fetched).hexdigest()
        assert actual_sha == expected_sha

        raw_url = f"{settings.AWS_ENDPOINT_URL_S3.rstrip('/')}/{settings.S3_BUCKET}/{probe_key}"
        anon_status = 0
        for _attempt in range(3):
            try:
                with urllib.request.urlopen(raw_url, timeout=10.0) as resp:
                    anon_status = resp.status
                break
            except urllib.error.HTTPError as exc:
                anon_status = exc.code
                break
            except urllib.error.URLError:
                if _attempt == 2:
                    raise
                time.sleep(0.5)
        assert anon_status in (401, 403), f"Expected anonymous 401/403, got {anon_status}"
    finally:
        storage.delete_object(object_key=probe_key)

    post_delete_missing = False
    try:
        storage.head_object(object_key=probe_key)
    except StorageObjectNotFoundError:
        post_delete_missing = True

    return {
        "bucket_access": "private",
        "anon_http_status": anon_status,
        "byte_roundtrip_ok": True,
        "sha256_match": True,
        "content_length": head_len,
        "post_delete_not_found": post_delete_missing,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Opt-in live Neon smoke verification.")
    parser.add_argument("--confirm-host", required=True)
    parser.add_argument("--expected-head", default="b6fc47a92061")
    parser.add_argument("--disposable-branch", action="store_true")
    parser.add_argument("--allow-production-smoke", action="store_true")
    parser.add_argument("--skip-storage", action="store_true")
    args = parser.parse_args()

    if not args.disposable_branch and not args.allow_production_smoke:
        raise RuntimeError(
            "Pass --disposable-branch or --allow-production-smoke explicitly."
        )

    settings = Settings(
        _env_file=None,
        APP_ENV="staging" if args.disposable_branch else "production",
        JWT_SECRET_KEY=os.getenv("JWT_SECRET_KEY", "x" * 40),
        DB_PROVIDER="neon",
        DATABASE_URL=os.environ["DATABASE_URL"],
        STORAGE_PROVIDER="local_s3" if args.skip_storage else "neon_s3",
        S3_BUCKET=os.getenv("S3_BUCKET", "uploads"),
        AWS_ENDPOINT_URL_S3=os.getenv("AWS_ENDPOINT_URL_S3", ""),
        AWS_REGION=os.getenv("AWS_REGION", "ap-southeast-1"),
        AWS_ACCESS_KEY_ID=os.getenv("AWS_ACCESS_KEY_ID"),
        AWS_SECRET_ACCESS_KEY=os.getenv("AWS_SECRET_ACCESS_KEY"),
        S3_REQUEST_CHECKSUM_CALCULATION=os.getenv("S3_REQUEST_CHECKSUM_CALCULATION") or None,
        S3_RESPONSE_CHECKSUM_VALIDATION=os.getenv("S3_RESPONSE_CHECKSUM_VALIDATION") or None,
    )
    actual_host = (urlparse(settings.DATABASE_URL).hostname or "").lower()
    if actual_host != args.confirm_host.strip().lower():
        raise RuntimeError(
            f"CONFIRMATION MISMATCH: expected host '{args.confirm_host}', got '{actual_host}'."
        )

    result: dict[str, object] = {
        "db": _check_db_invariants(settings.DATABASE_URL, args.expected_head),
    }
    if not args.skip_storage:
        result["storage"] = _check_storage_roundtrip(settings)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
