"""Unit tests for explicit DB/storage provider config, error taxonomy, redaction, and /readyz."""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.logging import redact_sensitive_text
from app.db.session import is_database_quota_error
from app.main import create_app
from app.storage.s3_compatible_storage import (
    S3CompatibleStorageClient,
    StorageAuthError,
    StorageBucketMissingError,
    StorageObjectNotFoundError,
    StorageQuotaExceededError,
    StorageThrottledError,
    resolve_s3_connection_params,
    resolve_s3_region,
)
from tests.conftest import assert_not_neon_endpoint


def _client_error(status_code: int, code: str) -> ClientError:
    return ClientError(
        error_response={
            "Error": {"Code": code, "Message": "provider error"},
            "ResponseMetadata": {"HTTPStatusCode": status_code},
        },
        operation_name="TestOp",
    )


def test_db_provider_neon_requires_pooled_tls_non_owner_in_production() -> None:
    valid = Settings(
        _env_file=None,
        APP_ENV="production",
        JWT_SECRET_KEY="x" * 40,
        DB_PROVIDER="neon",
        DATABASE_URL="postgresql://infrapulse_runtime:pw123@ep-demo-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require",
        DATABASE_URL_UNPOOLED="postgresql://infrapulse_migrator:pw123@ep-demo.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
    )
    assert valid.DATABASE_URL.startswith("postgresql+psycopg://infrapulse_runtime:")
    assert "-pooler" in valid.DATABASE_URL
    assert "-pooler" not in valid.DATABASE_URL_UNPOOLED

    # Auto-adds sslmode=require when omitted
    auto_tls = Settings(
        _env_file=None,
        APP_ENV="staging",
        JWT_SECRET_KEY="x" * 40,
        DB_PROVIDER="neon",
        DATABASE_URL="postgresql://infrapulse_runtime:pw123@ep-demo-pooler.ap-southeast-1.aws.neon.tech/neondb",
    )
    assert "sslmode=require" in auto_tls.DATABASE_URL

    # Rejects direct URL in production runtime
    with pytest.raises(ValueError, match="-pooler"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET_KEY="x" * 40,
            DB_PROVIDER="neon",
            DATABASE_URL="postgresql://infrapulse_runtime:pw123@ep-demo.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
        )

    # Rejects neondb_owner in production runtime
    with pytest.raises(ValueError, match="neondb_owner"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET_KEY="x" * 40,
            DB_PROVIDER="neon",
            DATABASE_URL="postgresql://neondb_owner:pw123@ep-demo-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
        )

    # Rejects pooled URL for DATABASE_URL_UNPOOLED
    with pytest.raises(ValueError, match="without '-pooler'"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET_KEY="x" * 40,
            DB_PROVIDER="neon",
            DATABASE_URL="postgresql://infrapulse_runtime:pw123@ep-demo-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
            DATABASE_URL_UNPOOLED="postgresql://infrapulse_migrator:pw123@ep-demo-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
        )

    # Rejects insecure sslmode
    with pytest.raises(ValueError, match="insecure sslmode"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET_KEY="x" * 40,
            DB_PROVIDER="neon",
            DATABASE_URL="postgresql://infrapulse_runtime:pw123@ep-demo-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=disable",
        )


def test_db_provider_local_rejects_neon_without_app_db_and_ignores_env_neon_with_app_db() -> None:
    with pytest.raises(ValueError, match="neon\\.tech"):
        Settings(
            _env_file=None,
            APP_ENV="test",
            DB_PROVIDER="local",
            DATABASE_URL="postgresql://u:p@ep-abc.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
        )

    local_cfg = Settings(
        _env_file=None,
        APP_ENV="test",
        DB_PROVIDER="local",
        DATABASE_URL="postgresql://u:p@ep-abc.ap-southeast-1.aws.neon.tech/neondb?sslmode=require",
        APP_DB_USER="infrapulse_runtime",
        APP_DB_PASSWORD="local_password",
        APP_DB_HOST="localhost",
        APP_DB_NAME="infrapulse_test",
    )
    assert "localhost:5432/infrapulse_test" in local_cfg.DATABASE_URL
    assert "neon.tech" not in local_cfg.DATABASE_URL


