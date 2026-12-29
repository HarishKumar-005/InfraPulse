"""Comprehensive Day 4 authentication, security, CLI, and audit tests."""
from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app import cli
from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.core.security import (
    create_access_token,
    hash_password,
    normalize_email,
    verify_password,
)
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.audit_event import AuditEvent
from app.models.user import User
from app.services.auth_service import AuthService


@pytest.fixture()
def auth_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        APP_LOG_LEVEL="WARNING",
        JWT_SECRET_KEY="unit-test-only-jwt-secret-key-at-least-32-chars",
        JWT_ALGORITHM="HS256",
        JWT_ACCESS_TOKEN_EXPIRE_MINUTES=30,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
    )


@pytest.fixture()
def db_connection() -> Generator[Connection]:
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        outer_tx = conn.begin()
        try:
            yield conn
        finally:
            outer_tx.rollback()
            engine.dispose()


@pytest.fixture()
def db_session(db_connection: Connection) -> Generator[Session]:
    session = Session(bind=db_connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def auth_client(auth_settings: Settings, db_session: Session) -> Generator[TestClient]:
    app = create_app(settings=auth_settings)
    app.dependency_overrides[get_db_session] = lambda: db_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _seed_user(
    session: Session,
    settings: Settings,
    *,
    email: str = "engineer@infrapulse.example.com",
    password: str = "ValidPassphrase!2026",
    display_name: str = "Field Engineer",
    is_active: bool = True,
) -> User:
    user = User(
        email=normalize_email(email),
        password_hash=hash_password(password, settings),
        display_name=display_name,
        is_active=is_active,
        token_version=1,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def test_password_hashing_and_verification(auth_settings: Settings) -> None:
    raw = "Survey-Instrument-Pass!99"
    pw_hash = hash_password(raw, auth_settings)
    assert pw_hash.startswith("$argon2id$")
    assert pw_hash != raw
    assert verify_password(raw, pw_hash, auth_settings) is True
    assert verify_password(raw + " ", pw_hash, auth_settings) is False
    assert verify_password("WrongPassword123", pw_hash, auth_settings) is False


def test_login_success_normalizes_email_and_omits_sensitive_fields(
    auth_client: TestClient,
    db_session: Session,
    auth_settings: Settings,
) -> None:
    _seed_user(db_session, auth_settings, email="Admin.User@InfraPulse.Example.Com")

    resp = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "  admin.user@infrapulse.example.com ", "password": "ValidPassphrase!2026"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 1800
    assert data["access_token"]
    assert data["user"]["email"] == "admin.user@infrapulse.example.com"
    assert "password_hash" not in data["user"]
    assert "token_version" not in data["user"]

    events = list(db_session.scalars(select(AuditEvent)))
    assert any(e.action == "AUTH_LOGIN_SUCCEEDED" for e in events)


def test_login_incorrect_password_and_unknown_email_return_uniform_401(
    auth_client: TestClient,
    db_session: Session,
    auth_settings: Settings,
) -> None:
    _seed_user(db_session, auth_settings, email="known@infrapulse.example.com")

    bad_pw = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "known@infrapulse.example.com", "password": "IncorrectPassword123"},
    )
    unknown = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "missing@infrapulse.example.com", "password": "IncorrectPassword123"},
    )

    assert bad_pw.status_code == 401
    assert unknown.status_code == 401
    assert bad_pw.headers.get("www-authenticate") == "Bearer"
    assert unknown.headers.get("www-authenticate") == "Bearer"
    assert bad_pw.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert unknown.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert bad_pw.json()["error"]["message"] == unknown.json()["error"]["message"]


def test_case_insensitive_duplicate_email_prevented(
    db_session: Session,
    auth_settings: Settings,
) -> None:
    service = AuthService()
    service.create_user_cli(
        db_session,
        email="CaseTest@InfraPulse.Example.Com",
        display_name="First User",
        password="ValidPassphrase!2026",
        settings=auth_settings,
    )

    with pytest.raises(ValueError, match="already exists"):
        service.create_user_cli(
            db_session,
            email="casetest@infrapulse.example.com",
            display_name="Duplicate User",
            password="ValidPassphrase!2026",
            settings=auth_settings,
        )

    # Verify DB functional index also blocks raw case-variant inserts directly.
    sp = db_session.begin_nested()
    with pytest.raises(IntegrityError):
        db_session.add(
            User(
                email="CASETEST@INFRAPULSE.EXAMPLE.COM",
                password_hash=hash_password("ValidPassphrase!2026", auth_settings),
                display_name="Raw Bypass",
                is_active=True,
                token_version=1,
            )
        )
        db_session.flush()
    sp.rollback()


