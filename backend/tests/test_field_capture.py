"""Exercise the real assigned-engineer HTTP flow on the isolated PostGIS fixture."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.permissions import RoleCode
from app.models.capture import CaptureSession
from app.models.evidence_requirement import EvidenceRequirement
from app.schemas.capture import Policy
from tests.test_evidence_storage_and_checklist import (
    _activity_by_code,
    _assign_role,
    _login_headers,
    _make_jpeg_bytes,
    _seed_contractor,
    _seed_project,
    _seed_user,
    _seed_wp,
    _seed_zone,
)
from tests.test_evidence_storage_and_checklist import (
    api_client as api_client,
)
from tests.test_evidence_storage_and_checklist import (
    day14_settings as day14_settings,
)
from tests.test_evidence_storage_and_checklist import (
    db_connection as db_connection,
)
from tests.test_evidence_storage_and_checklist import (
    db_session as db_session,
)
from tests.test_evidence_storage_and_checklist import (
    mem_storage as mem_storage,
)


@pytest.fixture
def site(api_client, db_session, day14_settings, monkeypatch):
    db = db_session
    tag = uuid4().hex[:8]
    monkeypatch.setattr(day14_settings, "FIELD_CAPTURE", Policy(enabled=True))
    owner, fe, other = [
        _seed_user(db, day14_settings, email=f"{name}-{tag}@ex.com", name=name)
        for name in ("owner", "engineer", "other")
    ]
    project = _seed_project(db, name="Capture" + tag, creator=owner)
    contractor = _seed_contractor(db, project=project, name="Crew" + tag, added_by=owner)
    _assign_role(db, user=owner, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    for engineer in (fe, other):
        _assign_role(
            db,
            user=engineer,
            project=project,
            role_code=RoleCode.FIELD_ENGINEER,
            contractor=contractor,
        )
    zone = _seed_zone(db, project=project, creator=owner, name="Capture")
    act = _activity_by_code(db, "ROAD_RESTORATION")
    wp = _seed_wp(
        db,
        project=project,
        contractor=contractor,
        zone=zone,
        activity=act,
        creator=owner,
        title="Field",
        status_value="EVIDENCE_PENDING",
        assigned_engineer=fe,
    )
    rid = db.scalars(
        select(EvidenceRequirement.id).where(EvidenceRequirement.activity_type_id == act.id)
    ).first()
    path = f"/api/v1/projects/{project.id}/work-packages/{wp.id}"
    return (
        path,
        {"requirement_id": str(rid), "channel": "BROWSER_PWA"},
        [_login_headers(api_client, email=u.email) for u in (fe, owner, other)],
        wp,
    )


def test_session(site, api_client, db_session):
    path, body, (fe, admin, other), wp = site
    path += "/capture-sessions"
    assert api_client.post(path, json=body).status_code == 401
    for h in (admin, other):
        assert api_client.post(path, json=body, headers=h).status_code == 403
    assert (
        api_client.post(
            path.replace(str(wp.project_id), str(uuid4())), json=body, headers=fe
        ).status_code
        == 403
    )
    assert (
        api_client.post(path.replace(str(wp.id), str(uuid4())), json=body, headers=fe).status_code
        == 404
    )
    assert (
        api_client.post(path, json=dict(body, requirement_id=str(uuid4())), headers=fe).status_code
        == 422
    )
    r = api_client.post(path, json=body, headers=fe)
    assert r.status_code == 201
    result = r.json()
    sid = result["session_id"]
    row = db_session.scalar(select(CaptureSession))
    assert row.challenge_hash == hashlib.sha256(result["challenge"].encode()).hexdigest()
    assert row.expires_at - row.issued_at == timedelta(minutes=5)
    url = path + "/" + sid
    assert "challenge" not in api_client.get(url, headers=fe).json()
    assert api_client.delete(url, headers=fe).json()["status"] == "CANCELLED"
    wp.status = "IN_PROGRESS"
    db_session.flush()
    assert api_client.post(path, json=body, headers=fe).status_code == 409


def packet(site, client, channel="BROWSER_PWA"):
    path, body, (fe, _, _), wp = site
    body = dict(body, channel=channel)
    r = client.post(path + "/capture-sessions", json=body, headers=fe)
    assert r.status_code == 201
    session = r.json()
    from app.db.base import utc_now

    ms = int(utc_now().timestamp() * 1000)
    image = _make_jpeg_bytes(orientation=6, artist="remove me")
    env = dict(
        **body,
        v=1,
        session_id=session["session_id"],
        challenge=session["challenge"],
        capture_id=str(uuid4()),
        project_id=str(wp.project_id),
        work_package_id=str(wp.id),
        image_sha256=hashlib.sha256(image).hexdigest(),
        start_ms=ms,
        end_ms=ms,
        start_elapsed_ms=None,
        end_elapsed_ms=None,
        orientation=None,
        fix=dict(
            lat_e7=50000,
            lon_e7=50000,
            accuracy_mm=5000,
            time_ms=ms,
            elapsed_ms=None,
            samples=1,
            precision="BROWSER",
            source="BROWSER",
            mock=None,
        ),
    )
    if channel == "NATIVE_ANDROID":
        env.update(start_elapsed_ms=40000, end_elapsed_ms=40000)
        env["fix"].update(
            source="FUSED", elapsed_ms=40000, precision="PRECISE", samples=3, mock=False
        )

    def send(data=image, **extra):
        return client.post(
            path + "/evidence",
            headers=fe,
            files={"file": ("photo.jpg", data, "image/jpeg")},
            data={
                "requirement_id": body["requirement_id"],
                "capture_envelope": json.dumps(env),
                **extra,
            },
        )

    return env, send


@pytest.mark.parametrize(
    ("lon", "accuracy", "expected"),
    [
        (50000, 5000, "WITHIN_ZONE_CONFIDENT"),
        (30, 5000, "BOUNDARY_UNCERTAIN"),
        (-30, 5000, "BOUNDARY_UNCERTAIN"),
        (-50000, 5000, "OUTSIDE_ZONE"),
        (50000, 26000, "LOW_ACCURACY"),
    ],
)
def test_geography(site, api_client, db_session, lon, accuracy, expected):
    env, send = packet(site, api_client)
    env["fix"].update(lon_e7=lon, accuracy_mm=accuracy)
    r = send()
    assert r.status_code == 201
    ev = r.json()["evidence"]
    assert ev["capture"]["location_result"] == expected
    assert ev["capture"]["assurance"] == "BROWSER_ORIGIN"
    assert ev["sha256"] != env["image_sha256"]
    assert send().json()["evidence"]["id"] == ev["id"]
    env["capture_id"] = str(uuid4())
    assert send().json()["error"]["code"] == "CAPTURE_REPLAY"
    from app.models.audit_event import AuditEvent

    assert (
        len(
            list(
                db_session.scalars(
                    select(AuditEvent).where(AuditEvent.action == "CAPTURE_REVIEW_REQUIRED")
                )
            )
        )
        == 1
    )


def test_reject(site, api_client, db_session):
    env, send = packet(site, api_client)
    assert send(b"altered").json()["error"]["code"] == "CAPTURE_IMAGE_MISMATCH"
    assert send().status_code == 409
    env, send = packet(site, api_client)
    env["project_id"] = str(uuid4())
    assert send().json()["error"]["code"] == "CAPTURE_BINDING_MISMATCH"
    env, send = packet(site, api_client)
    from uuid import UUID

    s = db_session.get(CaptureSession, UUID(env["session_id"]))
    s.issued_at -= timedelta(hours=1)
    s.expires_at -= timedelta(hours=1)
    db_session.flush()
    assert send().json()["error"]["code"] == "CAPTURE_EXPIRED"


@pytest.mark.parametrize(
    "signal", ["MOCK_LOCATION_SIGNAL", "STALE_LOCATION", "LOCATION_UNAVAILABLE", "LOW_ACCURACY"]
)
def test_native_quality(site, api_client, signal):
    env, send = packet(site, api_client, "NATIVE_ANDROID")
    if signal == "MOCK_LOCATION_SIGNAL":
        env["fix"]["mock"] = True
    elif signal == "STALE_LOCATION":
        env["fix"]["elapsed_ms"] -= 11000
        env["fix"]["time_ms"] -= 11000
    elif signal == "LOW_ACCURACY":
        env["fix"]["precision"] = "APPROXIMATE"
    else:
        env["fix"] = None
    r = send()
    assert r.status_code == 201
    result = r.json()["evidence"]["capture"]
    assert result["device"] == "NOT_EVALUATED"
    assert result["location_result"] == signal
    assert result["review_required"] is True


def test_decoded_verdict_retry_is_outside_transaction(
    site, api_client, day14_settings, monkeypatch, db_session, mem_storage
):
    from app.storage.seaweedfs_s3 import StorageUnavailableError
    from tests.test_capture_integrity import TestOnlyVerifier

    calls = []

    class RecordingVerifier(TestOnlyVerifier):
        def verify(self, *args):
            assert not db_session.in_transaction()
            calls.append(True)
            return super().verify(*args)

    monkeypatch.setattr(day14_settings, "FIELD_CAPTURE", Policy(enabled=True, google=True))
    monkeypatch.setattr("app.services.capture_upload.GoogleVerifier", RecordingVerifier)
    env, send = packet(site, api_client, "NATIVE_ANDROID")
    mem_storage.fail_put = StorageUnavailableError("offline")
    assert send(integrity_token="test-only").status_code == 503
    mem_storage.fail_put = None
    response = send(integrity_token="new-transport")
    assert response.status_code == 201
    assessment = response.json()["evidence"]["capture"]
    assert assessment["device"] == "TEST_RESPONSE"
    assert assessment["assurance"] == "NATIVE_REVIEW_REQUIRED"
    assert calls == [True]
    path, _, (fe, _, _), _ = site
    receipt = api_client.get(path + "/capture-sessions/" + env["session_id"], headers=fe).json()
    assert receipt["status"] == "REVIEW_REQUIRED"
    assert receipt["evidence_id"] == response.json()["evidence"]["id"]


def test_enforced_geofence_and_preexisting_draft(site, api_client, day14_settings, monkeypatch):
    _, send = packet(site, api_client)
    assert send().status_code == 201
    monkeypatch.setattr(day14_settings, "FIELD_CAPTURE", Policy(enabled=True, geofence="ENFORCE"))
    path, body, (fe, _, _), _ = site
    checklist = api_client.get(path + "/evidence/checklist", headers=fe).json()
    item = next(i for i in checklist["items"] if i["requirement_id"] == body["requirement_id"])
    assert item["evidence_count"] == 1 and not item["is_satisfied"]
    env, send = packet(site, api_client)
    env["fix"]["lon_e7"] = -50000
    assert send().json()["error"]["code"] == "OUTSIDE_ZONE"
    _, send = packet(site, api_client)
    assert send().status_code == 201


def test_policy_rejects_test_provider_and_invalid_modes():
    from pydantic import ValidationError

    for fields in ({"test_provider": True}, {"attestation": "ENFORCE"}, {"maximum_m": 1}):
        with pytest.raises(ValidationError):
            Policy.model_validate(fields)


def test_clock_and_claim_scope(site, api_client):
    env, send = packet(site, api_client, "NATIVE_ANDROID")
    env["end_elapsed_ms"] -= 10
    assert send().json()["error"]["code"] == "CAPTURE_TIMING_INVALID"
    env, send = packet(site, api_client)
    env["start_ms"] -= 100000
    assert send().json()["error"]["code"] == "CAPTURE_CLOCK"
    env, send = packet(site, api_client)
    env["requirement_id"] = str(uuid4())
    assert send().json()["error"]["code"] == "CAPTURE_BINDING_MISMATCH"
    env, send = packet(site, api_client)
    env["decision"] = "VERIFIED"
    assert send().json()["error"]["code"] == "INVALID_CAPTURE_ENVELOPE"


def test_zone_change_static_and_storage_retry(site, api_client, db_session, mem_storage):
    from sqlalchemy import func

    from app.models.static_zone import StaticZone
    from app.models.work_zone import WorkZone
    from app.storage.seaweedfs_s3 import StorageUnavailableError

    wp = site[-1]
    zone = db_session.get(WorkZone, wp.work_zone_id)
    _, send = packet(site, api_client)
    zone.geometry = func.ST_Translate(zone.geometry, 0.0001, 0)
    db_session.flush()
    assert send().json()["error"]["code"] == "CAPTURE_ZONE_CHANGED"
    db_session.refresh(zone)
    fixed = StaticZone(
        project_id=wp.project_id,
        zone_code="TEST",
        name="Static site",
        geometry=zone.geometry,
        geometry_sha256="b" * 64,
        created_by=zone.created_by,
    )
    db_session.add(fixed)
    db_session.flush()
    wp.assigned_zone_mode = "STATIC"
    wp.static_zone_id = fixed.id
    wp.work_zone_id = None
    db_session.flush()
    _, send = packet(site, api_client)
    mem_storage.fail_put = StorageUnavailableError("offline")
    assert send().status_code == 503
    mem_storage.fail_put = None
    r = send()
    assert r.status_code == 201
    assert r.json()["evidence"]["capture"]["location_result"] == "WITHIN_ZONE_CONFIDENT"


def test_strict_blocks_legacy_and_browser(site, api_client, day14_settings, monkeypatch):
    path, body, (fe, _, _), wp = site
    monkeypatch.setattr(
        day14_settings, "FIELD_CAPTURE", Policy(enabled=True, attestation="ENFORCE", google=True)
    )
    assert api_client.post(path + "/capture-sessions", headers=fe, json=body).status_code == 409
    assert (
        api_client.post(
            path + "/evidence",
            headers=fe,
            data=body,
            files={"file": ("old.jpg", b"old", "image/jpeg")},
        ).status_code
        == 409
    )
    _, send = packet(site, api_client, "NATIVE_ANDROID")
    assert send().status_code == 409


def test_concurrent_claim(day14_settings, mem_storage, monkeypatch):
    """Two independent HTTP requests compete for one persisted challenge."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from fastapi.testclient import TestClient
    from sqlalchemy import delete, func

    from app.api.v1.dependencies import get_evidence_storage
    from app.db.session import get_session_factory
    from app.main import create_app
    from app.models import (
        Contractor,
        Evidence,
        EvidenceSubmission,
        Project,
        ProjectContractor,
        User,
        UserProjectRole,
        WorkPackage,
        WorkZone,
    )
    from tests.db_cleanup import delete_test_audit_events

    factory = get_session_factory()
    app = create_app(day14_settings)
    app.dependency_overrides[get_evidence_storage] = lambda: mem_storage
    with TestClient(app) as client, factory() as db:
        tag = uuid4().hex[:10]
        pa, fe = [
            _seed_user(db, day14_settings, email=f"{name}-{tag}@ex.com", name=name)
            for name in ("admin", "field")
        ]
        p = _seed_project(db, name="race" + tag, creator=pa)
        crew = _seed_contractor(db, project=p, name="crew" + tag, added_by=pa)
        _assign_role(db, user=fe, project=p, role_code=RoleCode.FIELD_ENGINEER, contractor=crew)
        act = _activity_by_code(db, "ROAD_RESTORATION")
        zone = _seed_zone(db, project=p, creator=pa, name="race")
        wp = _seed_wp(
            db,
            project=p,
            contractor=crew,
            zone=zone,
            activity=act,
            creator=pa,
            title="race",
            status_value="EVIDENCE_PENDING",
            assigned_engineer=fe,
        )
        rid = db.scalar(
            select(EvidenceRequirement.id).where(EvidenceRequirement.activity_type_id == act.id)
        )
        pid, cid, wid, users = p.id, crew.id, wp.id, [pa.id, fe.id]
        db.commit()
        try:
            monkeypatch.setattr(day14_settings, "FIELD_CAPTURE", Policy(enabled=True))
            path = f"/api/v1/projects/{pid}/work-packages/{wid}"
            case = (
                path,
                {"requirement_id": str(rid)},
                [_login_headers(client, email=fe.email), None, None],
                wp,
            )
            _, send = packet(case, client)
            barrier = Barrier(2)

            def compete(_):
                barrier.wait(timeout=10)
                return send()

            with ThreadPoolExecutor(2) as pool:
                responses = list(pool.map(compete, range(2)))
            assert 201 in [r.status_code for r in responses]
            for r in responses:
                assert r.status_code == 201 or r.json()["error"]["code"] == "CAPTURE_BUSY"
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(Evidence)
                    .where(Evidence.work_package_id == wid)
                )
                == 1
            )
        finally:
            db.rollback()
            delete_test_audit_events(project_id=pid, user_ids=users)
            for model, cond in [
                (Evidence, Evidence.work_package_id == wid),
                (EvidenceSubmission, EvidenceSubmission.work_package_id == wid),
                (WorkPackage, WorkPackage.id == wid),
                (WorkZone, WorkZone.project_id == pid),
                (UserProjectRole, UserProjectRole.project_id == pid),
                (ProjectContractor, ProjectContractor.project_id == pid),
                (Project, Project.id == pid),
                (Contractor, Contractor.id == cid),
                (User, User.id.in_(users)),
            ]:
                db.execute(delete(model).where(cond))
            db.commit()