def test_storage_provider_neon_s3_validation_and_mapping() -> None:
    cfg = Settings(
        _env_file=None,
        APP_ENV="production",
        JWT_SECRET_KEY="x" * 40,
        STORAGE_PROVIDER="neon_s3",
        S3_BUCKET="uploads",
        AWS_ENDPOINT_URL_S3="https://br-demo.storage.c-6.ap-southeast-1.aws.neon.tech",
        AWS_REGION="ap-southeast-1",
        AWS_ACCESS_KEY_ID="nak_live_fake_key_id",
        AWS_SECRET_ACCESS_KEY="fake_secret_access_key",
    )
    endpoint, access_key, secret_key = resolve_s3_connection_params(cfg)
    assert endpoint == "https://br-demo.storage.c-6.ap-southeast-1.aws.neon.tech"
    assert access_key == "nak_live_fake_key_id"
    assert secret_key == "fake_secret_access_key"
    assert resolve_s3_region(cfg) == "ap-southeast-1"

    # Rejects http:// endpoint
    with pytest.raises(ValueError, match="HTTPS"):
        Settings(
            _env_file=None,
            APP_ENV="test",
            STORAGE_PROVIDER="neon_s3",
            AWS_ENDPOINT_URL_S3="http://br-demo.storage.c-6.ap-southeast-1.aws.neon.tech",
            AWS_REGION="ap-southeast-1",
            AWS_ACCESS_KEY_ID="nak_live_fake",
            AWS_SECRET_ACCESS_KEY="fake_secret",
        )

    # Rejects local placeholder credentials
    with pytest.raises(ValueError, match="placeholder"):
        Settings(
            _env_file=None,
            APP_ENV="test",
            STORAGE_PROVIDER="neon_s3",
            AWS_ENDPOINT_URL_S3="https://br-demo.storage.c-6.ap-southeast-1.aws.neon.tech",
            AWS_REGION="ap-southeast-1",
            AWS_ACCESS_KEY_ID="infrapulse-local-key",
            AWS_SECRET_ACCESS_KEY="fake_secret",
        )


def test_storage_error_taxonomy_and_retry_policy() -> None:
    cfg = Settings(
        _env_file=None,
        APP_ENV="test",
        STORAGE_PROVIDER="neon_s3",
        S3_BUCKET="uploads",
        AWS_ENDPOINT_URL_S3="https://br-demo.storage.c-6.ap-southeast-1.aws.neon.tech",
        AWS_REGION="ap-southeast-1",
        AWS_ACCESS_KEY_ID="nak_live_fake",
        AWS_SECRET_ACCESS_KEY="fake_secret",
    )
    mock_boto = MagicMock()
    with patch("app.storage.s3_compatible_storage.boto3.client", return_value=mock_boto):
        client = S3CompatibleStorageClient(cfg)

    # 402 QuotaExceeded: NO retry
    mock_boto.put_object.side_effect = _client_error(402, "PaymentRequired")
    with pytest.raises(StorageQuotaExceededError):
        client.put_object(object_key="k1", data=b"x", content_type="image/jpeg")
    assert mock_boto.put_object.call_count == 1

    # 403 AccessDenied: NO retry
    mock_boto.put_object.reset_mock()
    mock_boto.put_object.side_effect = _client_error(403, "AccessDenied")
    with pytest.raises(StorageAuthError):
        client.put_object(object_key="k2", data=b"x", content_type="image/jpeg")
    assert mock_boto.put_object.call_count == 1

    # 503 SlowDown: bounded retry (3 attempts)
    mock_boto.put_object.reset_mock()
    mock_boto.put_object.side_effect = _client_error(503, "SlowDown")
    with (
        patch("app.storage.s3_compatible_storage.time.sleep"),
        pytest.raises(StorageThrottledError),
    ):
        client.put_object(object_key="k3", data=b"x", content_type="image/jpeg")
    assert mock_boto.put_object.call_count == 3

    # 404 NotFound on get_object
    mock_boto.get_object.side_effect = _client_error(404, "NoSuchKey")
    with pytest.raises(StorageObjectNotFoundError):
        client.get_object(object_key="missing")

    # neon_s3 ensure_bucket_exists MUST NOT call create_bucket implicitly
    mock_boto.head_bucket.side_effect = _client_error(404, "NotFound")
    with pytest.raises(StorageBucketMissingError):
        client.ensure_bucket_exists()
    mock_boto.create_bucket.assert_not_called()


