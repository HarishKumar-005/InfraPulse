"""Development-only, idempotent CLI demo environment seeder."""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from geoalchemy2 import WKBElement
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.permissions import PlatformRoleCode, RoleCode, role_requires_contractor
from app.core.security import (
    hash_password,
    normalize_email,
    validate_password_policy,
)
from app.core.timezone import resolve_zoneinfo, to_utc
from app.db.locks import (
    LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY,
    LOCK_NAMESPACE_CONTRACTOR,
    LOCK_NAMESPACE_DEPENDENCY,
    LOCK_NAMESPACE_MEMBERSHIP,
    LOCK_NAMESPACE_PLATFORM_ADMIN,
    LOCK_NAMESPACE_RESERVATION,
    LOCK_NAMESPACE_WORK_ZONE,
    PLATFORM_GLOBAL_LOCK_ID,
    acquire_project_advisory_lock,
)
from app.models.activity_type import ActivityType
from app.models.contractor import Contractor
from app.models.project import Project
from app.models.static_zone import StaticZone
from app.models.task_dependency import TaskDependency
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.activity_repository import ActivityRepository
from app.repositories.audit_repository import AuditRepository
from app.repositories.contractor_repository import ContractorRepository
from app.repositories.dependency_repository import DependencyRepository
from app.repositories.membership_repository import MembershipRepository
from app.repositories.platform_role_repository import PlatformRoleRepository
from app.repositories.project_contractor_repository import ProjectContractorRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.reservation_repository import ReservationRepository
from app.repositories.static_zone_repository import StaticZoneRepository
from app.repositories.user_repository import UserRepository
from app.repositories.work_package_repository import WorkPackageRepository
from app.repositories.work_zone_repository import WorkZoneRepository
from app.services.activity_compatibility_service import canonicalize_activity_pair

ActionOutcome = Literal["CREATED", "REUSED"]


class DemoSeedError(ValueError):
    """Base error raised when demo seeding is disallowed, misconfigured, or conflicts."""


class DemoSeedSecurityError(DemoSeedError):
    """Raised when environment/feature guards disallow demo seeding."""


class DemoSeedConfigError(DemoSeedError):
    """Raised when required backend demo password settings are missing or weak."""


class DemoSeedConflictError(DemoSeedError):
    """Raised when existing database records conflict with demo seed invariants."""


@dataclass(frozen=True)
class _DemoUserSpec:
    email: str
    display_name: str
    role_code: RoleCode
    password_env_key: str
    contractor_key: str | None


@dataclass(frozen=True)
class SeedAccountSummary:
    """Non-secret summary of a provisioned demo account and its role."""

    user_id: uuid.UUID
    email: str
    display_name: str
    role_code: RoleCode
    contractor_name: str | None
    user_outcome: ActionOutcome
    membership_outcome: ActionOutcome


@dataclass(frozen=True)
class SeedPlatformAdminSummary:
    """Non-secret summary of a provisioned demo Platform Administrator."""

    user_id: uuid.UUID
    email: str
    display_name: str
    role_code: PlatformRoleCode
    user_outcome: ActionOutcome
    role_outcome: ActionOutcome


@dataclass(frozen=True)
class DemoPlatformAdminSeedSummary:
    """Non-secret report for standalone demo Platform Administrator provisioning."""

    dry_run: bool
    account: SeedPlatformAdminSummary


@dataclass(frozen=True)
class SeedItemSummary:
    """Summary of a created or reused domain entity."""

    id: uuid.UUID
    name: str
    status: str
    outcome: ActionOutcome


@dataclass(frozen=True)
class DemoSeedSummary:
    """Full non-secret execution or dry-run preview report."""

    dry_run: bool
    project: SeedItemSummary
    accounts: tuple[SeedAccountSummary, ...]
    contractors: tuple[SeedItemSummary, ...]
    compatibility_rules_created: int
    compatibility_rules_reused: int
    work_zones: tuple[SeedItemSummary, ...]
    work_packages: tuple[SeedItemSummary, ...]
    dependency_outcome: ActionOutcome
    platform_admin: SeedPlatformAdminSummary | None = None
    static_zones: tuple[SeedItemSummary, ...] = ()


DEMO_PROJECT_NAME = "Metro Corridor Phase 1 (Demo)"
DEMO_PROJECT_DESCRIPTION = (
    "Development demonstration corridor covering road cutting, subsurface fiber conduit "
    "installation, and road surface restoration."
)
DEMO_CONTRACTOR_ALPHA = "Alpha Civil Works"
DEMO_CONTRACTOR_BETA = "Beta Utility Networks"
DEMO_PLATFORM_ADMIN_EMAIL = "platformadmin@infrapulse.example.com"
DEMO_PLATFORM_ADMIN_DISPLAY_NAME = "Demo Platform Administrator"
DEMO_PLATFORM_ADMIN_PASSWORD_ENV_KEY = "DEMO_PLATFORM_ADMIN_PASSWORD"

