"""Effective project activity catalogue, symmetric compatibility management, and resolver."""
from __future__ import annotations

import uuid

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import ProjectAuthContext
from app.db.base import utc_now
from app.db.locks import (
    LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY,
    acquire_project_advisory_lock,
)
from app.models.activity_compatibility import ActivityCompatibility
from app.models.activity_type import ActivityType
from app.models.project import Project
from app.repositories.activity_repository import ActivityRepository
from app.repositories.audit_repository import AuditRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.reservation_repository import ReservationRepository
from app.schemas.activity_compatibility import (
    ActivityCompatibilityDeleteResponse,
    ActivityCompatibilityImpactResponse,
    ActivityCompatibilityListResponse,
    ActivityCompatibilityRuleRead,
    ActivityCompatibilityUpsertRequest,
    ActivityCompatibilityUpsertResponse,
    ActivityTypeRead,
    CompatibilityResolutionResult,
    CompatibilityRuleValue,
    OverlappingReservationPairWarning,
    ProjectActivitiesListResponse,
)


def canonicalize_activity_pair(
    activity_a_id: uuid.UUID,
    activity_b_id: uuid.UUID,
) -> tuple[uuid.UUID, uuid.UUID]:
    """Return deterministic canonical ordering ``(low, high)`` matching PostgreSQL UUID order."""
    if activity_a_id.bytes <= activity_b_id.bytes:
        return activity_a_id, activity_b_id
    return activity_b_id, activity_a_id


