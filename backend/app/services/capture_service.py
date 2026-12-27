"""Scoped, replay-safe capture. Finalization runs in the existing evidence transaction."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import ProjectAuthContext, RoleCode
from app.db.base import utc_now
from app.models.capture import CaptureSession
from app.models.user import User
from app.models.work_package import WorkPackage
from app.repositories.audit_repository import AuditRepository
from app.repositories.geofence_repository import GeofenceRepository
from app.schemas.capture import Envelope, Policy, Receipt, SessionInfo, Start
from app.services.authorization_service import AuthorizationService
from app.services.zone_resolver_service import ZoneResolverService, coerce_zone_mode

if TYPE_CHECKING:
    from app.services.evidence_service import EvidenceService


def error(code: str, message: str = "Start a new on-site capture.") -> AppError:
    return AppError(code=code, message=message, status_code=409)


def snapshot(db: Session, wp: WorkPackage) -> tuple[str, UUID, str]:
    mode = coerce_zone_mode(wp.assigned_zone_mode)
    zone = ZoneResolverService().resolve_composite(
        db, project_id=wp.project_id, zone_id=wp.effective_zone_id, zone_mode=mode, for_update=True
    )
    ctx = GeofenceRepository().get_zone_geometry_context(
        db, project_id=wp.project_id, work_zone_id=wp.effective_zone_id, zone_mode=mode
    )
    if not zone or not ctx or not ctx.is_usable_polygon:
        raise error("ZONE_UNAVAILABLE", "Ask the administrator to check the assigned boundary.")
    return mode, zone.zone_id, hashlib.sha256(zone.geometry_raw_wkb).hexdigest()


class Capture:
    def __init__(
        self,
        db: Session,
        auth: ProjectAuthContext,
        wp_id: UUID,
        policy: Policy,
        request_id: str | None,
        service: EvidenceService,
    ):
        self.db = db
        self.auth = auth
        self.wp_id = wp_id
        self.policy = policy
        self.request_id = request_id
        self.service = service

    def audit(self, s: CaptureSession) -> None:
        AuditRepository().create_event(
            self.db,
            project_id=s.project_id,
            actor_user_id=self.auth.user_id,
            actor_role_code=self.auth.role_code.value,
            action="CAPTURE_" + s.status,
            entity_type="capture_session",
            entity_id=str(s.id),
            request_id=self.request_id,
            details={
                "work_package_id": str(self.wp_id),
                "policy_version": s.policy["version"],
                "reason": s.reason,
                "reasons": (s.assessment or {}).get("reasons", []),
                "location_result": (s.assessment or {}).get("location_result"),
                "channel": s.channel,
                "evidence_id": str(s.evidence_id) if s.evidence_id else None,
            },
        )

    def issue(self, body: Start, max_bytes: int) -> SessionInfo:
        p = self.policy
        if not p.active(self.auth.project_id):
            raise error("CAPTURE_DISABLED", "On-site verification is disabled for this project.")
        if p.native_only and body.channel != "NATIVE_ANDROID":
            raise error("ANDROID_REQUIRED", "Open the verified Android application.")
        wp = self.service.capture_scope(self.db, self.auth, self.wp_id, body.requirement_id)
        mode, zid, digest = snapshot(self.db, wp)
        challenge = secrets.token_urlsafe(32)
        now = utc_now()
        s = CaptureSession(
            id=uuid4(),
            user_id=self.auth.user_id,
            project_id=self.auth.project_id,
            work_package_id=self.wp_id,
            requirement_id=body.requirement_id,
            zone_id=zid,
            zone_mode=mode,
            zone_digest=digest,
            challenge_hash=hashlib.sha256(challenge.encode()).hexdigest(),
            channel=body.channel,
            policy=p.model_dump(),
            status="ISSUED",
            issued_at=now,
            expires_at=now + timedelta(seconds=p.ttl_s),
        )
        self.db.add(s)
        self.audit(s)
        result = SessionInfo(
            session_id=s.id,
            challenge=challenge,
            issued_at=now,
            expires_at=s.expires_at,
            zone_mode=mode,
            zone_id=zid,
            zone_digest=digest,
            policy=p.public(),
            max_bytes=max_bytes,
        )
        self.db.commit()
        return result

    def locked(self, sid: UUID) -> CaptureSession:
        s = self.db.scalar(
            select(CaptureSession)
            .where(
                CaptureSession.id == sid,
                CaptureSession.project_id == self.auth.project_id,
                CaptureSession.work_package_id == self.wp_id,
                CaptureSession.user_id == self.auth.user_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if s is None:
            raise AppError(
                code="CAPTURE_NOT_FOUND", message="Capture unavailable.", status_code=404
            )
        return s

    def receipt(self, sid: UUID, cancel: bool = False) -> Receipt:
        self.service.check_capture_access(self.db, self.auth, self.wp_id)
        s = self.locked(sid)
        now = utc_now()
        if (
            s.status in ("ISSUED", "RECEIVED", "VERIFYING")
            and (not s.lease_until or s.lease_until <= now)
            and (now >= s.expires_at or cancel)
        ):
            s.status = "EXPIRED" if now >= s.expires_at else "CANCELLED"
            s.decided_at = now
            self.audit(s)
        result = Receipt.model_validate(s, from_attributes=True)
        self.db.commit()
        return result

    def reject(self, s: CaptureSession, code: str) -> None:
        s.status = "REJECTED"
        s.reason = code
        s.decided_at = utc_now()
        self.audit(s)
        self.db.commit()
        guidance = {
            "OUTSIDE_ZONE": "Move inside the assigned zone and take a new photo.",
            "BOUNDARY_UNCERTAIN": "Move farther inside the zone and retry.",
            "LOW_ACCURACY": "Allow precise location and retry in an open area.",
            "STALE_LOCATION": "Acquire a fresh location and take a new photo.",
            "MOCK_LOCATION_SIGNAL": "Disable mock locations and recapture.",
            "CAPTURE_CLOCK": "Check automatic time on your phone and recapture.",
            "CAPTURE_POLICY_CHANGED": "Project policy changed. Refresh and start a new capture.",
        }
        raise error(code, guidance.get(code, "Capture rejected. Check the app and recapture."))

    def claim(self, e: Envelope, requirement: UUID, sha: str) -> UUID | None:
        self.service.check_capture_access(self.db, self.auth, self.wp_id)
        s = self.locked(e.session_id)
        if (
            e.project_id != s.project_id
            or e.work_package_id != s.work_package_id
            or requirement != s.requirement_id
            or e.requirement_id != requirement
            or e.channel != s.channel
            or not hmac.compare_digest(
                hashlib.sha256(e.challenge.encode()).hexdigest(), s.challenge_hash
            )
        ):
            raise error("CAPTURE_BINDING_MISMATCH")
        digest = e.digest()
        if s.request_hash and (s.request_hash != digest or s.incoming_sha256 != sha):
            raise error("CAPTURE_REPLAY")
        if s.evidence_id:
            return s.evidence_id
        now = utc_now()
        if s.status in ("CANCELLED", "EXPIRED", "REJECTED"):
            raise error(s.reason or "CAPTURE_" + s.status)
        if s.lease_until and s.lease_until > now:
            raise error("CAPTURE_BUSY", "Verification in progress. Check the receipt shortly.")
        if now >= s.expires_at:
            s.status = "EXPIRED"
            s.decided_at = now
            self.audit(s)
            self.db.commit()
            raise error("CAPTURE_EXPIRED")
        self.service.capture_scope(self.db, self.auth, self.wp_id, requirement)
        if s.policy != self.policy.model_dump():
            self.reject(s, "CAPTURE_POLICY_CHANGED")
        if not s.request_hash:
            s.status = "RECEIVED"
            s.request_hash = digest
            s.received_at = now
            s.incoming_sha256 = sha
            self.audit(s)
        if sha != e.image_sha256:
            self.reject(s, "CAPTURE_IMAGE_MISMATCH")
        self.attempt = uuid4()
        s.attempt = self.attempt
        s.lease_until = now + timedelta(seconds=60)
        s.status = "VERIFYING"
        self.audit(s)
        self.db.commit()
        return None

    def current(self, sid: UUID) -> CaptureSession:
        s = self.locked(sid)
        if s.status != "VERIFYING" or s.attempt != self.attempt:
            raise error("CAPTURE_REPLAY")
        return s

    def release(self, sid: UUID, reason: str | None = None) -> None:
        self.db.rollback()
        s = self.locked(sid)
        if s.status == "VERIFYING" and s.attempt == self.attempt:
            if reason:
                self.reject(s, reason)
            s.lease_until = None
        self.db.commit()

    def recheck(self, e: Envelope, wp: WorkPackage) -> CaptureSession:
        user = self.db.get(User, self.auth.user_id, populate_existing=True)
        if not user:
            raise error("CAPTURE_ACCESS_CHANGED")
        current = AuthorizationService().resolve_project_context(
            self.db,
            user=user,
            project_id=self.auth.project_id,
            required_roles=(RoleCode.FIELD_ENGINEER,),
        )
        if (
            current.membership_id != self.auth.membership_id
            or current.contractor_id != self.auth.contractor_id
        ):
            raise error("CAPTURE_ACCESS_CHANGED")
        s = self.current(e.session_id)
        if snapshot(self.db, wp) != (s.zone_mode, s.zone_id, s.zone_digest):
            self.reject(s, "CAPTURE_ZONE_CHANGED")
        return s
