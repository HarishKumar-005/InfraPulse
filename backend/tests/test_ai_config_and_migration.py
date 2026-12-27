"""Offline tests for AI-01.3 configuration, secrets hygiene, Compose, and migration parity."""
from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from migrations.versions import (
    af4297707628_evolve_ai_findings_provider_independent_ as ai_migration,
)
from pydantic import SecretStr, ValidationError
from sqlalchemy import Integer, String
from sqlalchemy.dialects.postgresql import JSONB

from app.ai.domain.vocabulary import VisualAssessmentOutcome
from app.ai.providers.base import CriterionFinding, ProviderUsageMetadata
from app.core.config import Settings
from app.db.base import Base
from app.main import create_app
from app.models.ai_finding import AIFinding

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_ai_config_defaults_and_optional_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "AI_INSPECTION_ENABLED",
        "AI_PROVIDER",
        "AI_MODEL_ID",
        "AI_POLICY_VERSION",
        "CLOUDFLARE_ACCOUNT_ID",
        "CLOUDFLARE_API_TOKEN",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "VISION_ENABLED",
    ):
        monkeypatch.delenv(key, raising=False)

    settings = Settings(_env_file=None)
    assert settings.AI_INSPECTION_ENABLED is False
    assert settings.VISION_ENABLED is False
    assert settings.AI_PROVIDER == "cloudflare"
    assert settings.AI_MODEL_ID == "@cf/cloudflare/clef-flash"
    assert settings.GEMINI_MODEL == "gemini-decision-2"
    assert settings.AI_POLICY_VERSION == "2026-12-v2"
    assert settings.AI_CONNECT_TIMEOUT_SECONDS == 5.0
    assert settings.AI_READ_TIMEOUT_SECONDS == 30.0
    assert settings.AI_MAX_CONCURRENCY == 2
    assert settings.AI_MAX_RETRIES == 2
    assert settings.CLOUDFLARE_ACCOUNT_ID is None
    assert settings.CLOUDFLARE_API_TOKEN is None
    assert settings.GEMINI_API_KEY is None

    # Empty strings (as passed by Compose `${VAR:-}`) normalize to None safely.
    blank_settings = Settings(
        _env_file=None,
        CLOUDFLARE_ACCOUNT_ID="   ",
        CLOUDFLARE_API_TOKEN="   ",
        GEMINI_API_KEY="   ",
    )
    assert blank_settings.CLOUDFLARE_ACCOUNT_ID is None
    assert blank_settings.CLOUDFLARE_API_TOKEN is None
    assert blank_settings.GEMINI_API_KEY is None

    # Unsupported provider name fails validation explicitly.
    with pytest.raises(ValidationError):
        Settings(_env_file=None, AI_PROVIDER="unsupported_vendor")  # type: ignore[arg-type]


def test_cloudflare_env_loading_and_secret_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_account = "cf_test_account_987654"
    fake_token = "cf_test_secret_token_do_not_leak"

    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", fake_account)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", fake_token)
    monkeypatch.setenv("AI_INSPECTION_ENABLED", "false")

    settings = Settings(_env_file=None)
    actual_account = settings.CLOUDFLARE_ACCOUNT_ID
    assert actual_account == fake_account
    assert isinstance(settings.CLOUDFLARE_API_TOKEN, SecretStr)
    assert settings.CLOUDFLARE_API_TOKEN.get_secret_value() == fake_token

    # Neither credential may leak via repr(), str(), or token stringification.
    for rendered in (
        repr(settings),
        str(settings),
        repr(settings.CLOUDFLARE_API_TOKEN),
        str(settings.CLOUDFLARE_API_TOKEN),
    ):
        assert fake_token not in rendered
        assert fake_account not in rendered