class ActivityCompatibilityService:
    """Coordinates project activity catalogues, compatibility policy, and resolution."""

    def __init__(
        self,
        *,
        activity_repo: ActivityRepository | None = None,
        project_repo: ProjectRepository | None = None,
        audit_repo: AuditRepository | None = None,
        reservation_repo: ReservationRepository | None = None,
    ) -> None:
        self._activity_repo = activity_repo or ActivityRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._reservation_repo = reservation_repo or ReservationRepository()

    def _collect_pair_overlap_warnings(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        canonical_a_id: uuid.UUID,
        canonical_b_id: uuid.UUID,
        resulting_rule: CompatibilityRuleValue | None,
    ) -> tuple[int, list[OverlappingReservationPairWarning], str | None]:
        total_count, pair_rows = self._reservation_repo.list_confirmed_pair_overlaps(
            session,
            project_id=project_id,
            canonical_activity_a_id=canonical_a_id,
            canonical_activity_b_id=canonical_b_id,
        )
        warnings = [
            OverlappingReservationPairWarning(
                reservation_a_id=r1.id,
                work_package_a_id=r1.work_package_id,
                work_package_a_title=r1.work_package.title,
                work_zone_a_name=r1.effective_zone_name,
                activity_a_code=r1.activity_type.code,
                reservation_b_id=r2.id,
                work_package_b_id=r2.work_package_id,
                work_package_b_title=r2.work_package.title,
                work_zone_b_name=r2.effective_zone_name,
                activity_b_code=r2.activity_type.code,
                overlap_start_at=max(r1.start_at, r2.start_at),
                overlap_end_at=min(r1.end_at, r2.end_at),
            )
            for r1, r2 in pair_rows
        ]
        warning_message: str | None = None
        if total_count > 0 and resulting_rule != "COMPATIBLE":
            action_effect = (
                "Reverting this pair to unconfigured fail-closed"
                if resulting_rule is None
                else "Marking this pair INCOMPATIBLE"
            )
            warning_message = (
                f"{action_effect} leaves {total_count} existing confirmed overlapping "
                "reservation pair(s) untouched in place. Existing reservations and work packages "
                "were NOT cancelled or modified; review or cancel affected reservations manually "
                "if field separation is required. Future overlapping reservations will be blocked."
            )
        return total_count, warnings, warning_message

    @staticmethod
    def to_activity_dto(row: ActivityType) -> ActivityTypeRead:
        return ActivityTypeRead(
            id=row.id,
            code=row.code,
            name=row.name,
            description=row.description,
            scope="GLOBAL" if row.project_id is None else "PROJECT",
            project_id=row.project_id,
            is_active=row.is_active,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    @staticmethod
    def _coerce_rule(raw: str) -> CompatibilityRuleValue:
        if raw == "COMPATIBLE":
            return "COMPATIBLE"
        if raw == "INCOMPATIBLE":
            return "INCOMPATIBLE"
        raise ValueError(f"Unsupported stored compatibility rule '{raw}'.")

    @classmethod
    def to_rule_dto(cls, row: ActivityCompatibility) -> ActivityCompatibilityRuleRead:
        return ActivityCompatibilityRuleRead(
            id=row.id,
            project_id=row.project_id,
            activity_a_id=row.activity_a_id,
            activity_a_code=row.activity_a.code,
            activity_a_name=row.activity_a.name,
            activity_b_id=row.activity_b_id,
            activity_b_code=row.activity_b.code,
            activity_b_name=row.activity_b.name,
            rule=cls._coerce_rule(row.rule),
            reason=row.reason,
            updated_by=row.updated_by,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def _require_project(self, session: Session, project_id: uuid.UUID) -> Project:
        project = self._project_repo.get_by_id(session, project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return project

    def _require_writable_project(self, session: Session, project_id: uuid.UUID) -> Project:
        project = self._require_project(session, project_id)
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message=(
                    "Archived projects are read-only; activity compatibility rules "
                    "cannot be modified."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        return project

    def _require_valid_project_activity(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        activity_id: uuid.UUID,
        require_active: bool = True,
    ) -> ActivityType:
        activity = self._activity_repo.get_activity_in_project_scope(
            session,
            activity_id=activity_id,
            project_id=project_id,
        )
        if activity is None:
            # Conceal existence of activities scoped to unrelated projects.
            raise AppError(
                code="ACTIVITY_NOT_FOUND",
                message="Requested activity type was not found for this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if require_active and not activity.is_active:
            raise AppError(
                code="ACTIVITY_INACTIVE",
                message=f"Activity type '{activity.code}' is inactive and cannot be used.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        return activity

    def _validate_activity_pair(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        activity_a_id: uuid.UUID,
        activity_b_id: uuid.UUID,
        require_active: bool = True,
        require_active_b: bool | None = None,
    ) -> tuple[ActivityType, ActivityType, uuid.UUID, uuid.UUID]:
        act_a = self._require_valid_project_activity(
            session,
            project_id=project_id,
            activity_id=activity_a_id,
            require_active=require_active,
        )
        effective_require_b = require_active if require_active_b is None else require_active_b
        act_b = (
            act_a
            if activity_b_id == activity_a_id
            else self._require_valid_project_activity(
                session,
                project_id=project_id,
                activity_id=activity_b_id,
                require_active=effective_require_b,
            )
        )
        canonical_a_id, canonical_b_id = canonicalize_activity_pair(act_a.id, act_b.id)
        canonical_a = act_a if canonical_a_id == act_a.id else act_b
        canonical_b = act_b if canonical_b_id == act_b.id else act_a
        return canonical_a, canonical_b, canonical_a_id, canonical_b_id

    def list_project_activities(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        include_inactive: bool = False,
    ) -> ProjectActivitiesListResponse:
        self._require_project(session, auth.project_id)
        rows = self._activity_repo.list_effective_for_project(
            session,
            project_id=auth.project_id,
            include_inactive=include_inactive,
        )
        items = [self.to_activity_dto(row) for row in rows]
        return ProjectActivitiesListResponse(items=items, total=len(items))

    def list_compatibility_rules(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
    ) -> ActivityCompatibilityListResponse:
        self._require_project(session, auth.project_id)
        rows = self._activity_repo.list_compatibility_rules_for_project(
            session,
            project_id=auth.project_id,
        )
        items = [self.to_rule_dto(row) for row in rows]
        return ActivityCompatibilityListResponse(items=items, total=len(items))

    def assess_pair_impact(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        activity_a_id: uuid.UUID,
        activity_b_id: uuid.UUID,
    ) -> ActivityCompatibilityImpactResponse:
        """Preview existing confirmed spatial-temporal overlaps for an activity pair."""
        self._require_project(session, auth.project_id)
        canonical_a, canonical_b, canonical_a_id, canonical_b_id = (
            self._validate_activity_pair(
                session,
                project_id=auth.project_id,
                activity_a_id=activity_a_id,
                activity_b_id=activity_b_id,
                require_active=False,
            )
        )
        existing = self._activity_repo.get_compatibility_rule(
            session,
            project_id=auth.project_id,
            canonical_activity_a_id=canonical_a_id,
            canonical_activity_b_id=canonical_b_id,
        )
        current_rule = self._coerce_rule(existing.rule) if existing is not None else None
        overlap_count, overlap_warnings, _ = self._collect_pair_overlap_warnings(
            session,
            project_id=auth.project_id,
            canonical_a_id=canonical_a_id,
            canonical_b_id=canonical_b_id,
            resulting_rule=None,
        )
        warning_message: str | None = None
        if overlap_count > 0:
            warning_message = (
                f"{overlap_count} existing confirmed reservation pair(s) currently overlap in "
                "space and UTC time under this activity pair. Changing or reverting compatibility "
                "will NOT automatically modify or cancel existing reservations."
            )
        return ActivityCompatibilityImpactResponse(
            project_id=auth.project_id,
            activity_a_id=canonical_a_id,
            activity_a_code=canonical_a.code,
            activity_a_name=canonical_a.name,
            activity_b_id=canonical_b_id,
            activity_b_code=canonical_b.code,
            activity_b_name=canonical_b.name,
            current_rule=current_rule,
            overlapping_reservations_count=overlap_count,
            overlapping_reservation_warnings=overlap_warnings,
            warning_message=warning_message,
        )

    def resolve_compatibility(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        activity_a_id: uuid.UUID,
        activity_b_id: uuid.UUID,
        require_active_existing: bool = True,
        require_active_requested: bool = True,
    ) -> CompatibilityResolutionResult:
        """Resolve project-specific compatibility for a pair; fail closed when unconfigured."""
        self._require_project(session, project_id)
        _, _, canonical_a_id, canonical_b_id = self._validate_activity_pair(
            session,
            project_id=project_id,
            activity_a_id=activity_a_id,
            activity_b_id=activity_b_id,
            require_active=require_active_requested,
            require_active_b=require_active_existing,
        )
        rule_row = self._activity_repo.get_compatibility_rule(
            session,
            project_id=project_id,
            canonical_activity_a_id=canonical_a_id,
            canonical_activity_b_id=canonical_b_id,
        )
        if rule_row is None:
            return CompatibilityResolutionResult(
                project_id=project_id,
                status="ACTIVITY_RULE_UNCONFIGURED",
                is_compatible=False,
                is_configured=False,
                rule=None,
                reason_code="ACTIVITY_RULE_UNCONFIGURED",
                rule_id=None,
                canonical_activity_a_id=canonical_a_id,
                canonical_activity_b_id=canonical_b_id,
                requested_activity_a_id=activity_a_id,
                requested_activity_b_id=activity_b_id,
                reason=(
                    "No compatibility rule is configured for this activity pair "
                    "in this project."
                ),
                updated_at=None,
            )

        rule_value = self._coerce_rule(rule_row.rule)
        is_compatible = rule_value == "COMPATIBLE"
        return CompatibilityResolutionResult(
            project_id=project_id,
            status=rule_value,
            is_compatible=is_compatible,
            is_configured=True,
            rule=rule_value,
            reason_code=None if is_compatible else "ACTIVITY_INCOMPATIBILITY",
            rule_id=rule_row.id,
            canonical_activity_a_id=canonical_a_id,
            canonical_activity_b_id=canonical_b_id,
            requested_activity_a_id=activity_a_id,
            requested_activity_b_id=activity_b_id,
            reason=rule_row.reason,
            updated_at=rule_row.updated_at,
        )

    def upsert_compatibility_rule(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        activity_a_id: uuid.UUID,
        activity_b_id: uuid.UUID,
        payload: ActivityCompatibilityUpsertRequest,
        request_id: str | None = None,
    ) -> tuple[ActivityCompatibilityUpsertResponse, bool]:
        """Idempotently create or update a canonicalized compatibility rule for auth.project_id."""
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)
        canonical_a, canonical_b, canonical_a_id, canonical_b_id = (
            self._validate_activity_pair(
                session,
                project_id=auth.project_id,
                activity_a_id=activity_a_id,
                activity_b_id=activity_b_id,
                require_active=True,
            )
        )

        existing = self._activity_repo.get_compatibility_rule(
            session,
            project_id=auth.project_id,
            canonical_activity_a_id=canonical_a_id,
            canonical_activity_b_id=canonical_b_id,
            for_update=True,
        )

        if existing is None:
            created_row: ActivityCompatibility | None = None
            try:
                with session.begin_nested():
                    created_row = self._activity_repo.create_compatibility_rule(
                        session,
                        project_id=auth.project_id,
                        canonical_activity_a_id=canonical_a_id,
                        canonical_activity_b_id=canonical_b_id,
                        rule=payload.rule,
                        reason=payload.reason,
                        updated_by=auth.user_id,
                    )
            except IntegrityError:
                created_row = None
                existing = self._activity_repo.get_compatibility_rule(
                    session,
                    project_id=auth.project_id,
                    canonical_activity_a_id=canonical_a_id,
                    canonical_activity_b_id=canonical_b_id,
                    for_update=True,
                )

            if created_row is not None:
                overlap_count, overlap_warnings, warning_msg = (
                    self._collect_pair_overlap_warnings(
                        session,
                        project_id=auth.project_id,
                        canonical_a_id=canonical_a_id,
                        canonical_b_id=canonical_b_id,
                        resulting_rule=payload.rule,
                    )
                )
                self._audit_repo.create_event(
                    session,
                    project_id=auth.project_id,
                    actor_user_id=auth.user_id,
                    actor_role_code=auth.role_code.value,
                    action="ACTIVITY_COMPATIBILITY_CREATED",
                    entity_type="activity_compatibility",
                    entity_id=str(created_row.id),
                    request_id=request_id,
                    details={
                        "canonical_activity_a_id": str(canonical_a_id),
                        "canonical_activity_b_id": str(canonical_b_id),
                        "activity_a_code": canonical_a.code,
                        "activity_b_code": canonical_b.code,
                        "previous_rule": None,
                        "new_rule": payload.rule,
                        "previous_reason": None,
                        "new_reason": payload.reason,
                        "existing_overlapping_reservations_count": overlap_count,
                    },
                )
                session.commit()
                reloaded = self._activity_repo.get_compatibility_rule(
                    session,
                    project_id=auth.project_id,
                    canonical_activity_a_id=canonical_a_id,
                    canonical_activity_b_id=canonical_b_id,
                )
                assert reloaded is not None
                base_dto = self.to_rule_dto(reloaded)
                return (
                    ActivityCompatibilityUpsertResponse(
                        **base_dto.model_dump(),
                        mutation_status="CREATED",
                        overlapping_reservations_count=overlap_count,
                        overlapping_reservation_warnings=overlap_warnings,
                        warning_message=warning_msg,
                    ),
                    True,
                )

        assert existing is not None
        if existing.rule == payload.rule and existing.reason == payload.reason:
            overlap_count, overlap_warnings, warning_msg = (
                self._collect_pair_overlap_warnings(
                    session,
                    project_id=auth.project_id,
                    canonical_a_id=canonical_a_id,
                    canonical_b_id=canonical_b_id,
                    resulting_rule=payload.rule,
                )
            )
            session.commit()
            base_dto = self.to_rule_dto(existing)
            return (
                ActivityCompatibilityUpsertResponse(
                    **base_dto.model_dump(),
                    mutation_status="UNCHANGED",
                    overlapping_reservations_count=overlap_count,
                    overlapping_reservation_warnings=overlap_warnings,
                    warning_message=warning_msg,
                ),
                False,
            )

        previous_rule = existing.rule
        previous_reason = existing.reason
        existing.rule = payload.rule
        existing.reason = payload.reason
        existing.updated_by = auth.user_id
        existing.updated_at = utc_now()
        session.flush()

        overlap_count, overlap_warnings, warning_msg = (
            self._collect_pair_overlap_warnings(
                session,
                project_id=auth.project_id,
                canonical_a_id=canonical_a_id,
                canonical_b_id=canonical_b_id,
                resulting_rule=payload.rule,
            )
        )
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="ACTIVITY_COMPATIBILITY_UPDATED",
            entity_type="activity_compatibility",
            entity_id=str(existing.id),
            request_id=request_id,
            details={
                "canonical_activity_a_id": str(canonical_a_id),
                "canonical_activity_b_id": str(canonical_b_id),
                "activity_a_code": canonical_a.code,
                "activity_b_code": canonical_b.code,
                "previous_rule": previous_rule,
                "new_rule": payload.rule,
                "previous_reason": previous_reason,
                "new_reason": payload.reason,
                "existing_overlapping_reservations_count": overlap_count,
            },
        )
        session.commit()
        reloaded = self._activity_repo.get_compatibility_rule(
            session,
            project_id=auth.project_id,
            canonical_activity_a_id=canonical_a_id,
            canonical_activity_b_id=canonical_b_id,
        )
        assert reloaded is not None
        base_dto = self.to_rule_dto(reloaded)
        return (
            ActivityCompatibilityUpsertResponse(
                **base_dto.model_dump(),
                mutation_status="UPDATED",
                overlapping_reservations_count=overlap_count,
                overlapping_reservation_warnings=overlap_warnings,
                warning_message=warning_msg,
            ),
            False,
        )

    def delete_compatibility_rule(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        activity_a_id: uuid.UUID,
        activity_b_id: uuid.UUID,
        request_id: str | None = None,
    ) -> ActivityCompatibilityDeleteResponse:
        """Delete a configured project compatibility rule and append an audit event."""
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)
        canonical_a, canonical_b, canonical_a_id, canonical_b_id = (
            self._validate_activity_pair(
                session,
                project_id=auth.project_id,
                activity_a_id=activity_a_id,
                activity_b_id=activity_b_id,
                require_active=False,
            )
        )

        existing = self._activity_repo.get_compatibility_rule(
            session,
            project_id=auth.project_id,
            canonical_activity_a_id=canonical_a_id,
            canonical_activity_b_id=canonical_b_id,
            for_update=True,
        )
        if existing is None:
            raise AppError(
                code="ACTIVITY_COMPATIBILITY_NOT_FOUND",
                message="Compatibility rule was not found for this activity pair in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        deleted_id = existing.id
        previous_rule = self._coerce_rule(existing.rule)
        previous_reason = existing.reason

        overlap_count, overlap_warnings, warning_msg = (
            self._collect_pair_overlap_warnings(
                session,
                project_id=auth.project_id,
                canonical_a_id=canonical_a_id,
                canonical_b_id=canonical_b_id,
                resulting_rule=None,
            )
        )

        self._activity_repo.delete_compatibility_rule(session, existing)
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="ACTIVITY_COMPATIBILITY_DELETED",
            entity_type="activity_compatibility",
            entity_id=str(deleted_id),
            request_id=request_id,
            details={
                "canonical_activity_a_id": str(canonical_a_id),
                "canonical_activity_b_id": str(canonical_b_id),
                "activity_a_code": canonical_a.code,
                "activity_b_code": canonical_b.code,
                "previous_rule": previous_rule,
                "new_rule": None,
                "previous_reason": previous_reason,
                "new_reason": None,
                "existing_overlapping_reservations_count": overlap_count,
            },
        )
        session.commit()

        return ActivityCompatibilityDeleteResponse(
            id=deleted_id,
            project_id=auth.project_id,
            activity_a_id=canonical_a_id,
            activity_a_code=canonical_a.code,
            activity_a_name=canonical_a.name,
            activity_b_id=canonical_b_id,
            activity_b_code=canonical_b.code,
            activity_b_name=canonical_b.name,
            previous_rule=previous_rule,
            deleted=True,
            overlapping_reservations_count=overlap_count,
            overlapping_reservation_warnings=overlap_warnings,
            warning_message=warning_msg,
        )