def test_inactive_account_cannot_login_or_use_existing_token(
    auth_client: TestClient,
    db_session: Session,
    auth_settings: Settings,
) -> None:
    inactive_user = _seed_user(
        db_session,
        auth_settings,
        email="inactive@infrapulse.example.com",
        is_active=False,
    )
    login_resp = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "inactive@infrapulse.example.com", "password": "ValidPassphrase!2026"},
    )
    assert login_resp.status_code == 401
    assert login_resp.headers.get("www-authenticate") == "Bearer"

    token, _ = create_access_token(
        user_id=inactive_user.id,
        token_version=inactive_user.token_version,
        settings=auth_settings,
    )
    me_resp = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 401


def test_jwt_validation_edge_cases(
    auth_client: TestClient,
    db_session: Session,
    auth_settings: Settings,
) -> None:
    user = _seed_user(db_session, auth_settings)
    valid_token, _ = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        settings=auth_settings,
    )

    # Missing bearer token
    no_auth = auth_client.get("/api/v1/auth/me")
    assert no_auth.status_code == 401
    assert no_auth.headers.get("www-authenticate") == "Bearer"

    # Malformed JWT
    malformed = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    assert malformed.status_code == 401

    # Tampered JWT
    tampered = valid_token[:-2] + ("AA" if valid_token[-2:] != "AA" else "BB")
    tampered_resp = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tampered}"},
    )
    assert tampered_resp.status_code == 401

    # Expired JWT
    expired_token, _ = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        settings=auth_settings,
        expires_delta=timedelta(seconds=-5),
    )
    expired_resp = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert expired_resp.status_code == 401

    # Incorrect token type
    wrong_type = jwt.encode(
        {
            "sub": str(user.id),
            "iat": 1700000000,
            "exp": 4000000000,
            "type": "refresh",
            "ver": user.token_version,
        },
        auth_settings.JWT_SECRET_KEY,
        algorithm=auth_settings.JWT_ALGORITHM,
    )
    wrong_type_resp = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {wrong_type}"},
    )
    assert wrong_type_resp.status_code == 401

    # Revoked token version
    stale_token, _ = create_access_token(
        user_id=user.id,
        token_version=99,
        settings=auth_settings,
    )
    stale_resp = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {stale_token}"},
    )
    assert stale_resp.status_code == 401


def test_authenticated_me_and_profile_update_boundary(
    auth_client: TestClient,
    db_session: Session,
    auth_settings: Settings,
) -> None:
    _seed_user(
        db_session,
        auth_settings,
        email="profile@infrapulse.example.com",
        display_name="Old Name",
    )
    login = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "profile@infrapulse.example.com", "password": "ValidPassphrase!2026"},
    ).json()
    headers = {"Authorization": f"Bearer {login['access_token']}"}

    me = auth_client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["display_name"] == "Old Name"
    assert "password_hash" not in me.json()
    assert "token_version" not in me.json()

    # Forbidden extra fields (cannot self-assign role or active status)
    extra = auth_client.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={"display_name": "Updated Name", "is_active": False},
    )
    assert extra.status_code == 422

    patch = auth_client.patch(
        "/api/v1/auth/me",
        headers=headers,
        json={"display_name": "Updated Inspector"},
    )
    assert patch.status_code == 200
    assert patch.json()["display_name"] == "Updated Inspector"