def test_capture_to_human_inspection(site, api_client, day14_settings, db_session):
    from app.models import Project

    path, body, (fe, _, _), wp = site
    inspector = _seed_user(
        db_session, day14_settings, email=f"inspect-{uuid4().hex[:8]}@ex.com", name="Inspector"
    )
    _assign_role(
        db_session,
        user=inspector,
        project=db_session.get(Project, wp.project_id),
        role_code=RoleCode.QUALITY_INSPECTOR,
    )
    qi = _login_headers(api_client, email=inspector.email)
    checklist = path + "/evidence/checklist"
    items = api_client.get(checklist, headers=fe).json()["items"]
    expected = set()
    for item in items:
        if item["is_required"]:
            body["requirement_id"] = item["requirement_id"]
            _, send = packet(site, api_client)
            result = send()
            assert result.status_code == 201
            expected.add(result.json()["evidence"]["id"])
    assert expected
    submitted = api_client.post(path + "/submit-for-inspection", headers=fe)
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "UNDER_INSPECTION"
    assert submitted.json()["submission_id"]
    review = api_client.get(checklist, headers=qi)
    assert review.status_code == 200
    seen = [ev for item in review.json()["items"] for ev in item["evidence_items"]]
    assert {ev["id"] for ev in seen} == expected
    for ev in seen:
        assert ev["capture"]["assurance"] == "BROWSER_ORIGIN"
        assert ev["capture"]["review_required"] is True
    decision = path + "/inspection-decision"
    data = {"decision": "ACCEPTED", "comments": "Reviewed all captured photos on site."}
    assert api_client.post(decision, headers=fe, json=data).status_code == 403
    accepted = api_client.post(decision, headers=qi, json=data)
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "ACCEPTED"
    assert set(accepted.json()["human_decision"]["evidence_ids"]) == expected


