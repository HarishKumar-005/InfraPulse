"""Play Standard decoding via ADC. No token, response body or exception is logged."""

from datetime import datetime
from hmac import compare_digest
from typing import Any, Protocol

import google.auth
import httpx
from google.auth.transport.requests import Request

from app.schemas.capture import Policy
from app.services.capture_service import error


class Verifier(Protocol):
    def verify(
        self, token: str, policy: Policy, digest: str, issued: datetime, now: datetime
    ) -> dict[str, Any]: ...


def evaluate(
    payload: dict[str, Any], policy: Policy, digest: str, issued: datetime, now: datetime
) -> dict[str, Any]:
    details = payload.get("requestDetails")
    if not isinstance(details, dict) or details.get("requestPackageName") != policy.package:
        raise error("INTEGRITY_PACKAGE_MISMATCH")
    value = details.get("requestHash")
    if not isinstance(value, str) or not value.isascii() or not compare_digest(value, digest):
        raise error("INTEGRITY_HASH_MISMATCH")
    try:
        stamp = int(str(details.get("timestampMillis")))
    except ValueError:
        raise error("INTEGRITY_TIMESTAMP_INVALID") from None
    age = int(now.timestamp() * 1000) - stamp
    if stamp < int(issued.timestamp() * 1000) or not -5000 <= age <= policy.token_age_s * 1000:
        raise error("INTEGRITY_TIMESTAMP_INVALID")
    app = payload.get("appIntegrity", {})
    device = payload.get("deviceIntegrity", {})
    if not isinstance(app, dict) or not isinstance(device, dict):
        raise error("INTEGRITY_INVALID")
    verdict = app.get("appRecognitionVerdict")
    if (
        app.get("packageName", policy.package) != policy.package
        or verdict == "UNRECOGNIZED_VERSION"
    ):
        raise error("INTEGRITY_APP_MISMATCH")
    summary: dict[str, Any] = {
        "provider": "GOOGLE_STANDARD",
        "timestamp_ms": stamp,
        "status": "INCONCLUSIVE",
    }
    if payload.get("testingDetails"):
        return {**summary, "status": "TEST_RESPONSE"}
    if verdict != "PLAY_RECOGNIZED" or app.get("packageName") != policy.package:
        return summary
    if policy.certificates:
        certs = app.get("certificateSha256Digest")
        if not isinstance(certs, list) or not any(
            isinstance(v, str) and v.rstrip("=") == expected.rstrip("=")
            for expected in policy.certificates
            for v in certs
        ):
            raise error("INTEGRITY_CERTIFICATE_MISMATCH")
    summary["app"] = "PLAY_RECOGNIZED"
    labels = device.get("deviceRecognitionVerdict")
    if isinstance(labels, list) and "MEETS_DEVICE_INTEGRITY" in labels:
        summary["status"] = "MEETS_DEVICE_INTEGRITY"
    return summary


class GoogleVerifier:
    def verify(
        self, token: str, policy: Policy, digest: str, issued: datetime, now: datetime
    ) -> dict[str, Any]:
        try:
            credentials, _ = google.auth.default(
                scopes=["https://www.googleapis.com/auth/playintegrity"]
            )
            target = (
                f"https://playintegrity.googleapis.com/v1/{policy.package}:decodeIntegrityToken"
            )
            headers: dict[str, str] = {}
            request = Request()

            def bounded(*args: Any, **kwargs: Any) -> Any:
                kwargs["timeout"] = 5
                return request(*args, **kwargs)

            credentials.before_request(bounded, "POST", target, headers)
            response = httpx.post(
                target, json={"integrity_token": token}, headers=headers, timeout=8
            )
        except Exception:
            return {"status": "UNAVAILABLE"}
        if response.status_code == 400:
            raise error("INTEGRITY_INVALID")
        if response.status_code != 200:
            return {"status": "UNAVAILABLE"}
        try:
            data = response.json()
            payload = data.get("tokenPayloadExternal") if isinstance(data, dict) else None
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            raise error("INTEGRITY_INVALID")
        return evaluate(payload, policy, digest, issued, now)