def test_change_password_and_logout_invalidate_old_tokens(
    auth_client: TestClient,
    db_session: Session,
    auth_settings: Settings,
) -> None:
    _seed_user(db_session, auth_settings, email="rotate@infrapulse.example.com")
    login_1 = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "rotate@infrapulse.example.com", "password": "ValidPassphrase!2026"},
    ).json()
    token_1 = login_1["access_token"]
    headers_1 = {"Authorization": f"Bearer {token_1}"}

    # Wrong current password rejected
    bad_cp = auth_client.post(
        "/api/v1/auth/change-password",
        headers=headers_1,
        json={
            "current_password": "WrongCurrentPassword!",
            "new_password": "NewStrongPassphrase!2026",
            "confirm_new_password": "NewStrongPassphrase!2026",
        },
    )
    assert bad_cp.status_code == 400

    # Valid password change succeeds and revokes token_1
    good_cp = auth_client.post(
        "/api/v1/auth/change-password",
        headers=headers_1,
        json={
            "current_password": "ValidPassphrase!2026",
            "new_password": "NewStrongPassphrase!2026",
            "confirm_new_password": "NewStrongPassphrase!2026",
        },
    )
    assert good_cp.status_code == 200
    assert auth_client.get("/api/v1/auth/me", headers=headers_1).status_code == 401

    # Old password fails, new password succeeds
    assert (
        auth_client.post(
            "/api/v1/auth/login",
            json={"email": "rotate@infrapulse.example.com", "password": "ValidPassphrase!2026"},
        ).status_code
        == 401
    )
    login_2 = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "rotate@infrapulse.example.com", "password": "NewStrongPassphrase!2026"},
    )
    assert login_2.status_code == 200
    token_2 = login_2.json()["access_token"]
    headers_2 = {"Authorization": f"Bearer {token_2}"}

    # Logout invalidates token_2
    logout_resp = auth_client.post("/api/v1/auth/logout", headers=headers_2)
    assert logout_resp.status_code == 200
    assert auth_client.get("/api/v1/auth/me", headers=headers_2).status_code == 401


def test_cli_create_user_provisions_without_project_roles(
    monkeypatch: pytest.MonkeyPatch,
    db_session: Session,
    auth_settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    inputs = iter(["CLI.User@InfraPulse.Example.Com", "CLI Operator"])
    secrets = iter(["CliStrongPassphrase!2026", "CliStrongPassphrase!2026"])

    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt="": next(secrets))
    monkeypatch.setattr(cli, "get_settings", lambda: auth_settings)
    monkeypatch.setattr(
        cli,
        "get_session_factory",
        lambda: sessionmaker(bind=db_session.bind, join_transaction_mode="create_savepoint"),
    )

    # Note: execute using a session factory bound to db_session's connection
    class _Ctx:
        def __enter__(self) -> Session:
            return db_session

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(cli, "get_session_factory", lambda: (lambda: _Ctx()))

    exit_code = cli.main(["create-user"])
    assert exit_code == 0

    captured = capsys.readouterr().out
    assert "cli.user@infrapulse.example.com" in captured
    assert "CliStrongPassphrase!2026" not in captured

    created = db_session.scalar(
        select(User).where(User.email == "cli.user@infrapulse.example.com")
    )
    assert created is not None
    assert created.is_active is True
    assert isinstance(created.id, uuid.UUID)
    assert created.project_roles == []


def test_login_issues_httponly_refresh_cookie_and_rotates_on_refresh(
    auth_client: TestClient,
    db_session: Session,
    auth_settings: Settings,
) -> None:
    _seed_user(db_session, auth_settings, email="session.user@infrapulse.example.com")

    login_resp = auth_client.post(
        "/api/v1/auth/login",
        json={
            "email": "session.user@infrapulse.example.com",
            "password": "ValidPassphrase!2026",
        },
    )
    assert login_resp.status_code == 200
    set_cookie = login_resp.headers.get("set-cookie", "")
    assert f"{auth_settings.AUTH_REFRESH_COOKIE_NAME}=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie
    first_cookie = auth_client.cookies.get(auth_settings.AUTH_REFRESH_COOKIE_NAME)
    assert first_cookie

    refresh_resp = auth_client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "http://localhost:5173"},
    )
    assert refresh_resp.status_code == 200
    refreshed = refresh_resp.json()
    assert refreshed["access_token"]
    assert refreshed["user"]["email"] == "session.user@infrapulse.example.com"
    second_cookie = auth_client.cookies.get(auth_settings.AUTH_REFRESH_COOKIE_NAME)
    assert second_cookie
    assert second_cookie != first_cookie

    # New access token works on /me
    me_resp = auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {refreshed['access_token']}"},
    )
    assert me_resp.status_code == 200

    # Replay of the rotated first cookie must fail 401 and revoke the whole family
    auth_client.cookies.clear()
    auth_client.cookies.set(
        auth_settings.AUTH_REFRESH_COOKIE_NAME,
        first_cookie,
        domain="testserver.local",
        path=auth_settings.AUTH_REFRESH_COOKIE_PATH,
    )
    replay_resp = auth_client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "http://localhost:5173"},
    )
    assert replay_resp.status_code == 401
    assert replay_resp.json()["error"]["code"] == "AUTH_REFRESH_REVOKED"

    # Family revocation blocks the second cookie too
    auth_client.cookies.clear()
    auth_client.cookies.set(
        auth_settings.AUTH_REFRESH_COOKIE_NAME,
        second_cookie,
        domain="testserver.local",
        path=auth_settings.AUTH_REFRESH_COOKIE_PATH,
    )
    revoked_resp = auth_client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "http://localhost:5173"},
    )
    assert revoked_resp.status_code == 401


