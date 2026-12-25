"""Shared test helpers for Payment Phase 1 Increment 2 backend test suites."""
from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.permissions import PlatformRoleCode, RoleCode
from app.core.security import hash_password, normalize_email
from app.models.activity_type import ActivityType
from app.models.ai_finding import AIFinding
from app.models.contractor import Contractor
from app.models.evidence import Evidence
from app.models.evidence_geofence_check import EvidenceGeofenceCheck
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.human_decision import HumanDecision
from app.models.platform_role import PlatformRole
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.role import Role
from app.models.user import User
from app.models.user_platform_role import UserPlatformRole
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.storage.seaweedfs_s3 import StorageObjectNotFoundError

DEFAULT_TEST_PASSWORD = "PayTestPassword!2026"


class FakeEvidenceStorage:
    """In-memory EvidenceObjectStorage stub for milestone-scoped download tests."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_object(self, *, object_key: str, data: bytes, content_type: str) -> None:
        _ = content_type
        self.objects[object_key] = data

    def get_object(self, *, object_key: str) -> bytes:
        if object_key not in self.objects:
            raise StorageObjectNotFoundError("Object missing in fake storage.")
        return self.objects[object_key]

    def delete_object(self, *, object_key: str) -> None:
        self.objects.pop(object_key, None)

    def ensure_bucket_exists(self) -> None:
        return None

    def head_bucket(self) -> None:
        return None


def make_test_settings(db_url: str) -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=db_url,
        JWT_SECRET_KEY="payment-inc2-test-secret-key-min-32-chars",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
        SMTP_ENABLED=False,
        AUTH_RATE_LIMIT_MAX_ATTEMPTS=200,
        INVITATION_RATE_LIMIT_MAX_ATTEMPTS=200,
    )


def seed_user(
    session: Session,
    settings: Settings,
    *,
    email: str,
    name: str,
    is_active: bool = True,
) -> User:
    user = User(
        email=normalize_email(email),
        display_name=name,
        password_hash=hash_password(DEFAULT_TEST_PASSWORD, settings),
        is_active=is_active,
    )
    session.add(user)
    session.flush()
    return user


def grant_platform_admin(session: Session, user: User) -> UserPlatformRole:
    role = session.scalar(
        select(PlatformRole).where(
            PlatformRole.code == PlatformRoleCode.PLATFORM_ADMINISTRATOR.value
        )
    )
    assert role is not None
    upr = UserPlatformRole(user_id=user.id, platform_role_id=role.id, is_active=True)
    session.add(upr)
    session.flush()
    return upr


def seed_project(
    session: Session,
    *,
    name: str,
    creator: User,
    status: str = "ACTIVE",
) -> Project:
    proj = Project(name=name, status=status, created_by=creator.id)
    session.add(proj)
    session.flush()
    return proj


def seed_contractor(
    session: Session,
    *,
    name: str,
    project: Project,
) -> Contractor:
    contractor = Contractor(name=name, status="ACTIVE")
    session.add(contractor)
    session.flush()
    session.add(
        ProjectContractor(project_id=project.id, contractor_id=contractor.id, is_active=True)
    )
    session.flush()
    return contractor


def seed_membership(
    session: Session,
    *,
    user: User,
    project: Project,
    role_code: RoleCode,
    contractor: Contractor | None = None,
) -> UserProjectRole:
    role = session.scalar(select(Role).where(Role.code == role_code.value))
    assert role is not None
    mem = UserProjectRole(
        user_id=user.id,
        project_id=project.id,
        role_id=role.id,
        contractor_id=contractor.id if contractor is not None else None,
        is_active=True,
    )
    session.add(mem)
    session.flush()
    return mem


def seed_work_zone(
    session: Session,
    *,
    project: Project,
    creator: User,
    name: str = "Zone A",
) -> WorkZone:
    wz = WorkZone(
        project_id=project.id,
        name=name,
        status="ACTIVE",
        geometry=func.ST_GeomFromText(
            "MULTIPOLYGON(((77.59 12.97, 77.60 12.97, 77.60 12.98, 77.59 12.98, 77.59 12.97)))",
            4326,
        ),
        created_by=creator.id,
    )
    session.add(wz)
    session.flush()
    return wz


def get_road_cutting_activity(session: Session) -> ActivityType:
    act = session.scalar(select(ActivityType).where(ActivityType.code == "ROAD_CUTTING"))
    assert act is not None
    return act


def seed_work_package(
    session: Session,
    *,
    project: Project,
    contractor: Contractor,
    work_zone: WorkZone,
    creator: User,
    title: str,
    status: str = "ACCEPTED",
    activity_type: ActivityType | None = None,
    assigned_engineer: User | None = None,
) -> WorkPackage:
    act = activity_type or get_road_cutting_activity(session)
    start = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    wp = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        assigned_zone_mode="DYNAMIC",
        work_zone_id=work_zone.id,
        static_zone_id=None,
        activity_type_id=act.id,
        assigned_engineer_id=assigned_engineer.id if assigned_engineer is not None else None,
        title=title,
        status=status,
        planned_start_at=start,
        planned_end_at=start + timedelta(hours=4),
        created_by=creator.id,
    )
    session.add(wp)
    session.flush()
    return wp


def get_global_required_specs(
    session: Session,
    *,
    activity_type_id: uuid.UUID,
) -> list[EvidenceRequirement]:
    rows = session.scalars(
        select(EvidenceRequirement)
        .where(
            EvidenceRequirement.project_id.is_(None),
            EvidenceRequirement.activity_type_id == activity_type_id,
            EvidenceRequirement.is_active.is_(True),
            EvidenceRequirement.is_required.is_(True),
        )
        .order_by(EvidenceRequirement.display_order.asc(), EvidenceRequirement.code.asc())
    ).all()
    return list(rows)


def _snapshot_from_reqs(reqs: list[EvidenceRequirement]) -> list[dict[str, Any]]:
    return [
        {
            "requirement_id": str(r.id),
            "code": r.code,
            "label": r.label,
            "description": r.description,
            "photo_guidance": r.photo_guidance,
            "scope": "GLOBAL",
            "overrides_global": False,
            "is_required": r.is_required,
            "display_order": r.display_order,
        }
        for r in reqs
    ]


def seed_accepted_package_with_evidence(
    session: Session,
    *,
    wp: WorkPackage,
    submitter: User,
    inspector: User,
    storage: FakeEvidenceStorage | None = None,
    omit_last_evidence: bool = False,
    geofence_status: str | None = "WITHIN_ZONE",
    work_zone: WorkZone | None = None,
    submission_status: str = "SUBMITTED",
    decision_outcome: str = "ACCEPTED",
) -> tuple[EvidenceSubmission, HumanDecision, list[Evidence]]:
    reqs = get_global_required_specs(session, activity_type_id=wp.activity_type_id)
    assert reqs, "Expected seeded global required evidence specs for activity."
    snapshot = _snapshot_from_reqs(reqs)
    sub = EvidenceSubmission(
        work_package_id=wp.id,
        submitted_by=submitter.id,
        submission_number=1,
        status=submission_status,
        submitted_at=datetime(2026, 12, 2, 10, 0, tzinfo=UTC),
        checklist_snapshot_json=snapshot,
    )
    session.add(sub)
    session.flush()

    upload_reqs = reqs[:-1] if omit_last_evidence else reqs
    created_ev: list[Evidence] = []
    for idx, req in enumerate(upload_reqs):
        payload = f"fake-jpeg-bytes-{wp.id}-{req.code}-{idx}".encode()
        sha = hashlib.sha256(payload).hexdigest()
        obj_key = f"projects/{wp.project_id}/wp/{wp.id}/{uuid.uuid4().hex}.jpg"
        if storage is not None:
            storage.put_object(object_key=obj_key, data=payload, content_type="image/jpeg")
        ev = Evidence(
            submission_id=sub.id,
            work_package_id=wp.id,
            requirement_id=req.id,
            object_key=obj_key,
            original_filename=f"{req.code.lower()}.jpg",
            content_type="image/jpeg",
            size_bytes=len(payload),
            sha256=sha,
            width=640,
            height=480,
            uploaded_by=submitter.id,
            uploaded_at=datetime(2026, 12, 2, 9, 30, tzinfo=UTC),
            status="STORED",
        )
        session.add(ev)
        session.flush()
        created_ev.append(ev)

        if geofence_status is not None:
            gf = EvidenceGeofenceCheck(
                evidence_id=ev.id,
                assigned_zone_mode="DYNAMIC",
                work_zone_id=work_zone.id if work_zone is not None else wp.work_zone_id,
                static_zone_id=None,
                evaluation_sequence=1,
                geofence_status=geofence_status,
                location_provenance="DEVICE_GPS",
                reported_accuracy_m=10.0,
                max_accuracy_threshold_m=50.0,
                distance_to_boundary_m=5.0,
                is_point_within_geometry=(geofence_status == "WITHIN_ZONE"),
                zone_geometry_sha256="a" * 64,
                zone_updated_at_evaluated=datetime(2026, 12, 1, 8, 0, tzinfo=UTC),
                trigger_source="UPLOAD",
                evaluated_by_user_id=submitter.id,
                evaluated_at=datetime(2026, 12, 2, 9, 31, tzinfo=UTC),
                reason=f"Advisory test check: {geofence_status}",
            )
            session.add(gf)
            session.flush()

    decision = HumanDecision(
        work_package_id=wp.id,
        submission_id=sub.id,
        inspector_id=inspector.id,
        decision=decision_outcome,
        comments="Human QA verification recorded.",
        evidence_ids_json=[str(e.id) for e in created_ev],
        decided_at=datetime(2026, 12, 2, 11, 0, tzinfo=UTC),
    )
    session.add(decision)
    session.flush()
    return sub, decision, created_ev


def seed_ai_finding_satisfied(session: Session, *, evidence: Evidence) -> AIFinding:
    finding = AIFinding(
        evidence_id=evidence.id,
        provider_id="fake-ai",
        model_name="fake-model",
        preprocessing_version="1.0",
        status="COMPLETED",
        evaluation_sequence=1,
        criterion_findings_json=[
            {"criterion": "surface", "outcome": "VISIBLY_SATISFIED", "confidence": 0.99}
        ],
        completed_at=datetime(2026, 12, 2, 10, 5, tzinfo=UTC),
    )
    session.add(finding)
    session.flush()
    return finding


def login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": DEFAULT_TEST_PASSWORD},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
