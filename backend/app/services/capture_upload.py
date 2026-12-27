"""Orchestrate claim and external work separately from locked evidence creation."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.db.base import utc_now
from app.schemas.capture import Envelope
from app.schemas.evidence import EvidenceUploadResponse
from app.services.capture_checks import check_clock, location_json
from app.services.capture_service import Capture, error
from app.services.integrity import GoogleVerifier, Verifier


def submit(
    c: Capture,
    requirement: UUID,
    data: bytes,
    mime: str | None,
    sha: str,
    raw: str,
    token: str | None,
    settings: Settings,
    verifier: Verifier | None = None,
) -> EvidenceUploadResponse:
    if len(raw) > 8192 or (token and len(token) > 32768):
        raise error("CAPTURE_TOO_LARGE")
    try:
        e = Envelope.model_validate_json(raw)
    except ValidationError:
        raise error("INVALID_CAPTURE_ENVELOPE") from None
    if token and e.channel != "NATIVE_ANDROID":
        raise error("CAPTURE_CHANNEL_INVALID")
    previous = c.claim(e, requirement, sha)
    if previous:
        ev = c.service._evidence_repo.get_evidence_with_telemetry(c.db, evidence_id=previous)
        if not ev:
            raise error("CAPTURE_UNAVAILABLE")
        return EvidenceUploadResponse(
            evidence=c.service.to_evidence_dto(ev),
            checklist=c.service.get_checklist(
                c.db, auth=c.auth, work_package_id=c.wp_id, policy=c.policy
            ),
        )
    try:
        row = c.current(e.session_id)
        check_clock(e, row)
        row.timing = dict(
            start_ms=e.start_ms,
            end_ms=e.end_ms,
            start_elapsed_ms=e.start_elapsed_ms,
            end_elapsed_ms=e.end_elapsed_ms,
            fix_elapsed_ms=e.fix.elapsed_ms if e.fix else None,
            samples=e.fix.samples if e.fix else 0,
            source=e.fix.source if e.fix else None,
            precision=e.fix.precision if e.fix else None,
            orientation=e.orientation.model_dump() if e.orientation else None,
        )
        issued = row.issued_at
        cached = row.verdict
        c.db.commit()
        if not cached:
            verdict: dict[str, Any] = {"status": "NOT_EVALUATED"}
            if token and c.policy.google:
                verdict = (verifier or GoogleVerifier()).verify(
                    token, c.policy, e.digest(), issued, utc_now()
                )
            if verdict["status"] == "UNAVAILABLE" and c.policy.native_only:
                raise AppError(
                    code="INTEGRITY_UNAVAILABLE",
                    message="Reconnect and retry verification.",
                    status_code=503,
                )
            row = c.current(e.session_id)
            row.verdict = verdict
            c.db.commit()
        return c.service.upload_evidence(
            c.db,
            auth=c.auth,
            work_package_id=c.wp_id,
            requirement_id=requirement,
            raw_bytes=data,
            declared_content_type=mime,
            raw_filename="capture.jpg",
            settings=settings,
            raw_location_metadata=location_json(e),
            request_id=c.request_id,
            capture=(c, e),
        )
    except AppError as exc:
        c.release(e.session_id, exc.code if exc.status_code < 500 else None)
        raise
    except Exception:
        c.release(e.session_id)
        raise