def test_is_database_quota_error_detects_sqlstate_53000() -> None:
    orig = SimpleNamespace(sqlstate="53000")
    err = OperationalError("SELECT 1", {}, orig)  # type: ignore[arg-type]
    assert is_database_quota_error(err) is True

    other = OperationalError("SELECT 1", {}, SimpleNamespace(sqlstate="08006"))  # type: ignore[arg-type]
    assert is_database_quota_error(other) is False


def test_redact_sensitive_text_scrubs_secrets_dsns_and_object_keys() -> None:
    sample_key = (
        f"projects/{uuid.uuid4()}/work-packages/{uuid.uuid4()}/"
        f"submissions/{uuid.uuid4()}/evidence/{uuid.uuid4()}/original.jpg"
    )
    raw = (
        "dsn=postgresql+psycopg://infrapulse_runtime:supersecret"
        "@ep-x-pooler.ap-southeast-1.aws.neon.tech/neondb "
        "token=nak_live_1234567890abcdef "
        "Authorization: Bearer abcdef.123456.ghijkl "
        "endpoint=https://br-123.storage.c-6.ap-southeast-1.aws.neon.tech/uploads/a.jpg "
        f"object_key={sample_key} bucket=uploads password=mysecret"
    )
    scrubbed = redact_sensitive_text(raw)
    assert "supersecret" not in scrubbed
    assert "nak_live_1234567890abcdef" not in scrubbed
    assert "abcdef.123456.ghijkl" not in scrubbed
    assert "br-123.storage" not in scrubbed
    assert "original.jpg" not in scrubbed
    assert "mysecret" not in scrubbed
    assert "[REDACTED_DSN]" in scrubbed
    assert "[REDACTED_KEY]" in scrubbed
    assert "[REDACTED_STORAGE_URL]" in scrubbed


def test_readyz_reports_ok_and_503_without_leaking_secrets() -> None:
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        VISION_ENABLED=False,
        AI_INSPECTION_ENABLED=False,
    )
    app = create_app(settings=settings)
    app.state.readiness_checker = lambda: {
        "database": "ok",
        "postgis": "ok",
        "migrations": "ok",
        "storage": "ok",
    }
    with TestClient(app) as client:
        ok_resp = client.get("/readyz")
        assert ok_resp.status_code == 200
        assert ok_resp.json()["status"] == "ready"

    app.state.readiness_checker = lambda: {
        "database": "quota_exceeded",
        "postgis": "unavailable",
        "migrations": "unavailable",
        "storage": "auth_failed",
    }
    with TestClient(app) as client:
        fail_resp = client.get("/readyz")
        assert fail_resp.status_code == 503
        body = fail_resp.json()
        assert body["status"] == "not_ready"
        assert body["checks"]["database"] == "quota_exceeded"
        assert body["checks"]["storage"] == "auth_failed"


def test_assert_not_neon_endpoint_blocks_neon_hosts() -> None:
    assert_not_neon_endpoint("http://localhost:8333", label="storage")
    with pytest.raises(RuntimeError, match="FAIL-CLOSED"):
        assert_not_neon_endpoint(
            "postgresql+psycopg://u:p@ep-abc-pooler.ap-southeast-1.aws.neon.tech/neondb",
            label="database",
        )
    with pytest.raises(RuntimeError, match="FAIL-CLOSED"):
        assert_not_neon_endpoint(
            "https://br-xyz.storage.c-6.ap-southeast-1.aws.neon.tech",
            label="storage",
        )
