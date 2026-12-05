"""Timezone configuration, UTC persistence, and Asia/Kolkata (IST) boundary tests."""
from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.timezone import DEFAULT_APP_TIMEZONE, resolve_zoneinfo, to_app_timezone, to_utc
from app.db.session import resolve_database_url
from app.models.work_package import WorkPackage
from app.services.demo_seed_service import DemoSeedService


@pytest.fixture()
def db_connection() -> Generator[Connection]:
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            yield conn
        finally:
            tx.rollback()
    engine.dispose()


@pytest.fixture()
def db_session(db_connection: Connection) -> Generator[Session]:
    session = Session(bind=db_connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()


def test_default_app_timezone_is_asia_kolkata() -> None:
    assert DEFAULT_APP_TIMEZONE == "Asia/Kolkata"
    settings = Settings()
    assert settings.APP_TIMEZONE == "Asia/Kolkata"


def test_invalid_app_timezone_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(APP_TIMEZONE="Invalid/Timezone_Does_Not_Exist")


def test_utc_to_ist_and_midnight_boundary_conversion() -> None:
    # 2026-12-09 18:30:00Z is exactly 2026-12-10 00:00:00 IST (+05:30)
    utc_instant = datetime(2026, 12, 9, 18, 30, 0, tzinfo=UTC)
    ist_dt = to_app_timezone(utc_instant, "Asia/Kolkata")
    assert ist_dt.tzinfo == ZoneInfo("Asia/Kolkata")
    assert (ist_dt.year, ist_dt.month, ist_dt.day, ist_dt.hour, ist_dt.minute) == (
        2026,
        12,
        10,
        0,
        0,
    )

    # 2026-12-09 18:29:59Z remains 2026-12-09 23:59:59 IST
    before_midnight = datetime(2026, 12, 9, 18, 29, 59, tzinfo=UTC)
    ist_before = to_app_timezone(before_midnight, "Asia/Kolkata")
    assert (ist_before.day, ist_before.hour, ist_before.minute, ist_before.second) == (
        9,
        23,
        59,
        59,
    )

    with pytest.raises(ValueError, match="Naive datetimes"):
        to_app_timezone(datetime(2026, 12, 9, 18, 30, 0))


def test_ist_wall_clock_to_utc_midnight_crossing() -> None:
    # User enters 2026-12-10 00:00:00 in Asia/Kolkata -> stored as 2026-12-09 18:30:00+00:00
    ist_midnight = datetime(2026, 12, 10, 0, 0, 0)
    converted = to_utc(ist_midnight, "Asia/Kolkata")
    assert converted == datetime(2026, 12, 9, 18, 30, 0, tzinfo=UTC)
    assert converted.utcoffset() == timedelta(0)

    # Same instant represented explicitly with ZoneInfo("Asia/Kolkata")
    aware_ist = datetime(2026, 12, 10, 9, 0, 0, tzinfo=resolve_zoneinfo("Asia/Kolkata"))
    assert to_utc(aware_ist, "Asia/Kolkata") == datetime(2026, 12, 10, 3, 30, 0, tzinfo=UTC)


def test_demo_seed_schedules_ist_business_hours_and_stores_utc(db_session: Session) -> None:
    settings = Settings(
        APP_ENV="development",
        APP_TIMEZONE="Asia/Kolkata",
        APP_LOG_LEVEL="WARNING",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="timezone-test-jwt-secret-key-at-least-32-chars",
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
        DEMO_SEED_ENABLED=True,
        DEMO_ADMIN_PASSWORD="DemoPassword!1234",
        DEMO_SUPERVISOR_PASSWORD="DemoPassword!1234",
        DEMO_ENGINEER_PASSWORD="DemoPassword!1234",
        DEMO_INSPECTOR_PASSWORD="DemoPassword!1234",
    )
    service = DemoSeedService()
    summary = service.seed_demo(db_session, settings=settings, dry_run=False)
    assert len(summary.work_packages) >= 2

    wp = db_session.get(WorkPackage, summary.work_packages[0].id)
    assert wp is not None
    # Persisted DB timestamp remains timezone-aware UTC (03:30 UTC == 09:00 IST)
    assert wp.planned_start_at.tzinfo is not None
    assert wp.planned_start_at.astimezone(UTC).hour == 3
    assert wp.planned_start_at.astimezone(UTC).minute == 30
    assert to_app_timezone(wp.planned_start_at, "Asia/Kolkata").hour == 9
    assert to_app_timezone(wp.planned_start_at, "Asia/Kolkata").minute == 0
    assert to_app_timezone(wp.planned_end_at, "Asia/Kolkata").hour == 17