def test_refresh_enforces_csrf_expiry_inactive_user_and_logout_revocation(
    auth_client: TestClient,
    db_session: Session,
    auth_settings: Settings,
) -> None:
    from app.db.base import utc_now
    from app.models.auth_refresh_session import AuthRefreshSession
    from app.services.refresh_session_service import hash_refresh_token

    user = _seed_user(db_session, auth_settings, email="csrf.user@infrapulse.example.com")
    login_resp = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "csrf.user@infrapulse.example.com", "password": "ValidPassphrase!2026"},
    )
    assert login_resp.status_code == 200
    cookie_val = auth_client.cookies.get(auth_settings.AUTH_REFRESH_COOKIE_NAME)
    assert cookie_val

    # Disallowed origin fails CSRF check with 403
    bad_origin = auth_client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "https://attacker.example"},
    )
    assert bad_origin.status_code == 403
    assert bad_origin.json()["error"]["code"] == "CSRF_VALIDATION_FAILED"

    bad_fetch = auth_client.post(
        "/api/v1/auth/refresh",
        headers={"Sec-Fetch-Site": "cross-site"},
    )
    assert bad_fetch.status_code == 403

    # Logout via cookie alone revokes session
    logout_resp = auth_client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "http://localhost:5173"},
    )
    assert logout_resp.status_code == 200
    auth_client.cookies.clear()
    auth_client.cookies.set(
        auth_settings.AUTH_REFRESH_COOKIE_NAME,
        cookie_val,
        domain="testserver.local",
        path=auth_settings.AUTH_REFRESH_COOKIE_PATH,
    )
    after_logout = auth_client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "http://localhost:5173"},
    )
    assert after_logout.status_code == 401

    # Expired session is rejected
    relogin = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "csrf.user@infrapulse.example.com", "password": "ValidPassphrase!2026"},
    )
    assert relogin.status_code == 200
    active_cookie = auth_client.cookies.get(auth_settings.AUTH_REFRESH_COOKIE_NAME)
    assert active_cookie
    row = db_session.scalar(
        select(AuthRefreshSession).where(
            AuthRefreshSession.token_hash == hash_refresh_token(active_cookie)
        )
    )
    assert row is not None
    row.expires_at = utc_now() - timedelta(minutes=1)
    db_session.commit()
    expired_resp = auth_client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "http://localhost:5173"},
    )
    assert expired_resp.status_code == 401
    assert expired_resp.json()["error"]["code"] == "AUTH_REFRESH_EXPIRED"

    # Change password revokes active refresh sessions
    relogin2 = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "csrf.user@infrapulse.example.com", "password": "ValidPassphrase!2026"},
    )
    token2 = relogin2.json()["access_token"]
    saved_cookie = auth_client.cookies.get(auth_settings.AUTH_REFRESH_COOKIE_NAME)
    assert saved_cookie
    cp = auth_client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {token2}"},
        json={
            "current_password": "ValidPassphrase!2026",
            "new_password": "UpdatedStrongPassphrase!2026",
            "confirm_new_password": "UpdatedStrongPassphrase!2026",
        },
    )
    assert cp.status_code == 200
    auth_client.cookies.clear()
    auth_client.cookies.set(
        auth_settings.AUTH_REFRESH_COOKIE_NAME,
        saved_cookie,
        domain="testserver.local",
        path=auth_settings.AUTH_REFRESH_COOKIE_PATH,
    )
    assert (
        auth_client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": "http://localhost:5173"},
        ).status_code
        == 401
    )

    # Inactive user cannot refresh
    relogin3 = auth_client.post(
        "/api/v1/auth/login",
        json={
            "email": "csrf.user@infrapulse.example.com",
            "password": "UpdatedStrongPassphrase!2026",
        },
    )
    assert relogin3.status_code == 200
    user.is_active = False
    db_session.commit()
    assert (
        auth_client.post(
            "/api/v1/auth/refresh",
            headers={"Origin": "http://localhost:5173"},
        ).status_code
        == 401
    )