def test_invalid_zone_health_blocks_issue(site, api_client, monkeypatch):
    from dataclasses import replace

    from app.repositories.geofence_repository import GeofenceRepository

    lookup = GeofenceRepository.get_zone_geometry_context

    def invalid(*args, **kwargs):
        return replace(lookup(*args, **kwargs), is_valid=False)

    monkeypatch.setattr(GeofenceRepository, "get_zone_geometry_context", invalid)
    path, body, (fe, _, _), _ = site
    result = api_client.post(path + "/capture-sessions", json=body, headers=fe)
    assert result.status_code == 409
    assert result.json()["error"]["code"] == "ZONE_UNAVAILABLE"


def test_cancelled_challenge_and_changed_policy(site, api_client, monkeypatch, day14_settings):
    path, _, (fe, _, other), _ = site
    env, send = packet(site, api_client)
    url = path + "/capture-sessions/" + env["session_id"]
    assert api_client.delete(url, headers=other).status_code == 403
    assert api_client.delete(url, headers=fe).json()["status"] == "CANCELLED"
    assert send().json()["error"]["code"] == "CAPTURE_CANCELLED"
    _, send = packet(site, api_client)
    monkeypatch.setattr(day14_settings, "FIELD_CAPTURE", Policy(enabled=True, version="pilot-2"))
    assert send().json()["error"]["code"] == "CAPTURE_POLICY_CHANGED"