_USER_SPECS: tuple[_DemoUserSpec, ...] = (
    _DemoUserSpec(
        email="admin@infrapulse.example.com",
        display_name="Demo Project Administrator",
        role_code=RoleCode.PROJECT_ADMINISTRATOR,
        password_env_key="DEMO_ADMIN_PASSWORD",
        contractor_key=None,
    ),
    _DemoUserSpec(
        email="supervisor@infrapulse.example.com",
        display_name="Demo Contractor Supervisor",
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        password_env_key="DEMO_SUPERVISOR_PASSWORD",
        contractor_key=DEMO_CONTRACTOR_ALPHA,
    ),
    _DemoUserSpec(
        email="engineer@infrapulse.example.com",
        display_name="Demo Field Engineer",
        role_code=RoleCode.FIELD_ENGINEER,
        password_env_key="DEMO_ENGINEER_PASSWORD",
        contractor_key=DEMO_CONTRACTOR_ALPHA,
    ),
    _DemoUserSpec(
        email="inspector@infrapulse.example.com",
        display_name="Demo Quality Inspector",
        role_code=RoleCode.QUALITY_INSPECTOR,
        password_env_key="DEMO_INSPECTOR_PASSWORD",
        contractor_key=None,
    ),
)

_ZONE_SPECS: tuple[tuple[str, dict[str, Any]], ...] = (
    (
        "Zone A — North Arterial Corridor",
        {
            "type": "Polygon",
            "coordinates": [
                [
                    [80.2400, 13.0600],
                    [80.2440, 13.0600],
                    [80.2440, 13.0630],
                    [80.2400, 13.0630],
                    [80.2400, 13.0600],
                ]
            ],
        },
    ),
    (
        "Zone B — East Junction Utility Bay",
        {
            "type": "Polygon",
            "coordinates": [
                [
                    [80.2460, 13.0600],
                    [80.2500, 13.0600],
                    [80.2500, 13.0630],
                    [80.2460, 13.0630],
                    [80.2460, 13.0600],
                ]
            ],
        },
    ),
)

_STATIC_DEMO_ZONE_SPECS: tuple[tuple[str, str, str, dict[str, Any]], ...] = (
    (
        "DEMO-SEC-W",
        "Demo Sector West (Placeholder Grid)",
        "Demonstration Corridor West — Non-Authoritative Placeholder",
        {
            "type": "Polygon",
            "coordinates": [
                [
                    [80.2400, 13.0600],
                    [80.2450, 13.0600],
                    [80.2450, 13.0630],
                    [80.2400, 13.0630],
                    [80.2400, 13.0600],
                ]
            ],
        },
    ),
    (
        "DEMO-SEC-E",
        "Demo Sector East (Placeholder Grid)",
        "Demonstration Corridor East — Non-Authoritative Placeholder",
        {
            "type": "Polygon",
            "coordinates": [
                [
                    [80.2450, 13.0600],
                    [80.2500, 13.0600],
                    [80.2500, 13.0630],
                    [80.2450, 13.0630],
                    [80.2450, 13.0600],
                ]
            ],
        },
    ),
)

_COMPATIBILITY_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("ROAD_CUTTING", "ROAD_CUTTING", "COMPATIBLE", "Same-activity trenching crews may coordinate."),
    (
        "UNDERGROUND_CABLE_INSTALLATION",
        "UNDERGROUND_CABLE_INSTALLATION",
        "COMPATIBLE",
        "Same-activity conduit crews may coordinate.",
    ),
    (
        "ROAD_RESTORATION",
        "ROAD_RESTORATION",
        "COMPATIBLE",
        "Same-activity resurfacing crews may coordinate.",
    ),
    (
        "ROAD_CUTTING",
        "UNDERGROUND_CABLE_INSTALLATION",
        "INCOMPATIBLE",
        "Excavation and underground cable installation cannot overlap in space and time.",
    ),
    (
        "UNDERGROUND_CABLE_INSTALLATION",
        "ROAD_RESTORATION",
        "INCOMPATIBLE",
        "Road restoration cannot overlap active underground cable installation.",
    ),
    (
        "ROAD_CUTTING",
        "ROAD_RESTORATION",
        "INCOMPATIBLE",
        "Road cutting and road surface restoration cannot overlap in space and time.",
    ),
)


