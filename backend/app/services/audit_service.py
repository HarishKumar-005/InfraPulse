"""Service layer for read-only, project-scoped Audit Trail querying and sanitization."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.audit_sanitizer import sanitize_audit_details_for_read
from app.core.permissions import (
    Permission,
    PlatformAuthContext,
    PlatformPermission,
    ProjectAuthContext,
)
from app.models.audit_event import AuditEvent
from app.repositories.audit_repository import AuditRepository
from app.schemas.audit import AuditEventListResponse, AuditEventRead

_ACTION_LABELS: dict[str, str] = {
    "PROJECT_CREATED": "Created project",
    "PROJECT_UPDATED": "Updated project metadata",
    "PROJECT_ARCHIVED": "Archived project",
    "PROJECT_ZONE_MODE_CHANGED": "Switched project zone-management mode",
    "PROJECT_ADMIN_BOOTSTRAPPED": "Bootstrapped initial project administrator",
    "PROJECT_CONTRACTOR_ADDED": "Associated contractor with project",
    "PROJECT_CONTRACTOR_REACTIVATED": "Reactivated project contractor association",
    "PROJECT_CONTRACTOR_DEACTIVATED": "Deactivated project contractor association",
    "CONTRACTOR_CREATED": "Registered contractor organisation",
    "CONTRACTOR_PROFILE_UPDATED": "Updated contractor organisation details",
    "PROJECT_MEMBERSHIP_ASSIGNED": "Assigned project member role",
    "PROJECT_MEMBERSHIP_ROLE_CHANGED": "Updated project member role",
    "PROJECT_MEMBERSHIP_CONTRACTOR_CHANGED": "Updated project member contractor binding",
    "PROJECT_MEMBERSHIP_DEACTIVATED": "Deactivated project membership",
    "PROJECT_MEMBERSHIP_REACTIVATED": "Reactivated project membership",
    "WORK_ZONE_CREATED": "Created work zone",
    "WORK_ZONE_UPDATED": "Updated work zone",
    "WORK_ZONE_ACTIVATED": "Activated work zone",
    "WORK_ZONE_SUSPENDED": "Suspended work zone",
    "WORK_ZONE_ARCHIVED": "Archived work zone",
    "STATIC_ZONE_CREATED": "Registered immutable static zone",
    "STATIC_ZONE_ACTIVATED": "Activated static zone",
    "STATIC_ZONE_DEACTIVATED": "Deactivated static zone",
    "ACTIVITY_COMPATIBILITY_CREATED": "Created activity compatibility rule",
    "ACTIVITY_COMPATIBILITY_UPDATED": "Updated activity compatibility rule",
    "ACTIVITY_COMPATIBILITY_DELETED": "Deleted activity compatibility rule",
    "WORK_PACKAGE_REQUESTED": "Submitted work package request",
    "WORK_PACKAGE_ENGINEER_ASSIGNED": "Updated Field Engineer assignment",
    "RESERVATION_CONFIRMED": "Confirmed spatial/time work-zone reservation",
    "RESERVATION_BLOCKED": "Blocked reservation request due to conflict",
    "RESERVATION_CANCELLED": "Cancelled work-zone reservation",
    "TASK_DEPENDENCY_CREATED": "Added mandatory or optional task dependency",
    "TASK_DEPENDENCY_DELETED": "Removed task dependency",
    "WORK_PACKAGE_READY_TO_START": "Work package became READY_TO_START",
    "WORK_PACKAGE_READINESS_BLOCKED": "Work package blocked by prerequisite readiness",
    "WORK_PACKAGE_STARTED": "Started work package execution",
    "WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE": "Completed work execution and awaited evidence",
    "EVIDENCE_UPLOADED": "Uploaded normalized evidence photograph",
    "WORK_PACKAGE_SUBMITTED_FOR_INSPECTION": (
        "Submitted completed evidence checklist for inspection"
    ),
    "EVIDENCE_REQUIREMENT_CREATED": "Created project evidence requirement",
    "EVIDENCE_REQUIREMENT_UPDATED": "Updated project evidence requirement",
    "EVIDENCE_REQUIREMENT_DEACTIVATED": "Deactivated project evidence requirement",
    "EVIDENCE_REQUIREMENT_REACTIVATED": "Reactivated project evidence requirement",
    "HUMAN_INSPECTION_ACCEPTED": "Quality Inspector accepted work package",
    "HUMAN_INSPECTION_REWORK_REQUIRED": "Quality Inspector requested rework",
    "WORK_PACKAGE_REOPENED_FOR_REWORK": "Reopened work package for fresh rework cycle",
    "AI_SCREENING_REQUESTED": "Requested advisory AI visual screening",
    "AI_SCREENING_COMPLETED": "Completed advisory AI visual screening",
    "AI_SCREENING_FAILED": "Advisory AI visual screening failed",
    "PLATFORM_ADMIN_BOOTSTRAPPED": "Bootstrapped initial Platform Administrator",
    "PLATFORM_ROLE_ASSIGNED": "Granted Platform Administrator privileges",
    "PLATFORM_ROLE_DEACTIVATED": "Revoked Platform Administrator privileges",
    "PLATFORM_PROJECT_ARCHIVED": "Archived project as Platform Administrator",
    "FINANCE_APPROVER_ASSIGNED": "Assigned project Finance Approver",
    "FINANCE_APPROVER_REVOKED": "Revoked project Finance Approver",
    "PAYMENT_MILESTONE_CREATED": "Created payment milestone",
    "PAYMENT_MILESTONE_UPDATED": "Updated payment milestone",
    "PAYMENT_MILESTONE_WP_LINKED": "Linked work package to payment milestone",
    "PAYMENT_MILESTONE_WP_UNLINKED": "Unlinked work package from payment milestone",
    "PAYMENT_CONTRACTUAL_VERIFIED": "Recorded milestone contractual verification",
    "PAYMENT_ELIGIBILITY_EVALUATED": "Evaluated payment milestone eligibility",
    "PAYMENT_MANUAL_HOLD_APPLIED": "Applied manual compliance hold on milestone",
    "PAYMENT_MANUAL_HOLD_CLEARED": "Cleared manual compliance hold on milestone",
    "PAYMENT_AUTHORIZATION_REQUESTED": "Requested internal milestone authorization",
    "PAYMENT_AUTHORIZATION_BLOCKED_HELD": "Blocked authorization and placed milestone on hold",
    "PAYMENT_MILESTONE_AUTHORIZED": "Authorized payment milestone (non-settlement)",
    "PAYMENT_MILESTONE_CANCELLED": "Cancelled payment milestone",
    "PROJECT_ADMIN_INVITATION_CREATED": "Issued Project Administrator invitation",
    "PROJECT_ADMIN_INVITATION_REVOKED": "Revoked Project Administrator invitation",
    "PROJECT_ADMIN_INVITATION_ACCEPTED": "Accepted Project Administrator invitation",
    "INVITED_USER_REGISTERED": "Registered invited operator account",
}


def _safe_uuid(raw: Any) -> uuid.UUID | None:
    if raw is None:
        return None
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError):
        return None


def _safe_str(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    return text if text else None


def _coerce_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise AppError(
            code="TIMEZONE_REQUIRED",
            message="Filter timestamps must include a timezone offset or trailing 'Z' (UTC).",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return dt.astimezone(UTC)


def _extract_reason(details: dict[str, Any]) -> str | None:
    for key in ("reason", "engineer_note", "comments"):
        val = _safe_str(details.get(key))
        if val:
            return val
    rework_reasons = details.get("rework_reasons")
    if isinstance(rework_reasons, list) and rework_reasons:
        cleaned = [str(item).strip() for item in rework_reasons if str(item).strip()]
        if cleaned:
            return "; ".join(cleaned)
    return None


def _build_summary(event: AuditEvent, details: dict[str, Any]) -> str:
    base = _ACTION_LABELS.get(event.action, f"Recorded {event.action}")
    prev_status = _safe_str(details.get("previous_status")) or _safe_str(
        details.get("previous_work_package_status")
    )
    new_status = (
        _safe_str(details.get("new_status"))
        or _safe_str(details.get("resulting_status"))
        or _safe_str(details.get("new_work_package_status"))
    )
    sub_num = details.get("submission_number")
    new_sub_num = details.get("new_submission_number")
    prev_sub_num = details.get("previous_submission_number")
    suffix_parts: list[str] = []
    if prev_status and new_status:
        suffix_parts.append(f"{prev_status} → {new_status}")
    elif new_status:
        suffix_parts.append(f"→ {new_status}")
    if isinstance(prev_sub_num, int) and isinstance(new_sub_num, int):
        suffix_parts.append(f"Submission #{prev_sub_num} → #{new_sub_num}")
    elif isinstance(sub_num, int):
        suffix_parts.append(f"Submission #{sub_num}")
    req_code = _safe_str(details.get("requirement_code"))
    if req_code:
        suffix_parts.append(req_code)
    if event.action == "WORK_PACKAGE_ENGINEER_ASSIGNED":
        new_eng = _safe_str(details.get("new_assigned_engineer_name"))
        suffix_parts.append(f"Engineer: {new_eng or 'Unassigned'}")
    if not suffix_parts:
        return base
    return f"{base} ({' · '.join(suffix_parts)})"


class AuditService:
    """Authorized read-only querying and DTO mapping for project AuditEvent records."""

    def __init__(self, *, audit_repo: AuditRepository | None = None) -> None:
        self._audit_repo = audit_repo or AuditRepository()

    def list_project_audit_events(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID | None = None,
        action: str | None = None,
        actor_id: uuid.UUID | None = None,
        submission_id: uuid.UUID | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> AuditEventListResponse:
        if Permission.AUDIT_READ not in auth.permissions:
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing required permission 'audit:read' for this project.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        clean_action = action.strip() if action and action.strip() else None
        utc_start = _coerce_utc(start_date)
        utc_end = _coerce_utc(end_date)
        if utc_start is not None and utc_end is not None and utc_start > utc_end:
            raise AppError(
                code="INVALID_DATE_RANGE",
                message="'start_date' must be earlier than or equal to 'end_date'.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        rows, total = self._audit_repo.list_project_events(
            session,
            project_id=auth.project_id,
            work_package_id=work_package_id,
            action=clean_action,
            actor_id=actor_id,
            submission_id=submission_id,
            start_date=utc_start,
            end_date=utc_end,
            limit=limit,
            offset=offset,
        )
        available_actions = self._audit_repo.list_distinct_project_actions(
            session,
            project_id=auth.project_id,
        )

        items = [self._to_dto(event) for event in rows]
        return AuditEventListResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            available_actions=available_actions,
        )

    def list_platform_audit_events(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        scope: str = "ALL",
        project_id: uuid.UUID | None = None,
        action: str | None = None,
        actor_id: uuid.UUID | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> AuditEventListResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_AUDIT_READ):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing required platform permission 'platform:audit:read'.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        clean_action = action.strip() if action and action.strip() else None
        utc_start = _coerce_utc(start_date)
        utc_end = _coerce_utc(end_date)
        if utc_start is not None and utc_end is not None and utc_start > utc_end:
            raise AppError(
                code="INVALID_DATE_RANGE",
                message="'start_date' must be earlier than or equal to 'end_date'.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        rows, total = self._audit_repo.list_platform_events(
            session,
            scope=scope,
            project_id=project_id,
            action=clean_action,
            actor_id=actor_id,
            start_date=utc_start,
            end_date=utc_end,
            limit=limit,
            offset=offset,
        )
        available_actions = self._audit_repo.list_distinct_platform_actions(session)
        items = [self._to_dto(event) for event in rows]
        return AuditEventListResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
            available_actions=available_actions,
        )

    @staticmethod
    def _to_dto(event: AuditEvent) -> AuditEventRead:
        safe_details = sanitize_audit_details_for_read(event.details_json)
        wp_uuid = (
            _safe_uuid(event.entity_id)
            if event.entity_type == "work_package"
            else _safe_uuid(safe_details.get("work_package_id"))
            or _safe_uuid(safe_details.get("successor_work_package_id"))
        )
        sub_uuid = (
            _safe_uuid(event.entity_id)
            if event.entity_type == "evidence_submission"
            else _safe_uuid(safe_details.get("submission_id"))
            or _safe_uuid(safe_details.get("new_submission_id"))
            or _safe_uuid(safe_details.get("previous_submission_id"))
        )
        decision_uuid = _safe_uuid(safe_details.get("human_decision_id"))
        prev_status = _safe_str(safe_details.get("previous_status")) or _safe_str(
            safe_details.get("previous_work_package_status")
        )
        new_status = (
            _safe_str(safe_details.get("new_status"))
            or _safe_str(safe_details.get("resulting_status"))
            or _safe_str(safe_details.get("new_work_package_status"))
        )
        actor = event.actor
        actor_display_name = actor.display_name if actor is not None else None

        return AuditEventRead(
            id=event.id,
            project_id=event.project_id,
            actor_user_id=event.actor_user_id,
            actor_display_name=actor_display_name,
            actor_role_code=event.actor_role_code,
            action=event.action,
            entity_type=event.entity_type,
            entity_id=event.entity_id,
            occurred_at=event.occurred_at,
            request_id=event.request_id,
            work_package_id=wp_uuid,
            submission_id=sub_uuid,
            human_decision_id=decision_uuid,
            previous_status=prev_status,
            new_status=new_status,
            reason=_extract_reason(safe_details),
            summary=_build_summary(event, safe_details),
            details=safe_details,
        )
