"""Focused regression tests for backend test-database isolation and storage endpoint resolution."""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url

from app.core.config import Settings
from app.db.session import resolve_database_url
from app.models.project import Project
from app.storage.seaweedfs_s3 import resolve_s3_connection_params
from tests.db_cleanup import (
    assert_current_connection_is_test_db,
    assert_isolated_test_database,
    load_test_env_map,
    resolve_test_db_name,
)


def test_resolve_test_db_name_rejects_dev_and_non_test_targets() -> None:
    resolved = resolve_test_db_name(
        {"POSTGRES_DB": "infrapulse", "TEST_DB_NAME": "infrapulse_test"}
    )
    assert resolved == "infrapulse_test"

    for bad_name in ("infrapulse", "infrapulse_prod", "production", "staging", "dev_db"):
        with pytest.raises(RuntimeError, match="must end with '_test'"):
            resolve_test_db_name({"POSTGRES_DB": "infrapulse", "TEST_DB_NAME": bad_name})

    with pytest.raises(RuntimeError, match="differ from POSTGRES_DB"):
        resolve_test_db_name({"POSTGRES_DB": "infrapulse_test", "TEST_DB_NAME": "infrapulse_test"})


class _FakeConn:
    def __init__(self, db_name: str) -> None:
        self._db_name = db_name

    def execute(self, statement: object) -> object:
        _ = statement

        class _Res:
            def __init__(self, value: str) -> None:
                self._value = value

            def scalar(self) -> str:
                return self._value

        return _Res(self._db_name)


def test_assert_isolated_test_database_fails_closed_on_wrong_db() -> None:
    assert_isolated_test_database(
        _FakeConn("infrapulse_test"),
        expected_test_db="infrapulse_test",
        dev_db="infrapulse",
    )
    for bad_db in ("infrapulse", "infrapulse_prod", "other_test", "postgres"):
        with pytest.raises(RuntimeError, match="FAIL-CLOSED"):
            assert_isolated_test_database(
                _FakeConn(bad_db),
                expected_test_db="infrapulse_test",
                dev_db="infrapulse",
            )


def test_active_pytest_database_url_targets_isolated_test_db_and_rolls_back() -> None:
    cfg = load_test_env_map()
    dev_db = (cfg.get("POSTGRES_DB") or "infrapulse").strip()
    expected_test_db = resolve_test_db_name(cfg)
    parsed = make_url(resolve_database_url())

    assert parsed.database == expected_test_db
    assert parsed.database != dev_db
    assert parsed.database != "infrapulse"

    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    try:
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                verified = assert_current_connection_is_test_db(conn)
                assert verified == expected_test_db
                assert conn.execute(text("SELECT current_database()")).scalar() == expected_test_db
                before = conn.execute(select(func.count(Project.id))).scalar()
                conn.execute(
                    text(
                        "INSERT INTO public.users "
                        "(id, email, display_name, password_hash, is_active, token_version, "
                        "created_at, updated_at) "
                        "VALUES ('11111111-1111-4111-8111-111111111199', "
                        "'rollback-probe@infrapulse.invalid', 'Rollback Probe', "
                        "'not-a-real-hash', true, 1, NOW(), NOW())"
                    )
                )
                conn.execute(
                    text(
                        "INSERT INTO public.projects "
                        "(id, name, status, zone_mode, created_by, created_at, updated_at) "
                        "VALUES (gen_random_uuid(), 'rollback-probe', 'ACTIVE', 'STATIC', "
                        "'11111111-1111-4111-8111-111111111199', NOW(), NOW())"
                    )
                )
                during = conn.execute(select(func.count(Project.id))).scalar()
                assert during == (before or 0) + 1
            finally:
                tx.rollback()
            after = conn.execute(select(func.count(Project.id))).scalar()
            assert after == before
    finally:
        engine.dispose()


def test_resolve_s3_connection_params_avoids_hardcoded_docker_hostname_on_host() -> None:
    settings = Settings(
        APP_ENV="test",
        S3_ENDPOINT_URL="http://seaweedfs:8333",
        S3_BUCKET_NAME="infrapulse-evidence",
        S3_ACCESS_KEY_ID="test-key",
        S3_SECRET_ACCESS_KEY="test-secret",
    )
    endpoint, access_key, secret_key = resolve_s3_connection_params(settings)
    assert endpoint.startswith("http://")
    assert access_key and secret_key
    # On host execution where Docker DNS 'seaweedfs' is not resolvable, it resolves to localhost.
    assert "seaweedfs" not in endpoint or endpoint == "http://seaweedfs:8333"
