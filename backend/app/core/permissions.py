"""Centralized RBAC roles, permissions registry, and project-scoped auth context."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum


class RoleCode(StrEnum):
    """Exact five official InfraPulse project role codes."""

    PROJECT_ADMINISTRATOR = "PROJECT_ADMINISTRATOR"
    CONTRACTOR_SUPERVISOR = "CONTRACTOR_SUPERVISOR"
    FIELD_ENGINEER = "FIELD_ENGINEER"
    QUALITY_INSPECTOR = "QUALITY_INSPECTOR"
    FINANCE_APPROVER = "FINANCE_APPROVER"


class PlatformRoleCode(StrEnum):
    """Installation-wide administrative roles, strictly separate from project roles."""

    PLATFORM_ADMINISTRATOR = "PLATFORM_ADMINISTRATOR"


class PlatformPermission(StrEnum):
    """Platform-wide capabilities granted strictly to explicit platform role holders."""

    PLATFORM_PROJECT_LIST = "platform:project:list"
    PLATFORM_PROJECT_CREATE = "platform:project:create"
    PLATFORM_PROJECT_MANAGE = "platform:project:manage"
    PLATFORM_ADMIN_MANAGE = "platform:admin:manage"
    PLATFORM_AUDIT_READ = "platform:audit:read"


class Permission(StrEnum):
    """Documented granular capability identifiers evaluated against project roles."""

    PROJECT_READ = "project:read"
    PROJECT_MANAGE = "project:manage"
    MEMBERSHIP_READ = "membership:read"
    MEMBERSHIP_MANAGE = "membership:manage"
    CONTRACTOR_READ = "contractor:read"
    WORK_ZONE_READ = "work_zone:read"
    WORK_ZONE_MANAGE = "work_zone:manage"
    WORK_PACKAGE_READ = "work_package:read"
    WORK_PACKAGE_MANAGE = "work_package:manage"
    RESERVATION_READ = "reservation:read"
    RESERVATION_MANAGE = "reservation:manage"
    EVIDENCE_READ = "evidence:read"
    EVIDENCE_SUBMIT = "evidence:submit"
    INSPECTION_READ = "inspection:read"
    INSPECTION_DECIDE = "inspection:decide"
    AI_SCREENING_RUN = "ai_screening:run"
    AUDIT_READ = "audit:read"
    PAYMENT_READ = "payment:read"
    PAYMENT_MANAGE = "payment:manage"
    PAYMENT_EVALUATE = "payment:evaluate"
    PAYMENT_REQUEST_AUTH = "payment:request_auth"
    PAYMENT_AUTHORIZE = "payment:authorize"
    PAYMENT_CANCEL = "payment:cancel"
    PAYMENT_HOLD = "payment:hold"


CONTRACTOR_SCOPED_ROLES: frozenset[RoleCode] = frozenset(
    {
        RoleCode.CONTRACTOR_SUPERVISOR,
        RoleCode.FIELD_ENGINEER,
    }
)

PROJECT_WIDE_ROLES: frozenset[RoleCode] = frozenset(
    {
        RoleCode.PROJECT_ADMINISTRATOR,
        RoleCode.QUALITY_INSPECTOR,
        RoleCode.FINANCE_APPROVER,
    }
)

ALL_PERMISSIONS: frozenset[Permission] = frozenset(Permission)

# Single authoritative role-to-permission mapping.
# Domain invariants enforced here:
# - Only PROJECT_ADMINISTRATOR can manage project config and project memberships.
# - Only QUALITY_INSPECTOR holds inspection:decide (human ACCEPTED / REWORK_REQUIRED).
# - QUALITY_INSPECTOR holds zero payment permissions (financially insulated by default).
# - Contractor roles (CONTRACTOR_SUPERVISOR, FIELD_ENGINEER) require contractor scoping
#   and never hold admin, configuration, or human inspection decision permissions.
# - CONTRACTOR_SUPERVISOR holds PAYMENT_READ and PAYMENT_REQUEST_AUTH only (no PAYMENT_EVALUATE).
# - FIELD_ENGINEER holds zero payment permissions.
# - FINANCE_APPROVER holds restricted PROJECT_READ plus PAYMENT_READ, PAYMENT_EVALUATE,
#   PAYMENT_AUTHORIZE, PAYMENT_CANCEL, and PAYMENT_HOLD only — strictly NO PAYMENT_MANAGE,
#   NO PAYMENT_REQUEST_AUTH, and NO unrestricted project-wide operational read permissions.
ROLE_PERMISSIONS: dict[RoleCode, frozenset[Permission]] = {
    RoleCode.PROJECT_ADMINISTRATOR: frozenset(
        {
            Permission.PROJECT_READ,
            Permission.PROJECT_MANAGE,
            Permission.MEMBERSHIP_READ,
            Permission.MEMBERSHIP_MANAGE,
            Permission.CONTRACTOR_READ,
            Permission.WORK_ZONE_READ,
            Permission.WORK_ZONE_MANAGE,
            Permission.WORK_PACKAGE_READ,
            Permission.WORK_PACKAGE_MANAGE,
            Permission.RESERVATION_READ,
            Permission.RESERVATION_MANAGE,
            Permission.EVIDENCE_READ,
            Permission.EVIDENCE_SUBMIT,
            Permission.INSPECTION_READ,
            Permission.AI_SCREENING_RUN,
            Permission.AUDIT_READ,
            Permission.PAYMENT_READ,
            Permission.PAYMENT_MANAGE,
            Permission.PAYMENT_EVALUATE,
            Permission.PAYMENT_CANCEL,
            Permission.PAYMENT_HOLD,
        }
    ),
    RoleCode.CONTRACTOR_SUPERVISOR: frozenset(
        {
            Permission.PROJECT_READ,
            Permission.CONTRACTOR_READ,
            Permission.WORK_ZONE_READ,
            Permission.WORK_PACKAGE_READ,
            Permission.WORK_PACKAGE_MANAGE,
            Permission.RESERVATION_READ,
            Permission.RESERVATION_MANAGE,
            Permission.EVIDENCE_READ,
            Permission.EVIDENCE_SUBMIT,
            Permission.PAYMENT_READ,
            Permission.PAYMENT_REQUEST_AUTH,
        }
    ),
    RoleCode.FIELD_ENGINEER: frozenset(
        {
            Permission.PROJECT_READ,
            Permission.CONTRACTOR_READ,
            Permission.WORK_ZONE_READ,
            Permission.WORK_PACKAGE_READ,
            Permission.RESERVATION_READ,
            Permission.EVIDENCE_READ,
            Permission.EVIDENCE_SUBMIT,
        }
    ),
    RoleCode.QUALITY_INSPECTOR: frozenset(
        {
            Permission.PROJECT_READ,
            Permission.CONTRACTOR_READ,
            Permission.WORK_ZONE_READ,
            Permission.WORK_PACKAGE_READ,
            Permission.RESERVATION_READ,
            Permission.EVIDENCE_READ,
            Permission.INSPECTION_READ,
            Permission.INSPECTION_DECIDE,
            Permission.AI_SCREENING_RUN,
            Permission.AUDIT_READ,
        }
    ),
    RoleCode.FINANCE_APPROVER: frozenset(
        {
            Permission.PROJECT_READ,
            Permission.PAYMENT_READ,
            Permission.PAYMENT_EVALUATE,
            Permission.PAYMENT_AUTHORIZE,
            Permission.PAYMENT_CANCEL,
            Permission.PAYMENT_HOLD,
        }
    ),
}


def parse_role_code(raw: RoleCode | str) -> RoleCode:
    """Validate and coerce a role code string into RoleCode."""
    if isinstance(raw, RoleCode):
        return raw
    try:
        return RoleCode(raw.strip())
    except ValueError as exc:
        valid = ", ".join(r.value for r in RoleCode)
        raise ValueError(f"Unsupported role code '{raw}'. Expected one of: {valid}.") from exc


def get_role_permissions(role_code: RoleCode | str) -> frozenset[Permission]:
    """Return the immutable permission set granted to a role."""
    resolved = parse_role_code(role_code)
    return ROLE_PERMISSIONS[resolved]


def role_has_permission(role_code: RoleCode | str, permission: Permission) -> bool:
    """Check whether a role grants a specific capability."""
    return permission in get_role_permissions(role_code)


def role_requires_contractor(role_code: RoleCode | str) -> bool:
    """Return True when the role must be bound to an active contractor organisation."""
    return parse_role_code(role_code) in CONTRACTOR_SCOPED_ROLES


@dataclass(frozen=True)
class ProjectMembershipGrant:
    """Validated active project membership snapshot resolved from PostgreSQL."""

    membership_id: uuid.UUID
    project_id: uuid.UUID
    role_code: RoleCode
    contractor_id: uuid.UUID | None
    permissions: frozenset[Permission]


@dataclass(frozen=True)
class ProjectAuthContext:
    """Server-resolved project authorization context for a single request.

    Never construct from client-supplied claims; always populate from active
    ``users`` + ``user_project_roles`` + ``roles`` + ``projects`` database rows.
    """

    user_id: uuid.UUID
    user_email: str
    user_display_name: str
    project_id: uuid.UUID
    project_status: str
    membership_id: uuid.UUID
    role_code: RoleCode
    contractor_id: uuid.UUID | None
    permissions: frozenset[Permission]
    grants: tuple[ProjectMembershipGrant, ...] = ()

    def has_permission(self, permission: Permission) -> bool:
        return permission in self.permissions

    @property
    def is_contractor_scoped(self) -> bool:
        return self.role_code in CONTRACTOR_SCOPED_ROLES


PLATFORM_ROLE_PERMISSIONS: dict[PlatformRoleCode, frozenset[PlatformPermission]] = {
    PlatformRoleCode.PLATFORM_ADMINISTRATOR: frozenset(PlatformPermission),
}


def parse_platform_role_code(raw: PlatformRoleCode | str) -> PlatformRoleCode:
    """Validate and coerce a platform role code string into PlatformRoleCode."""
    if isinstance(raw, PlatformRoleCode):
        return raw
    try:
        return PlatformRoleCode(raw.strip())
    except ValueError as exc:
        valid = ", ".join(r.value for r in PlatformRoleCode)
        raise ValueError(
            f"Unsupported platform role code '{raw}'. Expected one of: {valid}."
        ) from exc


def get_platform_role_permissions(
    role_code: PlatformRoleCode | str,
) -> frozenset[PlatformPermission]:
    """Return immutable platform permissions granted to a platform role."""
    return PLATFORM_ROLE_PERMISSIONS[parse_platform_role_code(role_code)]


@dataclass(frozen=True)
class PlatformAuthContext:
    """Server-resolved platform authorization context backed by user_platform_roles."""

    user_id: uuid.UUID
    user_email: str
    user_display_name: str
    platform_roles: tuple[PlatformRoleCode, ...]
    permissions: frozenset[PlatformPermission]

    def has_permission(self, permission: PlatformPermission) -> bool:
        return permission in self.permissions
