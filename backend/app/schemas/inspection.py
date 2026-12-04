"""Pydantic schemas for human Quality Inspector decisions and inspection history."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.dependency import WorkPackageReadinessSummary
from app.schemas.work_package import WorkPackageStatus

HumanDecisionOutcome = Literal["ACCEPTED", "REWORK_REQUIRED"]


class HumanDecisionRequest(BaseModel):
    """Authoritative Quality Inspector decision payload for UNDER_INSPECTION work packages."""

    model_config = ConfigDict(extra="forbid")

    decision: HumanDecisionOutcome
    comments: str | None = Field(default=None, max_length=2000)
    rework_reasons: list[str] | None = Field(default=None, max_length=20)

    @field_validator("comments")
    @classmethod
    def _clean_comments(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None

    @field_validator("rework_reasons")
    @classmethod
    def _clean_rework_reasons(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in value:
            item = raw.strip()
            if not item:
                continue
            if len(item) > 300:
                raise ValueError("Each rework reason must be at most 300 characters.")
            key = item.lower()
            if key not in seen:
                seen.add(key)
                cleaned.append(item)
        return cleaned

    @model_validator(mode="after")
    def _validate_outcome_rationale(self) -> HumanDecisionRequest:
        reasons = self.rework_reasons or []
        if self.decision == "REWORK_REQUIRED":
            if not reasons and self.comments is None:
                raise ValueError(
                    "REWORK_REQUIRED decisions must provide at least one rework reason or "
                    "a defect explanation in comments."
                )
            combined_len = sum(len(r) for r in reasons) + len(self.comments or "")
            if combined_len < 5:
                raise ValueError(
                    "REWORK_REQUIRED defect explanation must contain at least 5 characters."
                )
        elif reasons:
            raise ValueError("ACCEPTED decisions must not include rework_reasons.")
        return self


class HumanDecisionRead(BaseModel):
    """Persisted Quality Inspector QA decision linked to a work package and evidence submission."""

    id: uuid.UUID
    work_package_id: uuid.UUID
    submission_id: uuid.UUID | None
    inspector_id: uuid.UUID
    inspector_name: str
    decision: HumanDecisionOutcome
    comments: str | None
    rework_reasons: list[str]
    evidence_ids: list[uuid.UUID]
    decided_at: datetime


class WorkPackageInspectionDecisionResponse(BaseModel):
    """Authoritative response after recording or re-reading an inspection decision."""

    work_package_id: uuid.UUID
    previous_status: WorkPackageStatus
    status: WorkPackageStatus
    transitioned_at: datetime
    mutation_status: Literal["DECISION_RECORDED", "UNCHANGED"]
    human_decision: HumanDecisionRead
    downstream_readiness_updated: list[WorkPackageReadinessSummary]


class WorkPackageInspectionDecisionHistoryResponse(BaseModel):
    """Read-only inspection decision ledger for an authorized work package."""

    work_package_id: uuid.UUID
    project_id: uuid.UUID
    work_package_status: WorkPackageStatus
    latest_decision: HumanDecisionRead | None
    decisions: list[HumanDecisionRead]
