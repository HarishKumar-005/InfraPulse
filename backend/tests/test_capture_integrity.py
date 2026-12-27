from datetime import UTC, datetime, timedelta

import pytest

from app.api.v1.error_handlers import AppError
from app.schemas.capture import Policy
from app.services.integrity import GoogleVerifier, evaluate


class TestOnlyVerifier:
    """Only injected by a test. This marker cannot satisfy the device policy."""

    def verify(self, token, policy, digest, issued, now):
        return {"provider": "TEST_ONLY", "status": "TEST_RESPONSE"}


@pytest.fixture
def sample():
    policy = Policy(google=True)
    now = datetime.now(UTC)
    payload = {
        "requestDetails": {
            "timestampMillis": str(int(now.timestamp() * 1000)),
            "requestPackageName": policy.package,
            "requestHash": "fixture",
        },
        "appIntegrity": {"packageName": policy.package, "appRecognitionVerdict": "PLAY_RECOGNIZED"},
        "deviceIntegrity": {"deviceRecognitionVerdict": ["MEETS_DEVICE_INTEGRITY"]},
    }
    return payload, policy, "fixture", now - timedelta(minutes=3), now


def test_verdict_parser(sample):
    assert evaluate(*sample)["status"] == "MEETS_DEVICE_INTEGRITY"
    sample[0]["testingDetails"] = {"isTestingResponse": True}
    assert evaluate(*sample)["status"] == "TEST_RESPONSE"
    assert TestOnlyVerifier().verify(None, *sample[1:])["status"] == "TEST_RESPONSE"


@pytest.mark.parametrize(
    ("section", "name", "value", "code"),
    [
        ("requestDetails", "requestHash", "other", "INTEGRITY_HASH_MISMATCH"),
        ("requestDetails", "requestPackageName", "other", "INTEGRITY_PACKAGE_MISMATCH"),
        ("requestDetails", "timestampMillis", "1", "INTEGRITY_TIMESTAMP_INVALID"),
        ("requestDetails", "timestampMillis", "invalid", "INTEGRITY_TIMESTAMP_INVALID"),
        ("appIntegrity", "packageName", "other", "INTEGRITY_APP_MISMATCH"),
        ("appIntegrity", "appRecognitionVerdict", "UNRECOGNIZED_VERSION", "INTEGRITY_APP_MISMATCH"),
    ],
)
def test_mismatch(sample, section, name, value, code):
    sample[0][section][name] = value
    with pytest.raises(AppError) as caught:
        evaluate(*sample)
    assert caught.value.code == code


@pytest.mark.parametrize(
    "value", [None, [], ["MEETS_DEVICE_INTEGRITY_OTHER"], "MEETS_DEVICE_INTEGRITY"]
)
def test_missing_or_imprecise_device(sample, value):
    sample[0]["deviceIntegrity"]["deviceRecognitionVerdict"] = value
    assert evaluate(*sample)["status"] == "INCONCLUSIVE"


def test_cert_and_app(sample):
    sample[1].certificates = ["x" * 43]
    with pytest.raises(AppError) as caught:
        evaluate(*sample)
    assert caught.value.code == "INTEGRITY_CERTIFICATE_MISMATCH"
    del sample[0]["appIntegrity"]
    assert evaluate(*sample)["status"] == "INCONCLUSIVE"


def test_google_failure(monkeypatch, sample):
    def offline(*args, **kwargs):
        raise TimeoutError()

    monkeypatch.setattr("app.services.integrity.google.auth.default", offline)
    assert GoogleVerifier().verify("fixture", *sample[1:]) == {"status": "UNAVAILABLE"}


@pytest.mark.parametrize("code", [200, 400, 503])
def test_standard_transport(monkeypatch, sample, code):
    import httpx

    class Identity:
        def before_request(self, request, method, target, headers):
            assert method == "POST"
            assert target == (
                "https://playintegrity.googleapis.com/v1/com.infrapulse.field:decodeIntegrityToken"
            )

    def decode(target, *, json, headers, timeout):
        assert json == {"integrity_token": "fixture"}
        assert timeout == 8
        sample[0]["testingDetails"] = {"isTestingResponse": True}
        return httpx.Response(code, json={"tokenPayloadExternal": sample[0]})

    monkeypatch.setattr(
        "app.services.integrity.google.auth.default", lambda **kw: (Identity(), None)
    )
    monkeypatch.setattr("app.services.integrity.httpx.post", decode)
    provider = GoogleVerifier()
    if code == 400:
        with pytest.raises(AppError) as caught:
            provider.verify("fixture", *sample[1:])
        assert caught.value.code == "INTEGRITY_INVALID"
    else:
        result = provider.verify("fixture", *sample[1:])
        assert result["status"] == ("TEST_RESPONSE" if code == 200 else "UNAVAILABLE")
