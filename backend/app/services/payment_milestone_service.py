"""Domain service for Payment Phase 1 milestones, eligibility, holds, and authorization.

Strict invariants enforced here:
- Non-custodial, non-settlement internal authorization workflow only.
- Indian Rupees (``INR``) only, exact ``Decimal`` arithmetic (never ``float``).
- ``ai_findings`` is NEVER queried or imported; AI never influences eligibility.
- Reuses ``resolve_submission_checklist_specs()`` from ``evidence_service.py``.
- Acquires transaction locks strictly in order ``2001 -> 2002 -> 2004``.
- Pre-authorization revalidation failure commits ``HELD`` + events before raising ``409``.
- Least-privilege milestone-scoped detail & evidence access (zero financial leakage).
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, cast

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import Permission, ProjectAuthContext, RoleCode
from app.db.base import utc_now
from app.db.locks import (
    LOCK_NAMESPACE_DEPENDENCY,
    LOCK_NAMESPACE_PAYMENT,
    LOCK_NAMESPACE_RESERVATION,
    acquire_project_advisory_lock,
)
from app.models.evidence import Evidence
from app.models.evidence_submission import EvidenceSubmission
from app.models.human_decision import HumanDecision
from app.models.payment_authorization_event import PaymentAuthorizationEvent
from app.models.payment_milestone import PaymentMilestone
from app.models.payment_milestone_work_package import PaymentMilestoneWorkPackage
from app.models.work_package import WorkPackage
from app.repositories.audit_repository import AuditRepository
from app.repositories.contractor_repository import ContractorRepository
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.human_decision_repository import HumanDecisionRepository
from app.repositories.payment_milestone_repository import PaymentMilestoneRepository
from app.repositories.project_contractor_repository import ProjectContractorRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.work_package_repository import WorkPackageRepository
from app.schemas.payment_milestone import (
    INR_CURRENCY_CODE,
    INR_DISPLAY_METADATA,
    AuthorizeMilestonePayload,
    CancelMilestoneRequest,
    ContractualVerificationRequest,
    GeofenceAdvisorySummaryRead,
    GeofenceAdvisoryWarningItem,
    ManualHoldRequest,
    MilestoneEvidenceItemRead,
    MilestoneHumanDecisionSummaryRead,
    MilestoneLinkedWorkPackageRead,
    PaymentAuthorizationEventRead,
    PaymentAuthorizationEventType,
    PaymentContractorSummaryRead,
    PaymentHoldDetailRead,
    PaymentHoldReasonCode,
    PaymentMilestoneCreateRequest,
    PaymentMilestoneDetailResponse,
    PaymentMilestoneEvaluationResponse,
    PaymentMilestoneListResponse,
    PaymentMilestoneRead,
    PaymentMilestoneStatus,
    PaymentMilestoneTransitionResponse,
    PaymentMilestoneUpdateRequest,
    PaymentMilestoneWorkPackageLinkRequest,
    RequestAuthorizationPayload,
)
from app.services.authorization_service import AuthorizationService
from app.services.evidence_service import EvidenceService, resolve_submission_checklist_specs

WARNING_GEOFENCE_STATUSES: frozenset[str] = frozenset(
    {"OUTSIDE_ZONE", "LOW_ACCURACY", "BOUNDARY_UNCERTAIN"}
)
LOCKED_TERM_STATUSES: frozenset[str] = frozenset(
    {"AUTHORIZATION_REQUESTED", "AUTHORIZED", "CANCELLED"}
)
TERMINAL_STATUSES: frozenset[str] = frozenset({"AUTHORIZED", "CANCELLED"})


def _canonical_payload_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _format_decimal_snapshot(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return f"{value.quantize(Decimal('0.01')):.2f}"


def _empty_geofence_summary() -> GeofenceAdvisorySummaryRead:
    return GeofenceAdvisorySummaryRead(
        has_geofence_advisory_warning=False,
        warning_count=0,
        checked_evidence_count=0,
        unchecked_evidence_count=0,
        status_counts={},
        warnings=[],
        advisory_only=True,
    )


def _require_idempotency_key(raw_key: str | None) -> str:
    if raw_key is None:
        raise AppError(
            code="IDEMPOTENCY_KEY_REQUIRED",
            message="Header 'Idempotency-Key' is required for this operation.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    cleaned = raw_key.strip()
    if not cleaned or len(cleaned) > 128:
        raise AppError(
            code="IDEMPOTENCY_KEY_INVALID",
            message="Header 'Idempotency-Key' must be between 1 and 128 non-blank characters.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return cleaned


@dataclass(frozen=True)
class _PackageEvaluationResult:
    binding: PaymentMilestoneWorkPackage
    wp: WorkPackage
    latest_decision: HumanDecision | None
    accepted_submission: EvidenceSubmission | None
    evidence_items: list[Evidence]
    hold_issues: list[PaymentHoldDetailRead]


@dataclass(frozen=True)
class _EligibilityEvaluation:
    eligible: bool
    hold_reason_codes: list[str]
    hold_details: list[PaymentHoldDetailRead]
    geofence_summary: GeofenceAdvisorySummaryRead
    package_results: list[_PackageEvaluationResult]


class PaymentMilestoneService:
    """Orchestrates Payment Phase 1 milestone CRUD, eligibility, holds, and authorization."""

    def __init__(
        self,
        *,
        payment_repo: PaymentMilestoneRepository | None = None,
        project_repo: ProjectRepository | None = None,
        contractor_repo: ContractorRepository | None = None,
        pc_repo: ProjectContractorRepository | None = None,
        work_package_repo: WorkPackageRepository | None = None,
        evidence_repo: EvidenceRepository | None = None,
        decision_repo: HumanDecisionRepository | None = None,
        audit_repo: AuditRepository | None = None,
        authz_service: AuthorizationService | None = None,
    ) -> None:
        self._payment_repo = payment_repo or PaymentMilestoneRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._contractor_repo = contractor_repo or ContractorRepository()
        self._pc_repo = pc_repo or ProjectContractorRepository()
        self._work_package_repo = work_package_repo or WorkPackageRepository()
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._decision_repo = decision_repo or HumanDecisionRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._authz_service = authz_service or AuthorizationService()

    @staticmethod
    def _acquire_locks(session: Session, *, project_id: uuid.UUID) -> None:
        """Acquire canonical payment lock order: 2001 -> 2002 -> 2004 (never 2003)."""
        acquire_project_advisory_lock(
            session, namespace=LOCK_NAMESPACE_RESERVATION, project_id=project_id
        )
        acquire_project_advisory_lock(
            session, namespace=LOCK_NAMESPACE_DEPENDENCY, project_id=project_id
        )
        acquire_project_advisory_lock(
            session, namespace=LOCK_NAMESPACE_PAYMENT, project_id=project_id
        )
        session.expire_all()

    @staticmethod
    def _require_permission(auth: ProjectAuthContext, permission: Permission) -> None:
        if not auth.has_permission(permission):
            raise AppError(
                code="PERMISSION_DENIED",
                message=f"Missing required permission '{permission.value}' for this project.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    @staticmethod
    def _require_role(auth: ProjectAuthContext, *roles: RoleCode) -> None:
        if auth.role_code not in roles:
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message="Your project role does not permit this payment operation.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    def _require_active_project(self, session: Session, *, project_id: uuid.UUID) -> Any:
        project = self._project_repo.get_by_id(session, project_id, for_share=True)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; payment mutations are prohibited.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return project

    def _load_scoped_milestone(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        for_update: bool = False,
    ) -> PaymentMilestone:
        milestone = self._payment_repo.get_by_id_in_project(
            session,
            milestone_id=milestone_id,
            project_id=auth.project_id,
            for_update=for_update,
        )
        if milestone is None:
            raise AppError(
                code="MILESTONE_NOT_FOUND",
                message="Payment milestone was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        self._authz_service.enforce_contractor_scope(
            auth,
            resource_project_id=milestone.project_id,
            resource_contractor_id=milestone.contractor_id,
        )
        return milestone

    @staticmethod
    def _to_milestone_dto(
        milestone: PaymentMilestone,
        *,
        active_wp_count: int,
    ) -> PaymentMilestoneRead:
        hold_details = [
            PaymentHoldDetailRead(
                code=cast(PaymentHoldReasonCode, item["code"]),
                message=str(item["message"]),
                work_package_id=(
                    uuid.UUID(str(item["work_package_id"]))
                    if item.get("work_package_id") is not None
                    else None
                ),
            )
            for item in (milestone.hold_details_json or [])
        ]
        contractor_name = (
            milestone.contractor.name if milestone.contractor is not None else "Unknown contractor"
        )
        has_inr = milestone.amount is not None and milestone.currency_code == INR_CURRENCY_CODE
        return PaymentMilestoneRead(
            id=milestone.id,
            project_id=milestone.project_id,
            contractor_id=milestone.contractor_id,
            contractor_name=contractor_name,
            milestone_code=milestone.milestone_code,
            title=milestone.title,
            description=milestone.description,
            contract_reference=milestone.contract_reference,
            amount=milestone.amount,
            currency_code=milestone.currency_code,
            currency_display=INR_DISPLAY_METADATA if has_inr else None,
            amount_configured=has_inr,
            status=cast(PaymentMilestoneStatus, milestone.status),
            is_internal_authorization_only=True,
            hold_reason_codes=list(milestone.hold_reason_codes_json or []),
            hold_details=hold_details,
            manual_hold_active=milestone.manual_hold_active,
            manual_hold_reason=milestone.manual_hold_reason,
            manual_hold_by=milestone.manual_hold_by,
            manual_hold_at=milestone.manual_hold_at,
            contractual_conditions_met=milestone.contractual_conditions_met,
            contractual_verified_by=milestone.contractual_verified_by,
            contractual_verified_at=milestone.contractual_verified_at,
            contractual_verification_notes=milestone.contractual_verification_notes,
            last_evaluated_at=milestone.last_evaluated_at,
            requested_by=milestone.requested_by,
            requested_at=milestone.requested_at,
            authorized_by=milestone.authorized_by,
            authorized_at=milestone.authorized_at,
            geofence_warning_acknowledged=milestone.geofence_warning_acknowledged,
            geofence_warning_acknowledged_by=milestone.geofence_warning_acknowledged_by,
            geofence_warning_acknowledged_at=milestone.geofence_warning_acknowledged_at,
            cancellation_reason=milestone.cancellation_reason,
            cancelled_by=milestone.cancelled_by,
            cancelled_at=milestone.cancelled_at,
            active_work_package_count=active_wp_count,
            version=milestone.version,
            created_by=milestone.created_by,
            created_at=milestone.created_at,
            updated_at=milestone.updated_at,
        )

    @staticmethod
    def _to_event_dto(ev: PaymentAuthorizationEvent) -> PaymentAuthorizationEventRead:
        actor = getattr(ev, "actor", None)
        return PaymentAuthorizationEventRead(
            id=ev.id,
            milestone_id=ev.milestone_id,
            project_id=ev.project_id,
            event_type=cast(PaymentAuthorizationEventType, ev.event_type),
            previous_status=(
                cast(PaymentMilestoneStatus, ev.previous_status)
                if ev.previous_status is not None
                else None
            ),
            new_status=cast(PaymentMilestoneStatus, ev.new_status),
            actor_user_id=ev.actor_user_id,
            actor_display_name=actor.display_name if actor is not None else None,
            actor_role_code=ev.actor_role_code,
            idempotency_key=ev.idempotency_key,
            amount_snapshot=ev.amount_snapshot,
            currency_code_snapshot=ev.currency_code_snapshot,
            contract_reference_snapshot=ev.contract_reference_snapshot,
            hold_reason_codes=list(ev.hold_reason_codes_json or []),
            previous_manual_hold_active=ev.previous_manual_hold_active,
            new_manual_hold_active=ev.new_manual_hold_active,
            geofence_warning_acknowledged=ev.geofence_warning_acknowledged,
            geofence_warning_acknowledged_by=ev.geofence_warning_acknowledged_by,
            geofence_warning_acknowledged_at=ev.geofence_warning_acknowledged_at,
            geofence_advisory_summary=dict(ev.geofence_advisory_summary_json or {}),
            notes=ev.notes,
            occurred_at=ev.occurred_at,
            request_id=ev.request_id,
        )

    def _audit_details_base(
        self,
        milestone: PaymentMilestone,
        *,
        previous_status: str | None,
        new_status: str,
        hold_reason_codes: list[str],
        reason: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        details: dict[str, Any] = {
            "milestone_id": str(milestone.id),
            "milestone_code": milestone.milestone_code,
            "contractor_id": str(milestone.contractor_id),
            "previous_status": previous_status,
            "new_status": new_status,
            "amount_snapshot": _format_decimal_snapshot(milestone.amount),
            "currency_code_snapshot": milestone.currency_code,
            "contract_reference_snapshot": milestone.contract_reference,
            "hold_reason_codes": list(hold_reason_codes),
        }
        if reason is not None:
            details["reason"] = reason
        if extra:
            details.update(extra)
        return details

    def _evaluate_milestone_rules(
        self,
        session: Session,
        *,
        milestone: PaymentMilestone,
        project_status: str,
        include_inactive_bindings: bool = False,
    ) -> _EligibilityEvaluation:
        """Deterministic eligibility engine (ZERO ai_findings queries)."""
        hold_details: list[PaymentHoldDetailRead] = []
        ordered_codes: list[str] = []

        def add_hold(
            code: PaymentHoldReasonCode,
            message: str,
            wp_id: uuid.UUID | None = None,
        ) -> None:
            hold_details.append(
                PaymentHoldDetailRead(code=code, message=message, work_package_id=wp_id)
            )
            if code not in ordered_codes:
                ordered_codes.append(code)

        # 1. Active project
        if project_status != "ACTIVE":
            add_hold(
                "PROJECT_ARCHIVED",
                "Project is archived; payment milestone cannot proceed.",
            )

        # 2. Active mandatory linked Work Packages
        all_bindings = self._payment_repo.list_bindings(
            session,
            milestone_id=milestone.id,
            include_inactive=include_inactive_bindings,
        )
        active_bindings = [b for b in all_bindings if b.is_active]
        if not active_bindings:
            add_hold(
                "NO_LINKED_WORK_PACKAGES",
                "At least one mandatory Work Package must be linked to this milestone.",
            )

        # 3-6. Per-Work-Package acceptance, frozen snapshot, checklist completeness, and rework
        geofence_warnings: list[GeofenceAdvisoryWarningItem] = []
        status_counts: dict[str, int] = {}
        checked_evidence_count = 0
        unchecked_evidence_count = 0
        package_results: list[_PackageEvaluationResult] = []

        for binding in all_bindings:
            wp = binding.work_package
            pkg_issues: list[PaymentHoldDetailRead] = []
            latest_decision = self._decision_repo.get_latest_for_work_package(
                session, work_package_id=wp.id
            )
            submissions = self._evidence_repo.list_submissions_for_work_package(
                session, work_package_id=wp.id
            )
            accepted_sub: EvidenceSubmission | None = None
            evidence_for_display: list[Evidence] = []

            if latest_decision is not None and latest_decision.submission_id is not None:
                for sub in submissions:
                    if sub.id == latest_decision.submission_id:
                        accepted_sub = sub
                        break

            # Choose evidence items to display & scan for advisory geofence warnings.
            if accepted_sub is not None and accepted_sub.status in ("SUBMITTED", "SUPERSEDED"):
                evidence_for_display = [
                    ev for ev in accepted_sub.evidence_items if ev.status == "STORED"
                ]
            else:
                submitted_subs = [
                    s for s in submissions if s.status in ("SUBMITTED", "SUPERSEDED")
                ]
                if submitted_subs:
                    latest_sub = max(submitted_subs, key=lambda s: s.submission_number)
                    evidence_for_display = [
                        ev for ev in latest_sub.evidence_items if ev.status == "STORED"
                    ]

            if binding.is_active:
                def _pkg_hold(
                    code: PaymentHoldReasonCode,
                    msg: str,
                    *,
                    _wp_id: uuid.UUID = wp.id,
                    _issues: list[PaymentHoldDetailRead] = pkg_issues,
                ) -> None:
                    detail = PaymentHoldDetailRead(code=code, message=msg, work_package_id=_wp_id)
                    _issues.append(detail)
                    add_hold(code, msg, _wp_id)

                if wp.status == "REWORK_REQUIRED":
                    _pkg_hold(
                        "REWORK_REQUIRED",
                        f"Work package '{wp.title}' requires rework before payment eligibility.",
                    )
                elif wp.status == "CANCELLED":
                    _pkg_hold(
                        "REWORK_REQUIRED",
                        f"Work package '{wp.title}' is cancelled and cannot satisfy eligibility.",
                    )
                elif wp.status != "ACCEPTED":
                    _pkg_hold(
                        "PENDING_HUMAN_ACCEPTANCE",
                        f"Work package '{wp.title}' is '{wp.status}' (must be ACCEPTED).",
                    )

                if latest_decision is None or latest_decision.decision != "ACCEPTED":
                    if wp.status != "REWORK_REQUIRED" and wp.status != "CANCELLED":
                        _pkg_hold(
                            "PENDING_HUMAN_ACCEPTANCE",
                            f"Work package '{wp.title}' lacks a human Quality Inspector "
                            "ACCEPTED decision.",
                        )
                else:
                    # Validate accepted decision references a frozen SUBMITTED snapshot
                    if (
                        accepted_sub is None
                        or accepted_sub.work_package_id != wp.id
                        or accepted_sub.status != "SUBMITTED"
                    ):
                        _pkg_hold(
                            "STALE_OR_NEWER_SUBMISSION",
                            f"Accepted decision for '{wp.title}' does not reference an active "
                            "frozen SUBMITTED evidence snapshot.",
                        )
                    else:
                        newer_or_other = [
                            s
                            for s in submissions
                            if s.id != accepted_sub.id
                            and (
                                s.submission_number > accepted_sub.submission_number
                                or s.status in ("DRAFT", "SUBMITTED")
                            )
                        ]
                        if newer_or_other:
                            _pkg_hold(
                                "STALE_OR_NEWER_SUBMISSION",
                                f"Work package '{wp.title}' has a newer or unaccepted evidence "
                                "submission after the accepted snapshot.",
                            )

                        # Reuse authoritative resolve_submission_checklist_specs()
                        specs, used_snapshot = resolve_submission_checklist_specs(
                            session,
                            evidence_repo=self._evidence_repo,
                            wp=wp,
                            submission=accepted_sub,
                        )
                        required_specs = [s for s in specs if s.is_required]
                        stored_items = self._evidence_repo.list_stored_evidence_for_submission(
                            session,
                            work_package_id=wp.id,
                            submission_id=accepted_sub.id,
                        )
                        covered_req_ids = {ev.requirement_id for ev in stored_items}
                        missing_required = [
                            s.code
                            for s in required_specs
                            if s.requirement_id not in covered_req_ids
                        ]
                        if not used_snapshot or not required_specs or missing_required:
                            detail_msg = (
                                f"Evidence snapshot for '{wp.title}' is incomplete "
                                f"(missing: {', '.join(missing_required)})."
                                if missing_required
                                else f"Evidence snapshot for '{wp.title}' lacks a valid frozen "
                                "mandatory checklist."
                            )
                            _pkg_hold("EVIDENCE_INCOMPLETE", detail_msg)

                # Advisory geofence scan (non-blocking — never calls add_hold!)
                for ev in evidence_for_display:
                    checks = getattr(ev, "geofence_checks", None) or []
                    if not checks:
                        unchecked_evidence_count += 1
                        continue
                    latest_check = max(
                        checks, key=lambda c: (c.evaluation_sequence, c.evaluated_at)
                    )
                    g_status = str(latest_check.geofence_status)
                    checked_evidence_count += 1
                    status_counts[g_status] = status_counts.get(g_status, 0) + 1
                    if g_status in WARNING_GEOFENCE_STATUSES:
                        req_code = (
                            ev.requirement.code if ev.requirement is not None else "UNKNOWN"
                        )
                        geofence_warnings.append(
                            GeofenceAdvisoryWarningItem(
                                work_package_id=wp.id,
                                evidence_id=ev.id,
                                requirement_code=req_code,
                                geofence_status=g_status,
                                reason=str(latest_check.reason or ""),
                            )
                        )

            package_results.append(
                _PackageEvaluationResult(
                    binding=binding,
                    wp=wp,
                    latest_decision=latest_decision,
                    accepted_submission=accepted_sub,
                    evidence_items=evidence_for_display,
                    hold_issues=pkg_issues,
                )
            )

        # 7. Contractual attestation
        if (
            not milestone.contractual_conditions_met
            or milestone.contractual_verified_by is None
            or milestone.contractual_verified_at is None
        ):
            add_hold(
                "CONTRACTUAL_CONDITION_UNMET",
                "Off-platform contractual conditions have not yet been attested "
                "by a Project Administrator.",
            )

        # 8. Authoritative positive INR amount & currency (contract_reference is OPTIONAL)
        if (
            milestone.amount is None
            or milestone.amount <= Decimal("0")
            or milestone.currency_code != INR_CURRENCY_CODE
        ):
            add_hold(
                "MISSING_CONTRACT_AMOUNT",
                "Authoritative positive contract amount in INR is required before eligibility.",
            )

        # 9. Manual compliance hold
        if milestone.manual_hold_active:
            add_hold(
                "MANUAL_COMPLIANCE_HOLD",
                milestone.manual_hold_reason or "Manual compliance hold is active.",
            )

        geofence_summary = GeofenceAdvisorySummaryRead(
            has_geofence_advisory_warning=bool(geofence_warnings),
            warning_count=len(geofence_warnings),
            checked_evidence_count=checked_evidence_count,
            unchecked_evidence_count=unchecked_evidence_count,
            status_counts=dict(sorted(status_counts.items())),
            warnings=geofence_warnings,
            advisory_only=True,
        )
        return _EligibilityEvaluation(
            eligible=len(ordered_codes) == 0,
            hold_reason_codes=ordered_codes,
            hold_details=hold_details,
            geofence_summary=geofence_summary,
            package_results=package_results,
        )

    @staticmethod
    def _apply_evaluation_to_milestone(
        milestone: PaymentMilestone,
        evaluation: _EligibilityEvaluation,
        *,
        now: datetime,
        preserve_requested_if_eligible: bool = False,
    ) -> None:
        milestone.hold_reason_codes_json = list(evaluation.hold_reason_codes)
        milestone.hold_details_json = [d.model_dump(mode="json") for d in evaluation.hold_details]
        milestone.last_evaluated_at = now
        if evaluation.eligible:
            if preserve_requested_if_eligible and milestone.status == "AUTHORIZATION_REQUESTED":
                milestone.status = "AUTHORIZATION_REQUESTED"
            else:
                milestone.status = "ELIGIBLE"
        else:
            milestone.status = "HELD"
        milestone.version += 1

    @staticmethod
    def _record_event_and_audit(
        self_or_cls: PaymentMilestoneService,
        session: Session,
        *,
        milestone: PaymentMilestone,
        auth: ProjectAuthContext,
        event_type: PaymentAuthorizationEventType,
        audit_action: str,
        previous_status: str | None,
        new_status: str,
        hold_reason_codes: list[str],
        occurred_at: datetime,
        request_id: str | None,
        idempotency_key: str | None = None,
        previous_manual_hold_active: bool | None = None,
        new_manual_hold_active: bool | None = None,
        geofence_warning_acknowledged: bool = False,
        geofence_warning_acknowledged_by: uuid.UUID | None = None,
        geofence_warning_acknowledged_at: datetime | None = None,
        geofence_summary: dict[str, Any] | None = None,
        notes: str | None = None,
        audit_reason: str | None = None,
        audit_extra: dict[str, Any] | None = None,
    ) -> PaymentAuthorizationEvent:
        ev = self_or_cls._payment_repo.append_event(
            session,
            milestone_id=milestone.id,
            project_id=milestone.project_id,
            event_type=event_type,
            previous_status=previous_status,
            new_status=new_status,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            idempotency_key=idempotency_key,
            amount_snapshot=milestone.amount,
            currency_code_snapshot=milestone.currency_code,
            contract_reference_snapshot=milestone.contract_reference,
            hold_reason_codes=hold_reason_codes,
            previous_manual_hold_active=previous_manual_hold_active,
            new_manual_hold_active=new_manual_hold_active,
            geofence_warning_acknowledged=geofence_warning_acknowledged,
            geofence_warning_acknowledged_by=geofence_warning_acknowledged_by,
            geofence_warning_acknowledged_at=geofence_warning_acknowledged_at,
            geofence_advisory_summary=geofence_summary,
            notes=notes,
            occurred_at=occurred_at,
            request_id=request_id,
        )
        self_or_cls._audit_repo.create_event(
            session,
            project_id=milestone.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action=audit_action,
            entity_type="payment_milestone",
            entity_id=str(milestone.id),
            request_id=request_id,
            occurred_at=occurred_at,
            details=self_or_cls._audit_details_base(
                milestone,
                previous_status=previous_status,
                new_status=new_status,
                hold_reason_codes=hold_reason_codes,
                reason=audit_reason,
                extra=audit_extra,
            ),
        )
        return ev

    def _validate_and_bind_work_package(
        self,
        session: Session,
        *,
        milestone: PaymentMilestone,
        work_package_id: uuid.UUID,
        actor_user_id: uuid.UUID,
    ) -> PaymentMilestoneWorkPackage:
        wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=work_package_id,
            project_id=milestone.project_id,
        )
        if wp is None:
            raise AppError(
                code="WORK_PACKAGE_NOT_FOUND",
                message="Work package was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if wp.contractor_id != milestone.contractor_id:
            raise AppError(
                code="WORK_PACKAGE_CONTRACTOR_MISMATCH",
                message="Work package contractor does not match the milestone contractor.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        active_other = self._payment_repo.get_active_binding_for_work_package(
            session, work_package_id=work_package_id
        )
        if active_other is not None:
            if active_other.milestone_id == milestone.id:
                raise AppError(
                    code="WORK_PACKAGE_ALREADY_LINKED_TO_MILESTONE",
                    message="Work package is already actively linked to this milestone.",
                    status_code=status.HTTP_409_CONFLICT,
                )
            raise AppError(
                code="WORK_PACKAGE_ALREADY_LINKED",
                message=(
                    "Work package is already linked to another active payment milestone."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        existing_inactive = self._payment_repo.get_binding_for_milestone_and_wp(
            session,
            milestone_id=milestone.id,
            work_package_id=work_package_id,
            for_update=True,
        )
        if existing_inactive is not None:
            existing_inactive.is_active = True
            existing_inactive.is_mandatory = True
            existing_inactive.accepted_decision_id_snapshot = None
            existing_inactive.accepted_submission_id_snapshot = None
            session.flush()
            return existing_inactive

        try:
            return self._payment_repo.create_binding(
                session,
                milestone_id=milestone.id,
                project_id=milestone.project_id,
                contractor_id=milestone.contractor_id,
                work_package_id=work_package_id,
                created_by=actor_user_id,
            )
        except IntegrityError as exc:
            raise AppError(
                code="WORK_PACKAGE_ALREADY_LINKED",
                message=(
                    "Work package is already linked to another active payment milestone."
                ),
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

    # ------------------------------------------------------------------
    # Read operations (milestone-scoped least privilege)
    # ------------------------------------------------------------------

    def list_milestones(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        status_filter: PaymentMilestoneStatus | None = None,
        contractor_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PaymentMilestoneListResponse:
        self._require_permission(auth, Permission.PAYMENT_READ)
        effective_contractor_id = contractor_id
        if auth.is_contractor_scoped:
            if contractor_id is not None and contractor_id != auth.contractor_id:
                raise AppError(
                    code="CONTRACTOR_SCOPE_DENIED",
                    message="You are not authorised to view another contractor's milestones.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            effective_contractor_id = auth.contractor_id

        rows, total = self._payment_repo.list_for_project(
            session,
            project_id=auth.project_id,
            status_filter=status_filter,
            contractor_id_filter=effective_contractor_id,
            limit=limit,
            offset=offset,
        )
        counts = self._payment_repo.count_active_bindings_by_milestone(
            session, milestone_ids=[r.id for r in rows]
        )
        items = [
            self._to_milestone_dto(r, active_wp_count=counts.get(r.id, 0)) for r in rows
        ]
        return PaymentMilestoneListResponse(
            items=items, total=total, limit=limit, offset=offset
        )

    def get_milestone_detail(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
    ) -> PaymentMilestoneDetailResponse:
        self._require_permission(auth, Permission.PAYMENT_READ)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id
        )
        project = self._project_repo.get_by_id(session, auth.project_id)
        project_status = project.status if project is not None else "ARCHIVED"

        evaluation = self._evaluate_milestone_rules(
            session,
            milestone=milestone,
            project_status=project_status,
            include_inactive_bindings=True,
        )
        eligibility_stale = (
            milestone.status in ("ELIGIBLE", "AUTHORIZATION_REQUESTED")
            and not evaluation.eligible
        )

        wp_dtos: list[MilestoneLinkedWorkPackageRead] = []
        active_wp_count = 0
        for pkg_res in evaluation.package_results:
            if pkg_res.binding.is_active:
                active_wp_count += 1
            decision_dto: MilestoneHumanDecisionSummaryRead | None = None
            if pkg_res.latest_decision is not None:
                inspector = getattr(pkg_res.latest_decision, "inspector", None)
                decision_dto = MilestoneHumanDecisionSummaryRead(
                    id=pkg_res.latest_decision.id,
                    submission_id=pkg_res.latest_decision.submission_id,
                    decision=pkg_res.latest_decision.decision,
                    inspector_id=pkg_res.latest_decision.inspector_id,
                    inspector_display_name=(
                        inspector.display_name if inspector is not None else None
                    ),
                    comments=pkg_res.latest_decision.comments,
                    decided_at=pkg_res.latest_decision.decided_at,
                )

            sub_map_status = {
                s.id: (s.submission_number, s.status)
                for s in self._evidence_repo.list_submissions_for_work_package(
                    session, work_package_id=pkg_res.wp.id
                )
            }
            ev_dtos: list[MilestoneEvidenceItemRead] = []
            for ev in pkg_res.evidence_items:
                sub_num, sub_status = sub_map_status.get(ev.submission_id, (0, "SUBMITTED"))
                checks = getattr(ev, "geofence_checks", None) or []
                latest_gf = (
                    str(
                        max(
                            checks, key=lambda c: (c.evaluation_sequence, c.evaluated_at)
                        ).geofence_status
                    )
                    if checks
                    else None
                )
                ev_dtos.append(
                    MilestoneEvidenceItemRead(
                        evidence_id=ev.id,
                        submission_id=ev.submission_id,
                        submission_number=sub_num,
                        submission_status=sub_status,
                        requirement_id=ev.requirement_id,
                        requirement_code=(
                            ev.requirement.code if ev.requirement is not None else "UNKNOWN"
                        ),
                        requirement_label=(
                            ev.requirement.label if ev.requirement is not None else "Unknown"
                        ),
                        content_type=ev.content_type,
                        size_bytes=ev.size_bytes,
                        sha256=ev.sha256,
                        uploaded_at=ev.uploaded_at,
                        latest_geofence_status=latest_gf,
                    )
                )

            wp_dtos.append(
                MilestoneLinkedWorkPackageRead(
                    binding_id=pkg_res.binding.id,
                    work_package_id=pkg_res.wp.id,
                    title=pkg_res.wp.title,
                    status=pkg_res.wp.status,
                    activity_type_code=(
                        pkg_res.wp.activity_type.code
                        if pkg_res.wp.activity_type is not None
                        else "UNKNOWN"
                    ),
                    is_mandatory=pkg_res.binding.is_mandatory,
                    is_active=pkg_res.binding.is_active,
                    accepted_decision_id_snapshot=pkg_res.binding.accepted_decision_id_snapshot,
                    accepted_submission_id_snapshot=pkg_res.binding.accepted_submission_id_snapshot,
                    human_decision=decision_dto,
                    evidence_items=ev_dtos,
                    hold_issues=pkg_res.hold_issues,
                )
            )

        events = self._payment_repo.list_events_for_milestone(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        contractor_name = (
            milestone.contractor.name if milestone.contractor is not None else "Unknown contractor"
        )
        return PaymentMilestoneDetailResponse(
            milestone=self._to_milestone_dto(milestone, active_wp_count=active_wp_count),
            contractor=PaymentContractorSummaryRead(
                id=milestone.contractor_id, name=contractor_name
            ),
            work_packages=wp_dtos,
            geofence_advisory_summary=evaluation.geofence_summary,
            eligibility_stale=eligibility_stale,
            events=[self._to_event_dto(e) for e in events],
        )

    def download_milestone_evidence_content(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        evidence_id: uuid.UUID,
        evidence_service: EvidenceService,
    ) -> tuple[bytes, str, str, str]:
        """Serve frozen evidence ONLY if linked to the authorized milestone (no EVIDENCE_READ)."""
        self._require_permission(auth, Permission.PAYMENT_READ)
        self._load_scoped_milestone(session, auth=auth, milestone_id=milestone_id)
        ev = self._payment_repo.get_frozen_evidence_for_milestone(
            session,
            milestone_id=milestone_id,
            project_id=auth.project_id,
            evidence_id=evidence_id,
        )
        if ev is None:
            raise AppError(
                code="EVIDENCE_NOT_LINKED_TO_MILESTONE",
                message="Requested frozen evidence item is not linked to this milestone.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return evidence_service.download_evidence_content(
            session, auth=auth, evidence_id=ev.id
        )

    # ------------------------------------------------------------------
    # Configuration & lifecycle mutations (PA / PAYMENT_MANAGE)
    # ------------------------------------------------------------------

    def create_milestone(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        payload: PaymentMilestoneCreateRequest,
        request_id: str | None = None,
    ) -> PaymentMilestoneRead:
        self._require_permission(auth, Permission.PAYMENT_MANAGE)
        self._require_role(auth, RoleCode.PROJECT_ADMINISTRATOR)
        self._acquire_locks(session, project_id=auth.project_id)

        project = self._require_active_project(session, project_id=auth.project_id)
        contractor = self._contractor_repo.get_by_id(session, payload.contractor_id)
        pc_link = self._pc_repo.get_by_project_and_contractor(
            session, project_id=auth.project_id, contractor_id=payload.contractor_id
        )
        if contractor is None or pc_link is None or not pc_link.is_active:
            raise AppError(
                code="CONTRACTOR_NOT_IN_PROJECT",
                message="Contractor is not actively associated with this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if self._payment_repo.get_by_code_ci(
            session, project_id=auth.project_id, milestone_code=payload.milestone_code
        ):
            raise AppError(
                code="MILESTONE_CODE_DUPLICATE",
                message=(
                    f"Milestone code '{payload.milestone_code}' already exists in this project."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now()
        milestone = self._payment_repo.create_milestone(
            session,
            project_id=auth.project_id,
            contractor_id=payload.contractor_id,
            milestone_code=payload.milestone_code,
            title=payload.title,
            description=payload.description,
            contract_reference=payload.contract_reference,
            amount=payload.amount,
            currency_code=payload.currency_code,
            created_by=auth.user_id,
        )

        for wp_id in payload.work_package_ids:
            self._validate_and_bind_work_package(
                session,
                milestone=milestone,
                work_package_id=wp_id,
                actor_user_id=auth.user_id,
            )

        # Evaluate initial hold codes (remains PENDING if clean? No, missing terms -> HELD)
        evaluation = self._evaluate_milestone_rules(
            session, milestone=milestone, project_status=project.status
        )
        milestone.hold_reason_codes_json = list(evaluation.hold_reason_codes)
        milestone.hold_details_json = [d.model_dump(mode="json") for d in evaluation.hold_details]
        milestone.last_evaluated_at = now
        milestone.status = "PENDING" if evaluation.eligible else "HELD"
        session.flush()

        self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="MILESTONE_CREATED",
            audit_action="PAYMENT_MILESTONE_CREATED",
            previous_status=None,
            new_status=milestone.status,
            hold_reason_codes=evaluation.hold_reason_codes,
            occurred_at=now,
            request_id=request_id,
            geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
            audit_extra={"linked_work_package_count": len(payload.work_package_ids)},
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        return self._to_milestone_dto(
            reloaded, active_wp_count=len(payload.work_package_ids)
        )

    def update_milestone(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        payload: PaymentMilestoneUpdateRequest,
        request_id: str | None = None,
    ) -> PaymentMilestoneRead:
        self._require_permission(auth, Permission.PAYMENT_MANAGE)
        self._require_role(auth, RoleCode.PROJECT_ADMINISTRATOR)
        self._acquire_locks(session, project_id=auth.project_id)

        project = self._require_active_project(session, project_id=auth.project_id)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id, for_update=True
        )
        if milestone.status in LOCKED_TERM_STATUSES:
            raise AppError(
                code="MILESTONE_TERMS_LOCKED",
                message=(
                    f"Milestone terms cannot be modified while status is '{milestone.status}'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        if payload.version != milestone.version:
            raise AppError(
                code="VERSION_CONFLICT",
                message="Milestone was modified by another request. Reload and retry.",
                status_code=status.HTTP_409_CONFLICT,
            )

        fields = payload.model_fields_set
        new_amount = payload.amount if "amount" in fields else milestone.amount
        new_currency = (
            payload.currency_code if "currency_code" in fields else milestone.currency_code
        )
        if (new_amount is None) != (new_currency is None):
            raise AppError(
                code="INVALID_MONETARY_PAIR",
                message=(
                    "amount and currency_code must either both be NULL or both be provided "
                    "with exact currency_code='INR'."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        if new_currency is not None and new_currency != INR_CURRENCY_CODE:
            raise AppError(
                code="UNSUPPORTED_CURRENCY",
                message="Only exact uppercase 'INR' is supported in Payment Phase 1.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        prev_status = milestone.status
        if "title" in fields and payload.title is not None:
            milestone.title = payload.title
        if "description" in fields:
            milestone.description = payload.description
        if "contract_reference" in fields:
            milestone.contract_reference = payload.contract_reference
        if "amount" in fields:
            milestone.amount = payload.amount
        if "currency_code" in fields:
            milestone.currency_code = payload.currency_code

        now = utc_now()
        evaluation = self._evaluate_milestone_rules(
            session, milestone=milestone, project_status=project.status
        )
        milestone.hold_reason_codes_json = list(evaluation.hold_reason_codes)
        milestone.hold_details_json = [d.model_dump(mode="json") for d in evaluation.hold_details]
        milestone.last_evaluated_at = now
        if not evaluation.eligible and prev_status == "ELIGIBLE":
            milestone.status = "HELD"
        elif prev_status != "PENDING":
            milestone.status = "ELIGIBLE" if evaluation.eligible else "HELD"
        else:
            milestone.status = "PENDING" if evaluation.eligible else "HELD"
        milestone.version += 1
        session.flush()

        self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="MILESTONE_UPDATED",
            audit_action="PAYMENT_MILESTONE_UPDATED",
            previous_status=prev_status,
            new_status=milestone.status,
            hold_reason_codes=evaluation.hold_reason_codes,
            occurred_at=now,
            request_id=request_id,
            geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        active_count = self._payment_repo.count_active_bindings_by_milestone(
            session, milestone_ids=[reloaded.id]
        ).get(reloaded.id, 0)
        return self._to_milestone_dto(reloaded, active_wp_count=active_count)

    def link_work_package(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        payload: PaymentMilestoneWorkPackageLinkRequest,
        request_id: str | None = None,
    ) -> PaymentMilestoneRead:
        self._require_permission(auth, Permission.PAYMENT_MANAGE)
        self._require_role(auth, RoleCode.PROJECT_ADMINISTRATOR)
        self._acquire_locks(session, project_id=auth.project_id)

        project = self._require_active_project(session, project_id=auth.project_id)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id, for_update=True
        )
        if milestone.status in LOCKED_TERM_STATUSES:
            raise AppError(
                code="MILESTONE_TERMS_LOCKED",
                message=(
                    f"Work package bindings cannot be changed while status is '{milestone.status}'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        prev_status = milestone.status
        self._validate_and_bind_work_package(
            session,
            milestone=milestone,
            work_package_id=payload.work_package_id,
            actor_user_id=auth.user_id,
        )
        now = utc_now()
        evaluation = self._evaluate_milestone_rules(
            session, milestone=milestone, project_status=project.status
        )
        self._apply_evaluation_to_milestone(milestone, evaluation, now=now)
        session.flush()

        self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="WORK_PACKAGE_LINKED",
            audit_action="PAYMENT_MILESTONE_WP_LINKED",
            previous_status=prev_status,
            new_status=milestone.status,
            hold_reason_codes=evaluation.hold_reason_codes,
            occurred_at=now,
            request_id=request_id,
            geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
            audit_extra={"work_package_id": str(payload.work_package_id)},
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        active_count = self._payment_repo.count_active_bindings_by_milestone(
            session, milestone_ids=[reloaded.id]
        ).get(reloaded.id, 0)
        return self._to_milestone_dto(reloaded, active_wp_count=active_count)

    def unlink_work_package(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        work_package_id: uuid.UUID,
        request_id: str | None = None,
    ) -> PaymentMilestoneRead:
        """Soft-deactivate a WP link (is_active=false); never hard-deletes financial history."""
        self._require_permission(auth, Permission.PAYMENT_MANAGE)
        self._require_role(auth, RoleCode.PROJECT_ADMINISTRATOR)
        self._acquire_locks(session, project_id=auth.project_id)

        project = self._require_active_project(session, project_id=auth.project_id)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id, for_update=True
        )
        if milestone.status in LOCKED_TERM_STATUSES:
            raise AppError(
                code="MILESTONE_TERMS_LOCKED",
                message=(
                    f"Work package bindings cannot be changed while status is '{milestone.status}'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        binding = self._payment_repo.get_binding_for_milestone_and_wp(
            session,
            milestone_id=milestone.id,
            work_package_id=work_package_id,
            for_update=True,
        )
        if binding is None or not binding.is_active:
            raise AppError(
                code="WORK_PACKAGE_BINDING_NOT_FOUND",
                message="Active binding for this work package was not found on the milestone.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        prev_status = milestone.status
        binding.is_active = False
        session.flush()

        now = utc_now()
        evaluation = self._evaluate_milestone_rules(
            session, milestone=milestone, project_status=project.status
        )
        self._apply_evaluation_to_milestone(milestone, evaluation, now=now)
        session.flush()

        self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="WORK_PACKAGE_UNLINKED",
            audit_action="PAYMENT_MILESTONE_WP_UNLINKED",
            previous_status=prev_status,
            new_status=milestone.status,
            hold_reason_codes=evaluation.hold_reason_codes,
            occurred_at=now,
            request_id=request_id,
            geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
            audit_extra={"work_package_id": str(work_package_id)},
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        active_count = self._payment_repo.count_active_bindings_by_milestone(
            session, milestone_ids=[reloaded.id]
        ).get(reloaded.id, 0)
        return self._to_milestone_dto(reloaded, active_wp_count=active_count)

    def verify_contractual_conditions(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        payload: ContractualVerificationRequest,
        request_id: str | None = None,
    ) -> PaymentMilestoneRead:
        self._require_permission(auth, Permission.PAYMENT_MANAGE)
        self._require_role(auth, RoleCode.PROJECT_ADMINISTRATOR)
        self._acquire_locks(session, project_id=auth.project_id)

        project = self._require_active_project(session, project_id=auth.project_id)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id, for_update=True
        )
        if milestone.status in TERMINAL_STATUSES:
            raise AppError(
                code="MILESTONE_TERMINAL_STATE",
                message=f"Cannot modify contractual verification in status '{milestone.status}'.",
                status_code=status.HTTP_409_CONFLICT,
            )
        if milestone.status == "AUTHORIZATION_REQUESTED":
            raise AppError(
                code="MILESTONE_TERMS_LOCKED",
                message=(
                    "Contractual verification cannot be changed while authorization is requested."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now()
        prev_status = milestone.status
        milestone.contractual_conditions_met = payload.contractual_conditions_met
        if payload.contractual_conditions_met:
            milestone.contractual_verified_by = auth.user_id
            milestone.contractual_verified_at = now
        else:
            milestone.contractual_verified_by = None
            milestone.contractual_verified_at = None
        milestone.contractual_verification_notes = payload.notes

        evaluation = self._evaluate_milestone_rules(
            session, milestone=milestone, project_status=project.status
        )
        self._apply_evaluation_to_milestone(milestone, evaluation, now=now)
        session.flush()

        self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="CONTRACTUAL_VERIFIED",
            audit_action="PAYMENT_CONTRACTUAL_VERIFIED",
            previous_status=prev_status,
            new_status=milestone.status,
            hold_reason_codes=evaluation.hold_reason_codes,
            occurred_at=now,
            request_id=request_id,
            geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
            notes=payload.notes,
            audit_reason=payload.notes,
            audit_extra={"contractual_conditions_met": payload.contractual_conditions_met},
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        active_count = self._payment_repo.count_active_bindings_by_milestone(
            session, milestone_ids=[reloaded.id]
        ).get(reloaded.id, 0)
        return self._to_milestone_dto(reloaded, active_wp_count=active_count)

    # ------------------------------------------------------------------
    # Evaluation, Manual Compliance Holds, Cancellation
    # ------------------------------------------------------------------

    def evaluate_eligibility(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        request_id: str | None = None,
    ) -> PaymentMilestoneEvaluationResponse:
        self._require_permission(auth, Permission.PAYMENT_EVALUATE)
        self._require_role(auth, RoleCode.PROJECT_ADMINISTRATOR, RoleCode.FINANCE_APPROVER)
        self._acquire_locks(session, project_id=auth.project_id)

        project = self._require_active_project(session, project_id=auth.project_id)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id, for_update=True
        )
        if milestone.status in TERMINAL_STATUSES:
            raise AppError(
                code="MILESTONE_TERMINAL_STATE",
                message=f"Cannot re-evaluate a milestone in terminal status '{milestone.status}'.",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now()
        prev_status = milestone.status
        evaluation = self._evaluate_milestone_rules(
            session, milestone=milestone, project_status=project.status
        )
        self._apply_evaluation_to_milestone(
            milestone,
            evaluation,
            now=now,
            preserve_requested_if_eligible=True,
        )
        session.flush()

        self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="ELIGIBILITY_EVALUATED",
            audit_action="PAYMENT_ELIGIBILITY_EVALUATED",
            previous_status=prev_status,
            new_status=milestone.status,
            hold_reason_codes=evaluation.hold_reason_codes,
            occurred_at=now,
            request_id=request_id,
            geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        active_count = self._payment_repo.count_active_bindings_by_milestone(
            session, milestone_ids=[reloaded.id]
        ).get(reloaded.id, 0)
        return PaymentMilestoneEvaluationResponse(
            milestone=self._to_milestone_dto(reloaded, active_wp_count=active_count),
            eligible=evaluation.eligible,
            hold_reason_codes=evaluation.hold_reason_codes,
            hold_details=evaluation.hold_details,
            geofence_advisory_summary=evaluation.geofence_summary,
            evaluated_at=now,
        )

    def apply_manual_hold(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        payload: ManualHoldRequest,
        request_id: str | None = None,
    ) -> PaymentMilestoneRead:
        self._require_permission(auth, Permission.PAYMENT_HOLD)
        self._require_role(auth, RoleCode.PROJECT_ADMINISTRATOR, RoleCode.FINANCE_APPROVER)
        self._acquire_locks(session, project_id=auth.project_id)

        project = self._require_active_project(session, project_id=auth.project_id)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id, for_update=True
        )
        if milestone.status in TERMINAL_STATUSES:
            raise AppError(
                code="MILESTONE_TERMINAL_STATE",
                message=(
                    f"Manual compliance holds cannot be applied in status '{milestone.status}'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        if milestone.manual_hold_active:
            raise AppError(
                code="MANUAL_HOLD_ALREADY_ACTIVE",
                message="A manual compliance hold is already active on this milestone.",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now()
        prev_status = milestone.status
        milestone.manual_hold_active = True
        milestone.manual_hold_reason = payload.reason
        milestone.manual_hold_by = auth.user_id
        milestone.manual_hold_at = now

        evaluation = self._evaluate_milestone_rules(
            session, milestone=milestone, project_status=project.status
        )
        self._apply_evaluation_to_milestone(milestone, evaluation, now=now)
        session.flush()

        self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="PAYMENT_MANUAL_HOLD_APPLIED",
            audit_action="PAYMENT_MANUAL_HOLD_APPLIED",
            previous_status=prev_status,
            new_status=milestone.status,
            hold_reason_codes=evaluation.hold_reason_codes,
            occurred_at=now,
            request_id=request_id,
            previous_manual_hold_active=False,
            new_manual_hold_active=True,
            geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
            notes=payload.reason,
            audit_reason=payload.reason,
            audit_extra={
                "previous_manual_hold_active": False,
                "new_manual_hold_active": True,
            },
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        active_count = self._payment_repo.count_active_bindings_by_milestone(
            session, milestone_ids=[reloaded.id]
        ).get(reloaded.id, 0)
        return self._to_milestone_dto(reloaded, active_wp_count=active_count)

    def clear_manual_hold(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        payload: ManualHoldRequest,
        request_id: str | None = None,
    ) -> PaymentMilestoneRead:
        self._require_permission(auth, Permission.PAYMENT_HOLD)
        self._require_role(auth, RoleCode.PROJECT_ADMINISTRATOR, RoleCode.FINANCE_APPROVER)
        self._acquire_locks(session, project_id=auth.project_id)

        project = self._require_active_project(session, project_id=auth.project_id)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id, for_update=True
        )
        if milestone.status in TERMINAL_STATUSES:
            raise AppError(
                code="MILESTONE_TERMINAL_STATE",
                message=(
                    f"Manual compliance holds cannot be cleared in status '{milestone.status}'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        if not milestone.manual_hold_active:
            raise AppError(
                code="MANUAL_HOLD_NOT_ACTIVE",
                message="No active manual compliance hold exists on this milestone.",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now()
        prev_status = milestone.status
        milestone.manual_hold_active = False
        milestone.manual_hold_reason = None
        milestone.manual_hold_by = None
        milestone.manual_hold_at = None

        # Re-evaluate ALL eligibility rules (never blindly promote to ELIGIBLE).
        evaluation = self._evaluate_milestone_rules(
            session, milestone=milestone, project_status=project.status
        )
        self._apply_evaluation_to_milestone(milestone, evaluation, now=now)
        session.flush()

        self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="PAYMENT_MANUAL_HOLD_CLEARED",
            audit_action="PAYMENT_MANUAL_HOLD_CLEARED",
            previous_status=prev_status,
            new_status=milestone.status,
            hold_reason_codes=evaluation.hold_reason_codes,
            occurred_at=now,
            request_id=request_id,
            previous_manual_hold_active=True,
            new_manual_hold_active=False,
            geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
            notes=payload.reason,
            audit_reason=payload.reason,
            audit_extra={
                "previous_manual_hold_active": True,
                "new_manual_hold_active": False,
            },
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        active_count = self._payment_repo.count_active_bindings_by_milestone(
            session, milestone_ids=[reloaded.id]
        ).get(reloaded.id, 0)
        return self._to_milestone_dto(reloaded, active_wp_count=active_count)

    def cancel_milestone(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        payload: CancelMilestoneRequest,
        request_id: str | None = None,
    ) -> PaymentMilestoneTransitionResponse:
        self._require_permission(auth, Permission.PAYMENT_CANCEL)
        self._require_role(auth, RoleCode.PROJECT_ADMINISTRATOR, RoleCode.FINANCE_APPROVER)
        self._acquire_locks(session, project_id=auth.project_id)

        self._require_active_project(session, project_id=auth.project_id)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id, for_update=True
        )
        if milestone.status in TERMINAL_STATUSES:
            raise AppError(
                code="MILESTONE_TERMINAL_STATE",
                message=(
                    f"Milestones in status '{milestone.status}' cannot be cancelled."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now()
        prev_status = milestone.status
        active_bindings = self._payment_repo.list_bindings(
            session, milestone_id=milestone.id, include_inactive=False
        )
        for binding in active_bindings:
            binding.is_active = False

        milestone.status = "CANCELLED"
        milestone.cancellation_reason = payload.reason
        milestone.cancelled_by = auth.user_id
        milestone.cancelled_at = now
        milestone.version += 1
        session.flush()

        ev = self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="MILESTONE_CANCELLED",
            audit_action="PAYMENT_MILESTONE_CANCELLED",
            previous_status=prev_status,
            new_status="CANCELLED",
            hold_reason_codes=list(milestone.hold_reason_codes_json or []),
            occurred_at=now,
            request_id=request_id,
            notes=payload.reason,
            audit_reason=payload.reason,
            audit_extra={"deactivated_binding_count": len(active_bindings)},
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        return PaymentMilestoneTransitionResponse(
            milestone=self._to_milestone_dto(reloaded, active_wp_count=0),
            mutation_status="CANCELLED",
            event=self._to_event_dto(ev),
        )

    # ------------------------------------------------------------------
    # Maker-Checker Authorization Workflow (Idempotent + Atomic Hold)
    # ------------------------------------------------------------------

    def request_authorization(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        payload: RequestAuthorizationPayload,
        idempotency_key: str | None,
        request_id: str | None = None,
    ) -> PaymentMilestoneTransitionResponse:
        self._require_permission(auth, Permission.PAYMENT_REQUEST_AUTH)
        self._require_role(auth, RoleCode.CONTRACTOR_SUPERVISOR)
        idem_key = _require_idempotency_key(idempotency_key)
        payload_hash = _canonical_payload_hash({"notes": payload.notes})

        self._acquire_locks(session, project_id=auth.project_id)
        project = self._require_active_project(session, project_id=auth.project_id)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id, for_update=True
        )

        # Idempotency check BEFORE status guard so safe retries return UNCHANGED.
        if milestone.request_idempotency_key == idem_key:
            if milestone.request_payload_hash == payload_hash:
                active_count = self._payment_repo.count_active_bindings_by_milestone(
                    session, milestone_ids=[milestone.id]
                ).get(milestone.id, 0)
                return PaymentMilestoneTransitionResponse(
                    milestone=self._to_milestone_dto(milestone, active_wp_count=active_count),
                    mutation_status="UNCHANGED",
                    event=None,
                )
            raise AppError(
                code="IDEMPOTENCY_KEY_CONFLICT",
                message="Idempotency-Key was already used with a different request payload.",
                status_code=status.HTTP_409_CONFLICT,
            )
        existing_other = self._payment_repo.get_by_request_idempotency_key(
            session, project_id=auth.project_id, idempotency_key=idem_key
        )
        if existing_other is not None:
            raise AppError(
                code="IDEMPOTENCY_KEY_CONFLICT",
                message="Idempotency-Key was already used on another milestone in this project.",
                status_code=status.HTTP_409_CONFLICT,
            )

        if milestone.status in TERMINAL_STATUSES:
            raise AppError(
                code="MILESTONE_TERMINAL_STATE",
                message=(
                    f"Authorization cannot be requested in terminal status '{milestone.status}'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        if milestone.status == "AUTHORIZATION_REQUESTED":
            raise AppError(
                code="MILESTONE_ALREADY_REQUESTED",
                message="Authorization has already been requested for this milestone.",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now()
        prev_status = milestone.status
        evaluation = self._evaluate_milestone_rules(
            session, milestone=milestone, project_status=project.status
        )
        if not evaluation.eligible:
            self._apply_evaluation_to_milestone(milestone, evaluation, now=now)
            session.flush()
            self._record_event_and_audit(
                self,
                session,
                milestone=milestone,
                auth=auth,
                event_type="AUTHORIZATION_BLOCKED_HELD",
                audit_action="PAYMENT_AUTHORIZATION_BLOCKED_HELD",
                previous_status=prev_status,
                new_status="HELD",
                hold_reason_codes=evaluation.hold_reason_codes,
                occurred_at=now,
                request_id=request_id,
                geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
                notes="Pre-request revalidation failed; milestone placed on HELD.",
            )
            # Commit durable HELD transition BEFORE raising 409.
            session.commit()
            raise AppError(
                code="MILESTONE_PLACED_ON_HOLD",
                message=(
                    "Eligibility revalidation failed. Milestone has been placed on HELD."
                ),
                status_code=status.HTTP_409_CONFLICT,
                details=[
                    {"code": d.code, "message": d.message} for d in evaluation.hold_details
                ],
            )

        if prev_status != "ELIGIBLE":
            raise AppError(
                code="MILESTONE_NOT_ELIGIBLE",
                message=(
                    f"Milestone must be explicitly evaluated to ELIGIBLE before requesting "
                    f"authorization (current status: '{prev_status}')."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        milestone.status = "AUTHORIZATION_REQUESTED"
        milestone.requested_by = auth.user_id
        milestone.requested_at = now
        milestone.request_idempotency_key = idem_key
        milestone.request_payload_hash = payload_hash
        milestone.hold_reason_codes_json = []
        milestone.hold_details_json = []
        milestone.last_evaluated_at = now
        milestone.version += 1
        session.flush()

        ev = self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="AUTHORIZATION_REQUESTED",
            audit_action="PAYMENT_AUTHORIZATION_REQUESTED",
            previous_status=prev_status,
            new_status="AUTHORIZATION_REQUESTED",
            hold_reason_codes=[],
            occurred_at=now,
            request_id=request_id,
            idempotency_key=idem_key,
            geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
            notes=payload.notes,
            audit_reason=payload.notes,
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        active_count = self._payment_repo.count_active_bindings_by_milestone(
            session, milestone_ids=[reloaded.id]
        ).get(reloaded.id, 0)
        return PaymentMilestoneTransitionResponse(
            milestone=self._to_milestone_dto(reloaded, active_wp_count=active_count),
            mutation_status="REQUESTED",
            event=self._to_event_dto(ev),
            geofence_advisory_summary=evaluation.geofence_summary,
        )

    def authorize_milestone(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        milestone_id: uuid.UUID,
        payload: AuthorizeMilestonePayload,
        idempotency_key: str | None,
        request_id: str | None = None,
    ) -> PaymentMilestoneTransitionResponse:
        self._require_permission(auth, Permission.PAYMENT_AUTHORIZE)
        self._require_role(auth, RoleCode.FINANCE_APPROVER)
        idem_key = _require_idempotency_key(idempotency_key)
        payload_hash = _canonical_payload_hash(
            {
                "notes": payload.notes,
                "geofence_warning_acknowledged": payload.geofence_warning_acknowledged,
            }
        )

        self._acquire_locks(session, project_id=auth.project_id)
        project = self._require_active_project(session, project_id=auth.project_id)
        milestone = self._load_scoped_milestone(
            session, auth=auth, milestone_id=milestone_id, for_update=True
        )

        # Idempotency check BEFORE status guard so safe retries return UNCHANGED.
        if milestone.authorize_idempotency_key == idem_key:
            if milestone.authorize_payload_hash == payload_hash:
                active_count = self._payment_repo.count_active_bindings_by_milestone(
                    session, milestone_ids=[milestone.id]
                ).get(milestone.id, 0)
                return PaymentMilestoneTransitionResponse(
                    milestone=self._to_milestone_dto(milestone, active_wp_count=active_count),
                    mutation_status="UNCHANGED",
                    event=None,
                )
            raise AppError(
                code="IDEMPOTENCY_KEY_CONFLICT",
                message="Idempotency-Key was already used with a different authorize payload.",
                status_code=status.HTTP_409_CONFLICT,
            )
        existing_other = self._payment_repo.get_by_authorize_idempotency_key(
            session, project_id=auth.project_id, idempotency_key=idem_key
        )
        if existing_other is not None:
            raise AppError(
                code="IDEMPOTENCY_KEY_CONFLICT",
                message="Idempotency-Key was already used on another milestone in this project.",
                status_code=status.HTTP_409_CONFLICT,
            )

        if milestone.status == "AUTHORIZED":
            raise AppError(
                code="MILESTONE_ALREADY_AUTHORIZED",
                message="Payment milestone is already AUTHORIZED.",
                status_code=status.HTTP_409_CONFLICT,
            )
        if milestone.status == "CANCELLED":
            raise AppError(
                code="MILESTONE_CANCELLED",
                message="Cancelled milestones cannot be authorized.",
                status_code=status.HTTP_409_CONFLICT,
            )
        if milestone.status != "AUTHORIZATION_REQUESTED":
            raise AppError(
                code="MILESTONE_NOT_REQUESTED",
                message=(
                    "Milestone must be in 'AUTHORIZATION_REQUESTED' status before "
                    f"authorization (current: '{milestone.status}')."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        # Maker-checker enforcement (also structurally enforced by DB CHECK).
        if milestone.requested_by == auth.user_id:
            raise AppError(
                code="MAKER_CHECKER_VIOLATION",
                message="The user who requested authorization cannot also authorize the milestone.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        now = utc_now()
        prev_status = milestone.status
        evaluation = self._evaluate_milestone_rules(
            session, milestone=milestone, project_status=project.status
        )
        if not evaluation.eligible:
            self._apply_evaluation_to_milestone(milestone, evaluation, now=now)
            session.flush()
            self._record_event_and_audit(
                self,
                session,
                milestone=milestone,
                auth=auth,
                event_type="AUTHORIZATION_BLOCKED_HELD",
                audit_action="PAYMENT_AUTHORIZATION_BLOCKED_HELD",
                previous_status=prev_status,
                new_status="HELD",
                hold_reason_codes=evaluation.hold_reason_codes,
                occurred_at=now,
                request_id=request_id,
                geofence_summary=evaluation.geofence_summary.model_dump(mode="json"),
                notes="Pre-authorization revalidation failed; milestone placed on HELD.",
            )
            # Commit durable HELD transition BEFORE raising 409.
            session.commit()
            raise AppError(
                code="MILESTONE_PLACED_ON_HOLD",
                message=(
                    "Eligibility revalidation failed prior to authorization. "
                    "Milestone has been placed on HELD."
                ),
                status_code=status.HTTP_409_CONFLICT,
                details=[
                    {"code": d.code, "message": d.message} for d in evaluation.hold_details
                ],
            )

        # Mandatory Q4.1 geofence acknowledgement ONLY when advisory warnings exist.
        has_warnings = evaluation.geofence_summary.has_geofence_advisory_warning
        if has_warnings and not payload.geofence_warning_acknowledged:
            raise AppError(
                code="GEOFENCE_WARNING_ACKNOWLEDGEMENT_REQUIRED",
                message=(
                    "Advisory geofence warning(s) are present. Finance Approver must explicitly "
                    "set geofence_warning_acknowledged=true before authorizing."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details=[
                    {
                        "code": w.geofence_status,
                        "message": f"Evidence {w.evidence_id} ({w.requirement_code})",
                    }
                    for w in evaluation.geofence_summary.warnings
                ],
            )

        if has_warnings:
            ack_flag = True
            ack_by: uuid.UUID | None = auth.user_id
            ack_at: datetime | None = now
            summary_dict = evaluation.geofence_summary.model_dump(mode="json")
        else:
            ack_flag = False
            ack_by = None
            ack_at = None
            summary_dict = _empty_geofence_summary().model_dump(mode="json")

        # Freeze accepted decision & submission provenance snapshots on active bindings.
        for pkg_res in evaluation.package_results:
            if pkg_res.binding.is_active:
                pkg_res.binding.accepted_decision_id_snapshot = (
                    pkg_res.latest_decision.id if pkg_res.latest_decision is not None else None
                )
                pkg_res.binding.accepted_submission_id_snapshot = (
                    pkg_res.accepted_submission.id
                    if pkg_res.accepted_submission is not None
                    else None
                )

        milestone.status = "AUTHORIZED"
        milestone.authorized_by = auth.user_id
        milestone.authorized_at = now
        milestone.authorize_idempotency_key = idem_key
        milestone.authorize_payload_hash = payload_hash
        milestone.geofence_warning_acknowledged = ack_flag
        milestone.geofence_warning_acknowledged_by = ack_by
        milestone.geofence_warning_acknowledged_at = ack_at
        milestone.hold_reason_codes_json = []
        milestone.hold_details_json = []
        milestone.last_evaluated_at = now
        milestone.version += 1
        session.flush()

        ev = self._record_event_and_audit(
            self,
            session,
            milestone=milestone,
            auth=auth,
            event_type="MILESTONE_AUTHORIZED",
            audit_action="PAYMENT_MILESTONE_AUTHORIZED",
            previous_status=prev_status,
            new_status="AUTHORIZED",
            hold_reason_codes=[],
            occurred_at=now,
            request_id=request_id,
            idempotency_key=idem_key,
            geofence_warning_acknowledged=ack_flag,
            geofence_warning_acknowledged_by=ack_by,
            geofence_warning_acknowledged_at=ack_at,
            geofence_summary=summary_dict,
            notes=payload.notes,
            audit_reason=payload.notes,
            audit_extra={
                "geofence_warning_acknowledged": ack_flag,
                "geofence_warning_count": evaluation.geofence_summary.warning_count,
                "is_internal_authorization_only": True,
            },
        )
        session.commit()
        reloaded = self._payment_repo.get_by_id_in_project(
            session, milestone_id=milestone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        active_count = self._payment_repo.count_active_bindings_by_milestone(
            session, milestone_ids=[reloaded.id]
        ).get(reloaded.id, 0)
        return PaymentMilestoneTransitionResponse(
            milestone=self._to_milestone_dto(reloaded, active_wp_count=active_count),
            mutation_status="AUTHORIZED",
            event=self._to_event_dto(ev),
            geofence_advisory_summary=GeofenceAdvisorySummaryRead.model_validate(summary_dict),
        )
