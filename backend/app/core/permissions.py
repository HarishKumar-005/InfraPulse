"""Authoritative RBAC role identifiers and permission constants (Phase 1 Day 5 expands)."""
from __future__ import annotations

from enum import StrEnum


class RoleCode(StrEnum):
    """Exact InfraPulse domain roles from docs/PRD.md and docs/ARCHITECTURE.md."""

    PROJECT_ADMINISTRATOR = "PROJECT_ADMINISTRATOR"
    CONTRACTOR_SUPERVISOR = "CONTRACTOR_SUPERVISOR"
    FIELD_ENGINEER = "FIELD_ENGINEER"
    QUALITY_INSPECTOR = "QUALITY_INSPECTOR"