class DemoSeedService:
    """Idempotent, transactional, development-only demo environment provisioning."""

    def __init__(
        self,
        *,
        user_repo: UserRepository | None = None,
        project_repo: ProjectRepository | None = None,
        contractor_repo: ContractorRepository | None = None,
        pc_repo: ProjectContractorRepository | None = None,
        membership_repo: MembershipRepository | None = None,
        activity_repo: ActivityRepository | None = None,
        zone_repo: WorkZoneRepository | None = None,
        static_zone_repo: StaticZoneRepository | None = None,
        wp_repo: WorkPackageRepository | None = None,
        reservation_repo: ReservationRepository | None = None,
        dep_repo: DependencyRepository | None = None,
        audit_repo: AuditRepository | None = None,
        platform_role_repo: PlatformRoleRepository | None = None,
    ) -> None:
        self._user_repo = user_repo or UserRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._contractor_repo = contractor_repo or ContractorRepository()
        self._pc_repo = pc_repo or ProjectContractorRepository()
        self._membership_repo = membership_repo or MembershipRepository()
        self._activity_repo = activity_repo or ActivityRepository()
        self._zone_repo = zone_repo or WorkZoneRepository()
        self._static_zone_repo = static_zone_repo or StaticZoneRepository()
        self._wp_repo = wp_repo or WorkPackageRepository()
        self._reservation_repo = reservation_repo or ReservationRepository()
        self._dep_repo = dep_repo or DependencyRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._platform_role_repo = platform_role_repo or PlatformRoleRepository()

    @staticmethod
    def _validate_dev_demo_guard(settings: Settings, *, command_label: str) -> None:
        if settings.APP_ENV != "development":
            raise DemoSeedSecurityError(
                f"{command_label} is strictly restricted to APP_ENV='development' "
                f"(current APP_ENV='{settings.APP_ENV}'). Refusing to execute."
            )
        if not settings.DEMO_SEED_ENABLED:
            raise DemoSeedSecurityError(
                f"{command_label} is disabled. Set DEMO_SEED_ENABLED=true in your local .env "
                "when running in development."
            )

    @staticmethod
    def _validate_password_value(*, env_key: str, raw_val: object) -> str:
        secret = str(raw_val)
        try:
            validate_password_policy(secret)
        except ValueError as exc:
            raise DemoSeedConfigError(
                f"Environment variable '{env_key}' failed password policy: {exc}"
            ) from exc
        return secret

    @classmethod
    def _validate_security_and_passwords(cls, settings: Settings) -> dict[str, str]:
        cls._validate_dev_demo_guard(settings, command_label="seed-demo")

        passwords: dict[str, str] = {}
        missing: list[str] = []
        for spec in _USER_SPECS:
            raw_val = getattr(settings, spec.password_env_key, None)
            if raw_val is None or not str(raw_val).strip():
                missing.append(spec.password_env_key)
                continue
            passwords[spec.password_env_key] = cls._validate_password_value(
                env_key=spec.password_env_key,
                raw_val=raw_val,
            )

        if missing:
            raise DemoSeedConfigError(
                "Missing required demo password environment variable(s): "
                + ", ".join(missing)
                + ". Configure them in your local .env before running seed-demo."
            )

        raw_platform_pw = getattr(settings, DEMO_PLATFORM_ADMIN_PASSWORD_ENV_KEY, None)
        if raw_platform_pw is not None and str(raw_platform_pw).strip():
            passwords[DEMO_PLATFORM_ADMIN_PASSWORD_ENV_KEY] = cls._validate_password_value(
                env_key=DEMO_PLATFORM_ADMIN_PASSWORD_ENV_KEY,
                raw_val=raw_platform_pw,
            )
        return passwords

    def _ensure_demo_platform_admin(
        self,
        session: Session,
        *,
        plaintext_password: str,
        settings: Settings,
    ) -> SeedPlatformAdminSummary:
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_PLATFORM_ADMIN,
            project_id=PLATFORM_GLOBAL_LOCK_ID,
        )
        platform_role = self._platform_role_repo.get_role_by_code(
            session, PlatformRoleCode.PLATFORM_ADMINISTRATOR
        )
        if platform_role is None:
            raise DemoSeedConflictError(
                "Platform role 'PLATFORM_ADMINISTRATOR' is missing from database seed data."
            )

        normalized = normalize_email(DEMO_PLATFORM_ADMIN_EMAIL)
        existing = self._user_repo.get_by_email(session, normalized)
        if existing is not None:
            if not existing.is_active:
                raise DemoSeedConflictError(
                    f"Existing demo platform admin '{normalized}' is inactive; "
                    "refusing to reactivate or overwrite."
                )
            user = existing
            user_outcome: ActionOutcome = "REUSED"
        else:
            pw_hash = hash_password(plaintext_password, settings)
            user = self._user_repo.create(
                session,
                email=normalized,
                password_hash=pw_hash,
                display_name=DEMO_PLATFORM_ADMIN_DISPLAY_NAME,
                is_active=True,
            )
            self._audit_repo.create_event(
                session,
                action="USER_CREATED_CLI",
                entity_type="user",
                entity_id=str(user.id),
                actor_user_id=user.id,
                actor_role_code="CLI_OPERATOR",
                details={"email": user.email, "is_active": True, "demo_seed": True},
            )
            user_outcome = "CREATED"

        active_assignment = self._platform_role_repo.get_active_assignment(
            session,
            user_id=user.id,
            platform_role_id=platform_role.id,
            for_update=True,
        )
        if active_assignment is not None:
            role_outcome: ActionOutcome = "REUSED"
        else:
            assignment = self._platform_role_repo.create_assignment(
                session,
                user_id=user.id,
                platform_role_id=platform_role.id,
                assigned_by_user_id=None,
            )
            self._audit_repo.create_event(
                session,
                action="PLATFORM_ROLE_ASSIGNED",
                entity_type="user_platform_role",
                entity_id=str(assignment.id),
                actor_user_id=None,
                actor_role_code="CLI_OPERATOR",
                details={
                    "target_user_id": str(user.id),
                    "target_email": user.email,
                    "role_code": PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
                    "demo_seed": True,
                },
            )
            role_outcome = "CREATED"

        return SeedPlatformAdminSummary(
            user_id=user.id,
            email=user.email,
            display_name=user.display_name,
            role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR,
            user_outcome=user_outcome,
            role_outcome=role_outcome,
        )

    def seed_demo_platform_admin(
        self,
        session: Session,
        *,
        settings: Settings,
        password_override: str | None = None,
        dry_run: bool = False,
    ) -> DemoPlatformAdminSeedSummary:
        """Provision or reuse the dedicated dev-only PLATFORM_ADMINISTRATOR demo account."""
        self._validate_dev_demo_guard(settings, command_label="seed-demo-platform-admin")
        raw_val = (
            password_override
            if password_override is not None
            else getattr(settings, DEMO_PLATFORM_ADMIN_PASSWORD_ENV_KEY, None)
        )
        if raw_val is None or not str(raw_val).strip():
            raise DemoSeedConfigError(
                f"Missing required demo password environment variable "
                f"'{DEMO_PLATFORM_ADMIN_PASSWORD_ENV_KEY}'. Configure it in your local .env "
                "or pass --prompt-password in development."
            )
        plaintext_password = self._validate_password_value(
            env_key=DEMO_PLATFORM_ADMIN_PASSWORD_ENV_KEY,
            raw_val=raw_val,
        )

        savepoint = session.begin_nested()
        try:
            account = self._ensure_demo_platform_admin(
                session,
                plaintext_password=plaintext_password,
                settings=settings,
            )
            summary = DemoPlatformAdminSeedSummary(dry_run=dry_run, account=account)
            if dry_run:
                savepoint.rollback()
            else:
                savepoint.commit()
            return summary
        except Exception:
            if savepoint.is_active:
                savepoint.rollback()
            raise

    def _ensure_demo_user(
        self,
        session: Session,
        *,
        spec: _DemoUserSpec,
        plaintext_password: str,
        settings: Settings,
    ) -> tuple[User, ActionOutcome]:
        normalized = normalize_email(spec.email)
        existing = self._user_repo.get_by_email(session, normalized)
        if existing is not None:
            if not existing.is_active:
                raise DemoSeedConflictError(
                    f"Existing demo user '{normalized}' is inactive; "
                    "refusing to reactivate or overwrite."
                )
            return existing, "REUSED"

        pw_hash = hash_password(plaintext_password, settings)
        user = self._user_repo.create(
            session,
            email=normalized,
            password_hash=pw_hash,
            display_name=spec.display_name,
            is_active=True,
        )
        self._audit_repo.create_event(
            session,
            action="USER_CREATED_CLI",
            entity_type="user",
            entity_id=str(user.id),
            actor_user_id=user.id,
            details={"email": user.email, "is_active": True, "demo_seed": True},
        )
        return user, "CREATED"

    def _ensure_demo_project(
        self,
        session: Session,
        *,
        admin_user: User,
    ) -> tuple[Project, ActionOutcome]:
        existing = self._project_repo.get_by_name_ci(session, DEMO_PROJECT_NAME)
        if existing is not None:
            if existing.status != "ACTIVE":
                raise DemoSeedConflictError(
                    f"Existing demo project '{existing.name}' is '{existing.status}'; "
                    "cannot seed into non-active project."
                )
            return existing, "REUSED"

        project = self._project_repo.create(
            session,
            name=DEMO_PROJECT_NAME,
            description=DEMO_PROJECT_DESCRIPTION,
            created_by=admin_user.id,
        )
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=None,
            actor_role_code="CLI_OPERATOR",
            action="PROJECT_CREATED",
            entity_type="project",
            entity_id=str(project.id),
            details={
                "name": project.name,
                "status": project.status,
                "via_cli": True,
                "demo_seed": True,
            },
        )
        return project, "CREATED"

    def _ensure_contractor_and_link(
        self,
        session: Session,
        *,
        project: Project,
        contractor_name: str,
        admin_user: User,
    ) -> tuple[Contractor, ActionOutcome]:
        existing = self._contractor_repo.get_by_name_ci(session, contractor_name)
        if existing is not None:
            if existing.status != "ACTIVE":
                raise DemoSeedConflictError(
                    f"Existing contractor '{existing.name}' is '{existing.status}'; "
                    "refusing to reactivate or overwrite."
                )
            contractor = existing
            c_outcome: ActionOutcome = "REUSED"
        else:
            contractor = self._contractor_repo.create(session, name=contractor_name)
            self._audit_repo.create_event(
                session,
                project_id=project.id,
                actor_user_id=None,
                actor_role_code="CLI_OPERATOR",
                action="CONTRACTOR_CREATED",
                entity_type="contractor",
                entity_id=str(contractor.id),
                details={"name": contractor.name, "status": contractor.status, "demo_seed": True},
            )
            c_outcome = "CREATED"

        assoc = self._pc_repo.get_by_project_and_contractor(
            session,
            project_id=project.id,
            contractor_id=contractor.id,
        )
        if assoc is None:
            new_assoc = self._pc_repo.create(
                session,
                project_id=project.id,
                contractor_id=contractor.id,
                added_by_user_id=admin_user.id,
            )
            self._audit_repo.create_event(
                session,
                project_id=project.id,
                actor_user_id=None,
                actor_role_code="CLI_OPERATOR",
                action="PROJECT_CONTRACTOR_ADDED",
                entity_type="project_contractor",
                entity_id=str(new_assoc.id),
                details={
                    "contractor_id": str(contractor.id),
                    "contractor_name": contractor.name,
                    "is_active": True,
                    "via_cli": True,
                    "demo_seed": True,
                },
            )
        elif not assoc.is_active:
            raise DemoSeedConflictError(
                f"Contractor '{contractor.name}' link in project '{project.name}' is inactive; "
                "refusing to silently reactivate."
            )

        return contractor, c_outcome

    def _ensure_membership(
        self,
        session: Session,
        *,
        project: Project,
        user: User,
        role_code: RoleCode,
        contractor: Contractor | None,
    ) -> ActionOutcome:
        if role_requires_contractor(role_code) and contractor is None:
            raise DemoSeedConflictError(
                f"Role '{role_code.value}' requires an active contractor association."
            )
        if not role_requires_contractor(role_code) and contractor is not None:
            raise DemoSeedConflictError(
                f"Role '{role_code.value}' must not have a contractor association."
            )

        role = self._membership_repo.get_role_by_code(session, role_code)
        if role is None:
            raise DemoSeedConflictError(
                f"Official role '{role_code.value}' is missing from roles catalogue."
            )

        expected_cid = contractor.id if contractor else None
        active_memberships = list(
            session.scalars(
                select(UserProjectRole).where(
                    UserProjectRole.project_id == project.id,
                    UserProjectRole.user_id == user.id,
                    UserProjectRole.is_active.is_(True),
                )
            )
        )
        for active in active_memberships:
            if active.role_id != role.id:
                raise DemoSeedConflictError(
                    f"User '{user.email}' already holds a different active role in "
                    f"'{project.name}'; refusing to overwrite existing assignment."
                )

        existing = self._membership_repo.get_by_user_project_role(
            session,
            project_id=project.id,
            user_id=user.id,
            role_id=role.id,
        )
        if existing is not None:
            if not existing.is_active:
                raise DemoSeedConflictError(
                    f"Membership for '{user.email}' ({role_code.value}) is deactivated in "
                    f"'{project.name}'; refusing to silently reactivate."
                )
            if existing.contractor_id != expected_cid:
                raise DemoSeedConflictError(
                    f"Membership for '{user.email}' ({role_code.value}) is bound to a different "
                    "contractor_id; refusing to overwrite existing assignment."
                )
            return "REUSED"

        membership = self._membership_repo.create(
            session,
            user_id=user.id,
            project_id=project.id,
            role_id=role.id,
            contractor_id=expected_cid,
            assigned_by_user_id=None,
        )
        action = (
            "PROJECT_ADMIN_BOOTSTRAPPED"
            if role_code == RoleCode.PROJECT_ADMINISTRATOR
            else "PROJECT_MEMBERSHIP_ASSIGNED"
        )
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=None,
            actor_role_code="CLI_OPERATOR",
            action=action,
            entity_type="user_project_role",
            entity_id=str(membership.id),
            details={
                "target_user_id": str(user.id),
                "target_email": user.email,
                "role_code": role_code.value,
                "contractor_id": str(expected_cid) if expected_cid else None,
                "via_cli": True,
                "demo_seed": True,
            },
        )
        return "CREATED"

    def _ensure_compatibility_rules(
        self,
        session: Session,
        *,
        project: Project,
        admin_user: User,
    ) -> tuple[dict[str, ActivityType], int, int]:
        activities = self._activity_repo.list_effective_for_project(
            session, project_id=project.id, include_inactive=False
        )
        by_code = {act.code: act for act in activities}
        for required_code in ("ROAD_CUTTING", "UNDERGROUND_CABLE_INSTALLATION", "ROAD_RESTORATION"):
            if required_code not in by_code:
                raise DemoSeedConflictError(
                    f"Required global activity '{required_code}' is missing or inactive."
                )

        created_count = 0
        reused_count = 0
        for code_a, code_b, rule, reason in _COMPATIBILITY_SPECS:
            act_a = by_code[code_a]
            act_b = by_code[code_b]
            canon_a, canon_b = canonicalize_activity_pair(act_a.id, act_b.id)
            existing = self._activity_repo.get_compatibility_rule(
                session,
                project_id=project.id,
                canonical_activity_a_id=canon_a,
                canonical_activity_b_id=canon_b,
            )
            if existing is not None:
                if existing.rule != rule:
                    raise DemoSeedConflictError(
                        f"Existing compatibility rule for ({code_a}, {code_b}) is "
                        f"'{existing.rule}', conflicting with expected '{rule}'."
                    )
                reused_count += 1
                continue

            row = self._activity_repo.create_compatibility_rule(
                session,
                project_id=project.id,
                canonical_activity_a_id=canon_a,
                canonical_activity_b_id=canon_b,
                rule=rule,
                reason=reason,
                updated_by=admin_user.id,
            )
            self._audit_repo.create_event(
                session,
                project_id=project.id,
                actor_user_id=None,
                actor_role_code="CLI_OPERATOR",
                action="ACTIVITY_COMPATIBILITY_CREATED",
                entity_type="activity_compatibility",
                entity_id=str(row.id),
                details={
                    "activity_a_code": code_a,
                    "activity_b_code": code_b,
                    "rule": rule,
                    "demo_seed": True,
                },
            )
            created_count += 1

        return by_code, created_count, reused_count

    def _ensure_work_zone(
        self,
        session: Session,
        *,
        project: Project,
        admin_user: User,
        name: str,
        geojson: dict[str, Any],
    ) -> tuple[WorkZone, ActionOutcome]:
        existing = session.scalar(
            select(WorkZone).where(
                WorkZone.project_id == project.id,
                func.lower(WorkZone.name) == name.strip().lower(),
            )
        )
        if existing is not None:
            if existing.status != "ACTIVE":
                raise DemoSeedConflictError(
                    f"Existing demo work zone '{existing.name}' is '{existing.status}'; "
                    "cannot schedule packages on a non-ACTIVE zone."
                )
            return existing, "REUSED"

        validated = self._zone_repo.validate_and_normalize_geometry(
            session, geojson_dict=geojson
        )
        zone = self._zone_repo.create(
            session,
            project_id=project.id,
            name=name,
            geometry=validated.wkb_element,
            created_by=admin_user.id,
        )
        zone.status = "ACTIVE"
        session.flush()

        geom_sha = hashlib.sha256(
            json.dumps(validated.normalized_geojson, sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=None,
            actor_role_code="CLI_OPERATOR",
            action="WORK_ZONE_CREATED",
            entity_type="work_zone",
            entity_id=str(zone.id),
            details={
                "name": zone.name,
                "status": "DRAFT",
                "srid": 4326,
                "geometry_type": "MULTIPOLYGON",
                "geometry_sha256": geom_sha,
                "demo_seed": True,
            },
        )
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=None,
            actor_role_code="CLI_OPERATOR",
            action="WORK_ZONE_ACTIVATED",
            entity_type="work_zone",
            entity_id=str(zone.id),
            details={
                "before_status": "DRAFT",
                "after_status": "ACTIVE",
                "demo_seed": True,
            },
        )
        return zone, "CREATED"

    def _ensure_static_zone(
        self,
        session: Session,
        *,
        project: Project,
        admin_user: User,
        zone_code: str,
        name: str,
        locality_name: str,
        geojson: dict[str, Any],
    ) -> tuple[StaticZone, ActionOutcome]:
        existing = self._static_zone_repo.get_by_code_ci(
            session,
            project_id=project.id,
            zone_code=zone_code,
        )
        if existing is not None:
            return existing, "REUSED"

        validated = self._zone_repo.validate_and_normalize_geometry(
            session, geojson_dict=geojson
        )
        geom_sha = hashlib.sha256(
            json.dumps(validated.normalized_geojson, sort_keys=True, separators=(",", ":")).encode(
                "utf-8"
            )
        ).hexdigest()
        static_zone = self._static_zone_repo.create(
            session,
            project_id=project.id,
            zone_code=zone_code,
            name=name,
            pincode=None,
            locality_name=locality_name,
            boundary_source="DEMO_PLACEHOLDER_CHENNAI_GRID",
            is_demo_placeholder=True,
            is_active=True,
            geometry=validated.wkb_element,
            geometry_sha256=geom_sha,
            created_by=admin_user.id,
        )
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=None,
            actor_role_code="CLI_OPERATOR",
            action="STATIC_ZONE_CREATED",
            entity_type="static_zone",
            entity_id=str(static_zone.id),
            details={
                "zone_code": static_zone.zone_code,
                "name": static_zone.name,
                "boundary_source": static_zone.boundary_source,
                "is_demo_placeholder": True,
                "srid": 4326,
                "geometry_type": "MULTIPOLYGON",
                "geometry_sha256": geom_sha,
                "demo_seed": True,
            },
        )
        return static_zone, "CREATED"

    def _ensure_work_package_and_reservation(
        self,
        session: Session,
        *,
        project: Project,
        contractor: Contractor,
        zone: WorkZone,
        activity: ActivityType,
        supervisor: User,
        assigned_engineer: User | None,
        title: str,
        description: str,
        initial_status: Literal["READY_TO_START", "BLOCKED"],
        planned_start_at: datetime,
        planned_end_at: datetime,
    ) -> tuple[WorkPackage, ActionOutcome]:
        existing = session.scalar(
            select(WorkPackage).where(
                WorkPackage.project_id == project.id,
                func.lower(WorkPackage.title) == title.strip().lower(),
            )
        )
        if existing is not None:
            if (
                existing.contractor_id != contractor.id
                or existing.work_zone_id != zone.id
                or existing.activity_type_id != activity.id
                or existing.status == "CANCELLED"
            ):
                raise DemoSeedConflictError(
                    f"Existing work package '{existing.title}' conflicts with expected demo "
                    "contractor, zone, activity, or active status."
                )
            return existing, "REUSED"

        zone_wkb = session.scalar(
            select(func.ST_AsEWKB(WorkZone.geometry)).where(WorkZone.id == zone.id)
        )
        assert zone_wkb is not None
        snapshot_geom = WKBElement(bytes(zone_wkb), srid=4326)

        overlaps = self._reservation_repo.list_overlapping_confirmed_for_geometry(
            session,
            project_id=project.id,
            requested_geometry=snapshot_geom,
            requested_start_at=planned_start_at,
            requested_end_at=planned_end_at,
        )
        if overlaps:
            raise DemoSeedConflictError(
                f"Cannot create demo reservation for '{title}': overlapping CONFIRMED reservation "
                f"'{overlaps[0].work_package.title}' already exists in that zone and UTC window."
            )

        wp = self._wp_repo.create(
            session,
            project_id=project.id,
            contractor_id=contractor.id,
            work_zone_id=zone.id,
            activity_type_id=activity.id,
            assigned_engineer_id=assigned_engineer.id if assigned_engineer else None,
            title=title,
            description=description,
            status=initial_status,
            planned_start_at=planned_start_at,
            planned_end_at=planned_end_at,
            created_by=supervisor.id,
        )
        res = self._reservation_repo.create_confirmed(
            session,
            project_id=project.id,
            work_package_id=wp.id,
            work_zone_id=zone.id,
            activity_type_id=activity.id,
            reserved_geometry=snapshot_geom,
            start_at=planned_start_at,
            end_at=planned_end_at,
            created_by=supervisor.id,
        )
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=None,
            actor_role_code="CLI_OPERATOR",
            action="WORK_PACKAGE_REQUESTED",
            entity_type="work_package",
            entity_id=str(wp.id),
            details={
                "title": wp.title,
                "contractor_id": str(contractor.id),
                "work_zone_id": str(zone.id),
                "activity_code": activity.code,
                "resulting_status": initial_status,
                "demo_seed": True,
            },
        )
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=None,
            actor_role_code="CLI_OPERATOR",
            action="RESERVATION_CONFIRMED",
            entity_type="reservation",
            entity_id=str(res.id),
            details={
                "work_package_id": str(wp.id),
                "contractor_id": str(contractor.id),
                "work_zone_id": str(zone.id),
                "activity_code": activity.code,
                "demo_seed": True,
            },
        )
        return wp, "CREATED"

    def _ensure_dependency(
        self,
        session: Session,
        *,
        project: Project,
        predecessor: WorkPackage,
        successor: WorkPackage,
        admin_user: User,
    ) -> ActionOutcome:
        existing: TaskDependency | None = self._dep_repo.get_edge(
            session,
            predecessor_work_package_id=predecessor.id,
            successor_work_package_id=successor.id,
        )
        if existing is not None:
            if not existing.is_mandatory:
                raise DemoSeedConflictError(
                    "Existing demo dependency edge is optional; expected mandatory."
                )
            return "REUSED"

        edge = self._dep_repo.create_edge(
            session,
            predecessor_work_package_id=predecessor.id,
            successor_work_package_id=successor.id,
            is_mandatory=True,
            created_by=admin_user.id,
        )
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=None,
            actor_role_code="CLI_OPERATOR",
            action="TASK_DEPENDENCY_CREATED",
            entity_type="task_dependency",
            entity_id=str(edge.id),
            details={
                "predecessor_work_package_id": str(predecessor.id),
                "successor_work_package_id": str(successor.id),
                "is_mandatory": True,
                "demo_seed": True,
            },
        )
        return "CREATED"

    def seed_demo(
        self,
        session: Session,
        *,
        settings: Settings,
        dry_run: bool = False,
    ) -> DemoSeedSummary:
        """Provision or reuse the complete development demo dataset atomically."""
        passwords = self._validate_security_and_passwords(settings)

        savepoint = session.begin_nested()
        try:
            users: dict[RoleCode, tuple[User, ActionOutcome]] = {}
            for spec in _USER_SPECS:
                user, outcome = self._ensure_demo_user(
                    session,
                    spec=spec,
                    plaintext_password=passwords[spec.password_env_key],
                    settings=settings,
                )
                users[spec.role_code] = (user, outcome)

            admin_user = users[RoleCode.PROJECT_ADMINISTRATOR][0]
            supervisor_user = users[RoleCode.CONTRACTOR_SUPERVISOR][0]
            engineer_user = users[RoleCode.FIELD_ENGINEER][0]

            project, project_outcome = self._ensure_demo_project(
                session, admin_user=admin_user
            )

            for ns in (
                LOCK_NAMESPACE_MEMBERSHIP,
                LOCK_NAMESPACE_CONTRACTOR,
                LOCK_NAMESPACE_WORK_ZONE,
                LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY,
                LOCK_NAMESPACE_RESERVATION,
                LOCK_NAMESPACE_DEPENDENCY,
            ):
                acquire_project_advisory_lock(session, namespace=ns, project_id=project.id)

            alpha_c, alpha_outcome = self._ensure_contractor_and_link(
                session,
                project=project,
                contractor_name=DEMO_CONTRACTOR_ALPHA,
                admin_user=admin_user,
            )
            beta_c, beta_outcome = self._ensure_contractor_and_link(
                session,
                project=project,
                contractor_name=DEMO_CONTRACTOR_BETA,
                admin_user=admin_user,
            )
            contractors_by_name = {
                DEMO_CONTRACTOR_ALPHA: alpha_c,
                DEMO_CONTRACTOR_BETA: beta_c,
            }

            account_summaries: list[SeedAccountSummary] = []
            for spec in _USER_SPECS:
                user, u_outcome = users[spec.role_code]
                bound_contractor = (
                    contractors_by_name[spec.contractor_key] if spec.contractor_key else None
                )
                m_outcome = self._ensure_membership(
                    session,
                    project=project,
                    user=user,
                    role_code=spec.role_code,
                    contractor=bound_contractor,
                )
                account_summaries.append(
                    SeedAccountSummary(
                        user_id=user.id,
                        email=user.email,
                        display_name=user.display_name,
                        role_code=spec.role_code,
                        contractor_name=bound_contractor.name if bound_contractor else None,
                        user_outcome=u_outcome,
                        membership_outcome=m_outcome,
                    )
                )

            activities_by_code, rules_created, rules_reused = self._ensure_compatibility_rules(
                session, project=project, admin_user=admin_user
            )

            zones_by_name: dict[str, WorkZone] = {}
            zone_summaries: list[SeedItemSummary] = []
            for zone_name, zone_geojson in _ZONE_SPECS:
                zone, z_outcome = self._ensure_work_zone(
                    session,
                    project=project,
                    admin_user=admin_user,
                    name=zone_name,
                    geojson=zone_geojson,
                )
                zones_by_name[zone_name] = zone
                zone_summaries.append(
                    SeedItemSummary(
                        id=zone.id, name=zone.name, status=zone.status, outcome=z_outcome
                    )
                )

            static_zone_summaries: list[SeedItemSummary] = []
            for s_code, s_name, s_locality, s_geojson in _STATIC_DEMO_ZONE_SPECS:
                sz, sz_outcome = self._ensure_static_zone(
                    session,
                    project=project,
                    admin_user=admin_user,
                    zone_code=s_code,
                    name=s_name,
                    locality_name=s_locality,
                    geojson=s_geojson,
                )
                static_zone_summaries.append(
                    SeedItemSummary(
                        id=sz.id,
                        name=f"{sz.zone_code}: {sz.name}",
                        status="ACTIVE" if sz.is_active else "INACTIVE",
                        outcome=sz_outcome,
                    )
                )

            app_tz = resolve_zoneinfo(settings.APP_TIMEZONE)
            ist_base_day = (
                datetime.now(app_tz).replace(hour=9, minute=0, second=0, microsecond=0)
                + timedelta(days=1)
            )
            base_day = to_utc(ist_base_day, settings.APP_TIMEZONE)
            zone_a = zones_by_name["Zone A — North Arterial Corridor"]
            zone_b = zones_by_name["Zone B — East Junction Utility Bay"]

            wp1, wp1_outcome = self._ensure_work_package_and_reservation(
                session,
                project=project,
                contractor=alpha_c,
                zone=zone_a,
                activity=activities_by_code["ROAD_CUTTING"],
                supervisor=supervisor_user,
                assigned_engineer=engineer_user,
                title="Trench Excavation — North Corridor",
                description="Initial trenching along North Arterial Corridor (Zone A).",
                initial_status="READY_TO_START",
                planned_start_at=base_day,
                planned_end_at=base_day + timedelta(hours=8),
            )
            wp2, wp2_outcome = self._ensure_work_package_and_reservation(
                session,
                project=project,
                contractor=alpha_c,
                zone=zone_b,
                activity=activities_by_code["ROAD_RESTORATION"],
                supervisor=supervisor_user,
                assigned_engineer=engineer_user,
                title="Surface Reinstatement — East Junction",
                description=(
                    "Road surface restoration in Zone B with 3 mandatory photo checklist items "
                    "ready for Field Engineer upload and Quality Inspector review."
                ),
                initial_status="READY_TO_START",
                planned_start_at=base_day,
                planned_end_at=base_day + timedelta(hours=8),
            )
            wp3, wp3_outcome = self._ensure_work_package_and_reservation(
                session,
                project=project,
                contractor=beta_c,
                zone=zone_a,
                activity=activities_by_code["UNDERGROUND_CABLE_INSTALLATION"],
                supervisor=supervisor_user,
                assigned_engineer=None,
                title="Fiber Conduit Installation — North Corridor",
                description=(
                    "Blocked until Trench Excavation in Zone A is inspected and ACCEPTED."
                ),
                initial_status="BLOCKED",
                planned_start_at=base_day + timedelta(days=1),
                planned_end_at=base_day + timedelta(days=1, hours=8),
            )

            dep_outcome = self._ensure_dependency(
                session,
                project=project,
                predecessor=wp1,
                successor=wp3,
                admin_user=admin_user,
            )

            platform_admin_summary: SeedPlatformAdminSummary | None = None
            if DEMO_PLATFORM_ADMIN_PASSWORD_ENV_KEY in passwords:
                platform_admin_summary = self._ensure_demo_platform_admin(
                    session,
                    plaintext_password=passwords[DEMO_PLATFORM_ADMIN_PASSWORD_ENV_KEY],
                    settings=settings,
                )

            summary = DemoSeedSummary(
                dry_run=dry_run,
                project=SeedItemSummary(
                    id=project.id,
                    name=project.name,
                    status=project.status,
                    outcome=project_outcome,
                ),
                accounts=tuple(account_summaries),
                contractors=(
                    SeedItemSummary(
                        id=alpha_c.id,
                        name=alpha_c.name,
                        status=alpha_c.status,
                        outcome=alpha_outcome,
                    ),
                    SeedItemSummary(
                        id=beta_c.id,
                        name=beta_c.name,
                        status=beta_c.status,
                        outcome=beta_outcome,
                    ),
                ),
                compatibility_rules_created=rules_created,
                compatibility_rules_reused=rules_reused,
                work_zones=tuple(zone_summaries),
                work_packages=(
                    SeedItemSummary(
                        id=wp1.id, name=wp1.title, status=wp1.status, outcome=wp1_outcome
                    ),
                    SeedItemSummary(
                        id=wp2.id, name=wp2.title, status=wp2.status, outcome=wp2_outcome
                    ),
                    SeedItemSummary(
                        id=wp3.id, name=wp3.title, status=wp3.status, outcome=wp3_outcome
                    ),
                ),
                dependency_outcome=dep_outcome,
                platform_admin=platform_admin_summary,
                static_zones=tuple(static_zone_summaries),
            )

            if dry_run:
                savepoint.rollback()
            else:
                savepoint.commit()
            return summary
        except Exception:
            if savepoint.is_active:
                savepoint.rollback()
            raise