def test_ai_enabled_requires_non_placeholder_cloudflare_credentials() -> None:
    with pytest.raises(ValidationError) as missing_exc:
        Settings(_env_file=None, AI_INSPECTION_ENABLED=True)
    assert "CLOUDFLARE_ACCOUNT_ID" in str(missing_exc.value)

    secret_placeholder = "your_api_token_secret_123"
    with pytest.raises(ValidationError) as placeholder_exc:
        Settings(
            _env_file=None,
            AI_INSPECTION_ENABLED=True,
            CLOUDFLARE_ACCOUNT_ID="your_account_id",
            CLOUDFLARE_API_TOKEN=secret_placeholder,
        )
    assert secret_placeholder not in str(placeholder_exc.value)
    assert "your_account_id" not in str(placeholder_exc.value)

    # Populating GEMINI_API_KEY never implicitly turns AI inspection on.
    disabled_with_gemini = Settings(
        _env_file=None,
        GEMINI_API_KEY="AIzaSySampleDisabledKey12345",
    )
    assert disabled_with_gemini.AI_INSPECTION_ENABLED is False
    assert disabled_with_gemini.VISION_ENABLED is False
    assert disabled_with_gemini.AI_PROVIDER == "cloudflare"
    assert "AIzaSySampleDisabledKey12345" not in repr(disabled_with_gemini)

    with pytest.raises(ValidationError) as gem_missing:
        Settings(_env_file=None, AI_INSPECTION_ENABLED=True, AI_PROVIDER="gemini")
    assert "GEMINI_API_KEY" in str(gem_missing.value)

    with pytest.raises(ValidationError) as gem_placeholder:
        Settings(
            _env_file=None,
            AI_INSPECTION_ENABLED=True,
            AI_PROVIDER="gemini",
            GEMINI_API_KEY="your_gemini_key",
        )
    assert "your_gemini_key" not in str(gem_placeholder.value)


def test_app_startup_lifespan_http_client_and_health_privacy() -> None:
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        APP_LOG_LEVEL="WARNING",
        AI_INSPECTION_ENABLED=False,
        VISION_ENABLED=False,
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        assert isinstance(app.state.http_client, httpx.AsyncClient)
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["vision_enabled"] is False
        assert "cloudflare" not in str(body).lower()
        assert "token" not in str(body).lower()
        assert "account_id" not in str(body).lower()


def test_docker_compose_forwards_cloudflare_to_backend_only() -> None:
    compose_path = _REPO_ROOT / "docker-compose.yml"
    data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    backend_env: dict[str, Any] = data["services"]["backend"]["environment"]
    frontend_env: dict[str, Any] = data["services"]["frontend"]["environment"]

    assert backend_env["AI_INSPECTION_ENABLED"] == "${AI_INSPECTION_ENABLED:-false}"
    assert backend_env["VISION_ENABLED"] == "${VISION_ENABLED:-false}"
    assert backend_env["AI_PROVIDER"] == "${AI_PROVIDER:-cloudflare}"
    assert backend_env["AI_MODEL_ID"] == "${AI_MODEL_ID:-@cf/cloudflare/clef-flash}"
    assert backend_env["CLOUDFLARE_ACCOUNT_ID"] == "${CLOUDFLARE_ACCOUNT_ID:-}"
    assert backend_env["CLOUDFLARE_API_TOKEN"] == "${CLOUDFLARE_API_TOKEN:-}"
    assert backend_env["GEMINI_API_KEY"] == "${GEMINI_API_KEY:-}"
    assert backend_env["GEMINI_MODEL"] == "${GEMINI_MODEL:-gemini-decision-2}"

    for key in frontend_env:
        assert "CLOUDFLARE" not in key.upper()
        assert "GEMINI" not in key.upper()
        assert not key.upper().startswith("AI_")


