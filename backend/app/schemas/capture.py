"""Wire format uses bounded integers so Android, JS and Python agree byte for byte."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Channel = Literal["NATIVE_ANDROID", "BROWSER_PWA"]
Mode = Literal["OBSERVE", "WARN", "ENFORCE"]
State = Literal[
    "ISSUED",
    "RECEIVED",
    "VERIFYING",
    "VERIFIED",
    "REVIEW_REQUIRED",
    "REJECTED",
    "EXPIRED",
    "CANCELLED",
]
Millis = Annotated[int, Field(ge=0, le=4102444800000)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Policy(Strict):
    enabled: bool = False
    projects: list[str] = []
    version: str = Field(default="pilot-1", pattern=r"^[A-Za-z0-9_.-]{1,48}$")
    android_required: bool = False
    geofence: Mode = "OBSERVE"
    attestation: Mode = "OBSERVE"
    google: bool = False
    package: str = Field(default="com.infrapulse.field", pattern=r"^[a-zA-Z0-9_.]{3,160}$")
    certificates: list[Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{43}=?$")]] = []
    ttl_s: int = Field(default=300, ge=30, le=900)
    token_age_s: int = Field(default=120, ge=10, le=300)
    preferred_m: int = Field(default=15, ge=1, le=100)
    maximum_m: int = Field(default=25, ge=1, le=100)
    margin_m: int = Field(default=0, ge=0, le=100)
    samples: int = Field(default=3, ge=1, le=8)
    interval_ms: int = Field(default=800, ge=200, le=3000)
    timeout_ms: int = Field(default=25000, ge=3000, le=60000)
    age_ms: int = Field(default=10000, ge=1000, le=60000)

    @model_validator(mode="after")
    def valid_policy(self) -> Policy:
        if (
            self.preferred_m > self.maximum_m
            or (self.samples - 1) * self.interval_ms >= self.timeout_ms
        ):
            raise ValueError("Invalid location policy")
        if self.native_only and not self.google:
            raise ValueError("Enable Google before enforcing device integrity")
        if any(str(UUID(p)) != p for p in self.projects):
            raise ValueError("Use canonical project IDs")
        return self

    def active(self, project: UUID) -> bool:
        return self.enabled and (not self.projects or str(project) in self.projects)

    @property
    def native_only(self) -> bool:
        return self.android_required or self.attestation == "ENFORCE"

    @property
    def session_required(self) -> bool:
        return self.native_only or self.geofence == "ENFORCE"

    def public(self) -> dict[str, object]:
        return self.model_dump(exclude={"projects", "certificates"})


class Start(Strict):
    requirement_id: UUID = Field(strict=False)
    channel: Channel


class SessionInfo(BaseModel):
    session_id: UUID
    challenge: str
    issued_at: datetime
    expires_at: datetime
    zone_mode: str
    zone_id: UUID
    zone_digest: str
    policy: dict[str, object]
    max_bytes: int


class Assessment(BaseModel):
    channel: Channel
    assurance: Literal["BROWSER_ORIGIN", "NATIVE_REVIEW_REQUIRED", "NATIVE_ATTESTED", "REJECTED"]
    location_result: Literal[
        "WITHIN_ZONE_CONFIDENT",
        "BOUNDARY_UNCERTAIN",
        "OUTSIDE_ZONE",
        "LOW_ACCURACY",
        "STALE_LOCATION",
        "LOCATION_UNAVAILABLE",
        "MOCK_LOCATION_SIGNAL",
    ]
    device: str
    mock: bool | None
    age_ms: int | None
    accuracy_mm: int | None
    orientation_available: bool
    reasons: list[str]
    review_required: bool


class Receipt(BaseModel):
    status: State
    evidence_id: UUID | None
    assessment: Assessment | None
    reason: str | None


class Fix(Strict):
    lat_e7: int = Field(ge=-900000000, le=900000000)
    lon_e7: int = Field(ge=-1800000000, le=1800000000)
    accuracy_mm: int = Field(gt=0, le=100000000)
    time_ms: Millis
    elapsed_ms: Millis | None
    samples: int = Field(ge=1, le=8)
    precision: Literal["PRECISE", "APPROXIMATE", "BROWSER"]
    source: Literal["FUSED", "BROWSER"]
    mock: bool | None


class Orientation(Strict):
    source: Literal["ROTATION_VECTOR", "BROWSER"]
    time_ms: Millis
    values: list[Annotated[int, Field(ge=-3600000, le=3600000)]] = Field(min_length=3, max_length=5)


class Envelope(Strict):
    v: Literal[1]
    session_id: UUID
    capture_id: UUID
    project_id: UUID
    work_package_id: UUID
    requirement_id: UUID
    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$", repr=False)
    channel: Channel
    image_sha256: Digest
    start_ms: Millis
    end_ms: Millis
    start_elapsed_ms: Millis | None
    end_elapsed_ms: Millis | None
    fix: Fix | None
    orientation: Orientation | None

    def digest(self) -> str:
        raw = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()).decode().rstrip("=")
