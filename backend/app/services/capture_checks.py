"""Verification logic for the capture protocol, independent of the advisory legacy result."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models.capture import CaptureSession
from app.repositories.geofence_repository import GeofenceRepository
from app.schemas.capture import Assessment, Envelope, Policy
from app.services.capture_service import error
from app.services.zone_resolver_service import coerce_zone_mode


def milliseconds(t: datetime) -> int:
    return int(t.timestamp() * 1000)


def check_clock(e: Envelope, s: CaptureSession) -> None:
    assert s.received_at
    if not (
        milliseconds(s.issued_at) - 5000
        <= e.start_ms
        <= e.end_ms
        <= milliseconds(s.received_at) + 5000
    ):
        raise error("CAPTURE_CLOCK", "Check automatic time on your phone and recapture.")
    start, end = e.start_elapsed_ms, e.end_elapsed_ms
    f = e.fix
    if e.channel == "NATIVE_ANDROID":
        if (
            start is None
            or end is None
            or end < start
            or abs((end - start) - (e.end_ms - e.start_ms)) > 1000
            or (
                f
                and (
                    f.source != "FUSED"
                    or f.precision == "BROWSER"
                    or f.elapsed_ms is None
                    or f.elapsed_ms > start
                    or abs((start - f.elapsed_ms) - (e.start_ms - f.time_ms)) > 1000
                )
            )
            or (
                e.orientation
                and (
                    e.orientation.source != "ROTATION_VECTOR"
                    or not start - 5000 <= e.orientation.time_ms <= end
                )
            )
        ):
            raise error("CAPTURE_TIMING_INVALID")
    elif (
        start is not None
        or end is not None
        or (
            f
            and (
                f.source != "BROWSER"
                or f.precision != "BROWSER"
                or f.mock is not None
                or f.elapsed_ms is not None
                or f.time_ms > e.start_ms
            )
        )
        or (e.orientation and e.orientation.source != "BROWSER")
    ):
        raise error("CAPTURE_CHANNEL_INVALID")


def location_json(e: Envelope) -> str:
    f = e.fix

    def iso(ms: int) -> str:
        return datetime.fromtimestamp(ms / 1000, UTC).isoformat()

    data: dict[str, Any] = {
        "capture_method": "IN_APP_CAMERA",
        "photo_captured_at": iso(e.start_ms),
        "location_status": "POSITION_UNAVAILABLE",
        "location_provenance": "NONE",
    }
    if f and e.start_ms - f.time_ms <= 300000:
        data.update(
            location_status="ACQUIRED",
            location_provenance="CAPTURE_TIME_DEVICE_FIX",
            latitude=f.lat_e7 / 1e7,
            longitude=f.lon_e7 / 1e7,
            accuracy_m=f.accuracy_mm / 1000,
            location_acquired_at=iso(f.time_ms),
        )
    elif f:
        data.update(location_status="STALE")
    return json.dumps(data)


def assess(db: Session, s: CaptureSession, e: Envelope, p: Policy) -> Assessment:
    assert s.verdict
    device = s.verdict["status"]
    f = e.fix
    native = e.channel == "NATIVE_ANDROID"
    age = None
    location = "LOCATION_UNAVAILABLE"
    if f:
        age = (
            e.start_elapsed_ms - f.elapsed_ms
            if e.start_elapsed_ms is not None and f.elapsed_ms is not None
            else e.start_ms - f.time_ms
        )
        if f.mock:
            location = "MOCK_LOCATION_SIGNAL"
        elif age > p.age_ms or f.time_ms < milliseconds(s.issued_at) - 5000:
            location = "STALE_LOCATION"
        elif (
            f.precision == "APPROXIMATE"
            or f.accuracy_mm > p.maximum_m * 1000
            or (native and f.samples < p.samples)
        ):
            location = "LOW_ACCURACY"
        else:
            measurement = GeofenceRepository().measure_point_against_work_zone(
                db,
                work_zone_id=s.zone_id,
                project_id=s.project_id,
                longitude=f.lon_e7 / 1e7,
                latitude=f.lat_e7 / 1e7,
                zone_mode=coerce_zone_mode(s.zone_mode),
            )
            if (
                measurement
                and measurement.zone_context.is_usable_polygon
                and measurement.is_covered is not None
                and measurement.distance_to_boundary_m is not None
            ):
                if measurement.distance_to_boundary_m <= f.accuracy_mm / 1000 + p.margin_m:
                    location = "BOUNDARY_UNCERTAIN"
                elif measurement.is_covered:
                    location = "WITHIN_ZONE_CONFIDENT"
                else:
                    location = "OUTSIDE_ZONE"
    reasons = [] if location == "WITHIN_ZONE_CONFIDENT" else [location]
    if not native:
        reasons.append("BROWSER_ORIGIN")
    elif device != "MEETS_DEVICE_INTEGRITY":
        reasons.append(device)
    reject = bool(
        (p.geofence == "ENFORCE" and location != "WITHIN_ZONE_CONFIDENT")
        or (
            (p.attestation == "ENFORCE" or p.android_required)
            and device != "MEETS_DEVICE_INTEGRITY"
        )
    )
    assurance = (
        "REJECTED"
        if reject
        else "BROWSER_ORIGIN"
        if not native
        else "NATIVE_REVIEW_REQUIRED"
        if reasons
        else "NATIVE_ATTESTED"
    )
    return Assessment.model_validate(
        dict(
            channel=e.channel,
            assurance=assurance,
            location_result=location,
            device=device,
            mock=f.mock if f else None,
            age_ms=age,
            accuracy_mm=f.accuracy_mm if f else None,
            orientation_available=e.orientation is not None,
            reasons=reasons,
            review_required=bool(reasons) and not reject,
        )
    )