def test_env_example_declares_required_keys_without_secrets() -> None:
    env_example = (_REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "AI_INSPECTION_ENABLED=false" in env_example
    assert "VISION_ENABLED=false" in env_example
    assert "AI_MODEL_ID=@cf/cloudflare/clef-flash" in env_example
    assert "CLOUDFLARE_ACCOUNT_ID=" in env_example
    assert "CLOUDFLARE_API_TOKEN=" in env_example
    assert "GEMINI_API_KEY=" in env_example
    assert "GEMINI_MODEL=gemini-decision-2" in env_example
    assert "GEMINI_DECISIONS_API" not in env_example


def test_ai_findings_orm_preserves_legacy_and_adds_normalized_columns() -> None:
    table = Base.metadata.tables[AIFinding.__tablename__]
    expected_legacy = {
        "id",
        "evidence_id",
        "model_name",
        "model_version",
        "preprocessing_version",
        "status",
        "detections_json",
        "error_code",
        "error_message",
        "started_at",
        "completed_at",
        "created_at",
    }
    expected_new = {
        "provider_id",
        "policy_version",
        "prompt_version",
        "criterion_findings_json",
        "evaluation_sequence",
        "request_id",
        "latency_ms",
        "usage_json",
        "evidence_sha256",
    }
    assert expected_legacy.issubset(table.columns.keys())
    assert expected_new.issubset(table.columns.keys())

    # Legacy columns remain intact; additive columns remain nullable for existing rows.
    for col_name in expected_new:
        assert table.c[col_name].nullable is True, f"{col_name} must remain nullable"

    assert isinstance(table.c.provider_id.type, String) and table.c.provider_id.type.length == 128
    assert (
        isinstance(table.c.policy_version.type, String)
        and table.c.policy_version.type.length == 64
    )
    assert (
        isinstance(table.c.prompt_version.type, String)
        and table.c.prompt_version.type.length == 64
    )
    assert isinstance(table.c.evaluation_sequence.type, Integer)
    assert isinstance(table.c.request_id.type, String) and table.c.request_id.type.length == 128
    assert isinstance(table.c.latency_ms.type, Integer)
    assert (
        isinstance(table.c.evidence_sha256.type, String)
        and table.c.evidence_sha256.type.length == 64
    )
    assert isinstance(table.c.criterion_findings_json.type, JSONB)
    assert isinstance(table.c.usage_json.type, JSONB)

    check_names = {c.name for c in table.constraints if c.name}
    assert {
        "ck_ai_findings_valid_ai_finding_status",
        "ck_ai_findings_positive_ai_finding_evaluation_sequence",
        "ck_ai_findings_non_negative_ai_finding_latency_ms",
        "ck_ai_findings_valid_ai_finding_evidence_sha256_length",
    }.issubset(check_names)
    index_names = {idx.name for idx in table.indexes}
    assert {
        "ix_ai_findings_evidence_id",
        "ix_ai_findings_status",
        "ix_ai_findings_evidence_seq",
    }.issubset(index_names)

    # Verify normalized AI-01.2 contracts serialize cleanly for JSONB columns.
    finding = CriterionFinding(
        criterion_id="ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS",
        outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
        confidence=0.88,
        explanation="Flush joint finish observed.",
    )
    usage = ProviderUsageMetadata(input_tokens=100, output_tokens=20, total_tokens=120)
    assert isinstance(finding.model_dump(mode="json"), dict)
    assert isinstance(usage.model_dump(mode="json"), dict)


def test_alembic_migration_chain_and_ai_findings_revision_symmetry() -> None:
    alembic_cfg = Config(str(_REPO_ROOT / "backend" / "alembic.ini"))
    script_dir = ScriptDirectory.from_config(alembic_cfg)
    heads = script_dir.get_heads()
    assert heads == ["b6fc47a92061"]
    capture = script_dir.get_revision(heads[0])
    assert capture is not None
    assert capture.down_revision == "a9d4e2f7c105"

    rev_013 = script_dir.get_revision("af4297707628")
    assert rev_013 is not None
    assert rev_013.down_revision == "1d3d5454f0cd"

    rev_016 = script_dir.get_revision("d707e4385b03")
    assert rev_016 is not None
    assert rev_016.down_revision == "af4297707628"

    rev_dual = script_dir.get_revision("c52b2853da27")
    assert rev_dual is not None
    assert rev_dual.down_revision == "d707e4385b03"

    rev_refresh = script_dir.get_revision("51a6456075ac")
    assert rev_refresh is not None
    assert rev_refresh.down_revision == "c52b2853da27"

    rev_grant = script_dir.get_revision("4434a4cb32d8")
    assert rev_grant is not None
    assert rev_grant.down_revision == "51a6456075ac"

    rev_ai03 = script_dir.get_revision("2d9ef637df79")
    assert rev_ai03 is not None
    assert rev_ai03.down_revision == "4434a4cb32d8"

    rev_fa = script_dir.get_revision("8f3c1e7a2b94")
    assert rev_fa is not None
    assert rev_fa.down_revision == "2d9ef637df79"

    rev_pay = script_dir.get_revision("c4a9d2e6f183")
    assert rev_pay is not None
    assert rev_pay.down_revision == "8f3c1e7a2b94"

    rev_p2 = script_dir.get_revision("f1b7c3e9a204")
    assert rev_p2 is not None
    assert rev_p2.down_revision == "c4a9d2e6f183"

    rev_p2_h = script_dir.get_revision("a9d4e2f7c105")
    assert rev_p2_h is not None
    assert rev_p2_h.down_revision == "f1b7c3e9a204"

    upgrade_src = inspect.getsource(ai_migration.upgrade)
    downgrade_src = inspect.getsource(ai_migration.downgrade)

    for col_name in (
        "provider_id",
        "policy_version",
        "prompt_version",
        "evaluation_sequence",
        "request_id",
        "evidence_sha256",
        "criterion_findings_json",
        "latency_ms",
        "usage_json",
    ):
        assert f"'{col_name}'" in upgrade_src
        assert f"'{col_name}'" in downgrade_src

    assert "GRANT SELECT, INSERT, UPDATE, DELETE" in upgrade_src
    assert "infrapulse_runtime" in upgrade_src
    assert "ix_ai_findings_evidence_seq" in upgrade_src
    assert "ix_ai_findings_evidence_seq" in downgrade_src
