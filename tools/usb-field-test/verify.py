"""Exercise the disposable phone API with synthetic data, no device or live Google calls."""

import hashlib
import io
import json
import secrets
import ssl
import tempfile
import time
import uuid
from pathlib import Path

import httpx
from bundle import PORT, certificates
from PIL import Image
from run import serve
from services import infrastructure
from sqlalchemy import select


def check(client):
    from app.db.session import get_session_factory
    from app.models import WorkPackage

    setup = {"lat": 0.005, "lon": 0.005, "passphrase": secrets.token_hex(14)}
    assert client.get("usb-setup").json() == {"ready": False}
    assert (
        client.post(
            "usb-setup", json=setup, headers={"origin": "https://untrusted.invalid"}
        ).status_code
        == 403
    )
    assert client.post("usb-setup", json=setup).status_code == 200
    assert client.post("usb-setup", json=setup).status_code == 409

    def sign_in(role):
        r = client.post(
            "auth/login",
            json={"email": role + "@usb.example.com", "password": setup["passphrase"]},
        )
        assert r.status_code == 200
        refreshed = client.post("auth/refresh")
        assert refreshed.status_code == 200
        return {"Authorization": "Bearer " + refreshed.json()["access_token"]}

    user = sign_in("engineer")
    with get_session_factory()() as db:
        tasks = list(db.scalars(select(WorkPackage).order_by(WorkPackage.title)))
    assert len(tasks) == 3
    for idx, wp in enumerate(tasks):
        base = f"projects/{wp.project_id}/work-packages/{wp.id}/"
        checklist = client.get(base + "evidence/checklist", headers=user).json()
        required = [i["requirement_id"] for i in checklist["items"] if i["is_required"]]
        assert required
        for i, rid in enumerate(required if idx == 0 else required[:1]):
            data = io.BytesIO()
            Image.new("RGB", (512, 384), (50 + i, 120, 136)).save(data, "JPEG")
            image = data.getvalue()
            fields = {"requirement_id": rid, "channel": "NATIVE_ANDROID"}
            session = client.post(base + "capture-sessions", headers=user, json=fields)
            assert session.status_code == 201
            ticket = session.json()
            t = int(time.time() * 1000)
            envelope = dict(
                **fields,
                v=1,
                session_id=ticket["session_id"],
                challenge=ticket["challenge"],
                capture_id=str(uuid.uuid4()),
                project_id=str(wp.project_id),
                work_package_id=str(wp.id),
                image_sha256=hashlib.sha256(image).hexdigest(),
                start_ms=t,
                end_ms=t,
                start_elapsed_ms=40000,
                end_elapsed_ms=40000,
                orientation=None,
                fix={
                    "lat_e7": 50000,
                    "lon_e7": 50000,
                    "time_ms": t,
                    "elapsed_ms": 40000,
                    "accuracy_mm": 4000,
                    "precision": "PRECISE",
                    "samples": 3,
                    "source": "FUSED",
                    "mock": False,
                },
            )

            def send(base=base, image=image, rid=rid, envelope=envelope):
                return client.post(
                    base + "evidence",
                    headers=user,
                    files={"file": ("capture.jpg", image, "image/jpeg")},
                    data={
                        "requirement_id": rid,
                        "capture_envelope": json.dumps(envelope),
                    },
                )

            response = send()
            assert response.status_code == 201
            evidence = response.json()["evidence"]
            assert send().json()["evidence"]["id"] == evidence["id"]
            result = evidence["capture"]
            assert result["location_result"] == (
                "OUTSIDE_ZONE" if idx == 2 else "WITHIN_ZONE_CONFIDENT"
            )
            assert result["device"] == "NOT_EVALUATED"
            assert result["assurance"] == "NATIVE_REVIEW_REQUIRED"
        if idx == 0:
            assert (
                client.post(base + "submit-for-inspection", headers=user).status_code
                == 200
            )
            review = base
    inspector = sign_in("inspector")
    decision = client.post(
        review + "inspection-decision",
        headers=inspector,
        json={"decision": "ACCEPTED", "comments": "Synthetic USB QA."},
    )
    assert decision.status_code == 200
    assert decision.json()["status"] == "ACCEPTED"
    print(
        "PASS: TLS, setup, roles, refresh, three assignments, private upload, duplicate retry, zone outcomes and inspector acceptance."
    )


def main():
    work = Path(tempfile.mkdtemp(prefix="ip-verify-usb-"))
    key = certificates(work)
    with infrastructure(work, lambda msg: print(msg, flush=True)):
        server, worker = serve(work, key)
        try:
            with httpx.Client(
                base_url=f"https://localhost:{PORT}/api/v1/",
                trust_env=False,
                timeout=30,
                verify=ssl.create_default_context(cafile=str(work / "ca.pem")),
                headers={"Origin": "https://localhost", "Sec-Fetch-Site": "same-site"},
            ) as client:
                check(client)
        finally:
            server.should_exit = True
            worker.join(10)


if __name__ == "__main__":
    main()
