"""SQLAlchemy ORM model registry for InfraPulse (all 17 core tables)."""
from __future__ import annotations

from app.models.activity_compatibility import ActivityCompatibility
from app.models.activity_type import ActivityType
from app.models.ai_finding import AIFinding
from app.models.audit_event import AuditEvent
from app.models.auth_refresh_session import AuthRefreshSession
from app.models.contractor import Contractor
from app.models.evidence import Evidence
from app.models.evidence_geofence_check import EvidenceGeofenceCheck
from app.models.evidence_location import EvidenceLocation
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.human_decision import HumanDecision
from app.models.platform_role import PlatformRole
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.project_invitation import ProjectInvitation
from app.models.reservation import Reservation
from app.models.role import Role
from app.models.static_zone import StaticZone
from app.models.task_dependency import TaskDependency
from app.models.user import User
from app.models.user_platform_role import UserPlatformRole
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone

__all__ = [
    "AIFinding",
    "ActivityCompatibility",
    "ActivityType",
    "AuditEvent",
    "AuthRefreshSession",
    "Contractor",
    "Evidence",
    "EvidenceGeofenceCheck",
    "EvidenceLocation",
    "EvidenceRequirement",
    "EvidenceSubmission",
    "HumanDecision",
    "PlatformRole",
    "Project",
    "ProjectContractor",
    "ProjectInvitation",
    "Reservation",
    "Role",
    "StaticZone",
    "TaskDependency",
    "User",
    "UserPlatformRole",
    "UserProjectRole",
    "WorkPackage",
    "WorkZone",
]