def test_cross_site_refresh_allowed_only_for_explicit_origin_when_samesite_none_secure() -> None:
    """Allow cross-site refresh strictly when SameSite=none, Secure=true, and Origin matches."""
    from starlette.requests import Request

    from app.api.v1.error_handlers import AppError
    from app.services.refresh_session_service import RefreshSessionService

    service = RefreshSessionService()

    def _make_request(headers: dict[str, str]) -> Request:
        return Request(
            {
                "type": "http",
                "method": "POST",
                "scheme": "https",
                "server": ("infrapulse-api.onrender.com", 443),
                "path": "/api/v1/auth/refresh",
                "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
            }
        )

    none_secure_settings = Settings(
        _env_file=None,
        APP_ENV="production",
        DB_PROVIDER="local",
        STORAGE_PROVIDER="local_s3",
        JWT_SECRET_KEY="x" * 40,
        CORS_ORIGINS=["https://infrapulse-web.onrender.com"],
        FRONTEND_BASE_URL="https://infrapulse-web.onrender.com",
        AUTH_REFRESH_COOKIE_SAMESITE="none",
        AUTH_REFRESH_COOKIE_SECURE=True,
    )
    # Allowed: explicit allowlisted Origin + SameSite=none + Secure=true
    service.enforce_same_origin_csrf(
        _make_request(
            {
                "Sec-Fetch-Site": "cross-site",
                "Origin": "https://infrapulse-web.onrender.com",
            }
        ),
        settings=none_secure_settings,
    )

    # Blocked: evil Origin, null Origin, missing Origin (even with allowlisted Referer), API origin
    for bad_headers in (
        {"Sec-Fetch-Site": "cross-site", "Origin": "https://evil.example.com"},
        {"Sec-Fetch-Site": "cross-site", "Origin": "null"},
        {"Sec-Fetch-Site": "cross-site", "Referer": "https://infrapulse-web.onrender.com/login"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "cross-site", "Origin": "https://infrapulse-api.onrender.com"},
    ):
        with pytest.raises(AppError) as exc_info:
            service.enforce_same_origin_csrf(
                _make_request(bad_headers),
                settings=none_secure_settings,
            )
        assert exc_info.value.status_code == 403
        assert exc_info.value.code == "CSRF_VALIDATION_FAILED"

    # Blocked when SameSite=lax even if Origin is allowlisted
    lax_settings = Settings(
        _env_file=None,
        APP_ENV="production",
        DB_PROVIDER="local",
        STORAGE_PROVIDER="local_s3",
        JWT_SECRET_KEY="x" * 40,
        CORS_ORIGINS=["https://infrapulse-web.onrender.com"],
        FRONTEND_BASE_URL="https://infrapulse-web.onrender.com",
        AUTH_REFRESH_COOKIE_SAMESITE="lax",
        AUTH_REFRESH_COOKIE_SECURE=True,
    )
    with pytest.raises(AppError) as exc_info:
        service.enforce_same_origin_csrf(
            _make_request(
                {
                    "Sec-Fetch-Site": "cross-site",
                    "Origin": "https://infrapulse-web.onrender.com",
                }
            ),
            settings=lax_settings,
        )
    assert exc_info.value.status_code == 403

    # Blocked when Secure=false even if SameSite=none and Origin is allowlisted
    insecure_settings = Settings(
        _env_file=None,
        APP_ENV="development",
        DB_PROVIDER="local",
        STORAGE_PROVIDER="local_s3",
        CORS_ORIGINS=["https://infrapulse-web.onrender.com"],
        FRONTEND_BASE_URL="https://infrapulse-web.onrender.com",
        AUTH_REFRESH_COOKIE_SAMESITE="none",
        AUTH_REFRESH_COOKIE_SECURE=False,
    )
    with pytest.raises(AppError) as exc_info:
        service.enforce_same_origin_csrf(
            _make_request(
                {
                    "Sec-Fetch-Site": "cross-site",
                    "Origin": "https://infrapulse-web.onrender.com",
                }
            ),
            settings=insecure_settings,
        )
    assert exc_info.value.status_code == 403
