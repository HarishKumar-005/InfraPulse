"""Shared FastAPI dependencies for API v1 authentication and project RBAC."""
from __future__ import annotations

import uuid
from collections.abc import Callable, Generator
from typing import Annotated

import httpx
from fastapi import Depends, Path, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.ai.providers.base import VisionProvider
from app.ai.routing.circuit_breaker import LocalUsageBudgetTracker, ModelCircuitBreaker
from app.ai.services.inspection_service import AIInspectionService
from app.api.v1.error_handlers import AppError
from app.core.config import Settings, get_settings
from app.core.permissions import (
    Permission,
    PlatformAuthContext,
    PlatformPermission,
    ProjectAuthContext,
    RoleCode,
)
from app.core.rate_limiter import SlidingWindowRateLimiter
from app.db.session import get_db
from app.models.user import User
from app.services.activity_compatibility_service import ActivityCompatibilityService
from app.services.audit_service import AuditService
from app.services.auth_service import BEARER_CHALLENGE_HEADER, AuthService
from app.services.authorization_service import AuthorizationService
from app.services.checklist_admin_service import ChecklistAdminService
from app.services.contractor_service import ContractorService
from app.services.dependency_service import DependencyService
from app.services.evidence_service import EvidenceService
from app.services.geofence_service import GeofenceService
from app.services.human_inspection_service import HumanInspectionService
from app.services.invitation_service import InvitationService
from app.services.membership_service import MembershipService
from app.services.payment_milestone_service import PaymentMilestoneService
from app.services.platform_admin_service import PlatformAdminService
from app.services.project_service import ProjectService
from app.services.refresh_session_service import RefreshSessionService
from app.services.static_zone_service import StaticZoneService
from app.services.work_execution_service import WorkExecutionService
from app.services.work_request_service import WorkRequestService
from app.services.work_zone_service import WorkZoneService
from app.storage.s3_compatible_storage import EvidenceObjectStorage, S3CompatibleStorageClient

bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings(request: Request) -> Settings:
    """Provide application settings bound to the current FastAPI app instance."""
    app_settings = getattr(request.app.state, "settings", None)
    if isinstance(app_settings, Settings):
        return app_settings
    return get_settings()


def get_db_session() -> Generator[Session]:
    """Provide request-scoped database session dependency."""
    yield from get_db()


def get_auth_service() -> AuthService:
    """Provide AuthService instance."""
    return AuthService()


def get_refresh_session_service() -> RefreshSessionService:
    """Provide RefreshSessionService instance."""
    return RefreshSessionService()


def get_authorization_service() -> AuthorizationService:
    """Provide AuthorizationService instance."""
    return AuthorizationService()


def get_membership_service() -> MembershipService:
    """Provide MembershipService instance."""
    return MembershipService()


def get_project_service() -> ProjectService:
    """Provide ProjectService instance."""
    return ProjectService()


def get_contractor_service() -> ContractorService:
    """Provide ContractorService instance."""
    return ContractorService()


def get_work_zone_service() -> WorkZoneService:
    """Provide WorkZoneService instance."""
    return WorkZoneService()


def get_static_zone_service() -> StaticZoneService:
    """Provide StaticZoneService instance."""
    return StaticZoneService()


def get_activity_compatibility_service() -> ActivityCompatibilityService:
    """Provide ActivityCompatibilityService instance."""
    return ActivityCompatibilityService()


def get_work_request_service() -> WorkRequestService:
    """Provide WorkRequestService instance."""
    return WorkRequestService()


def get_work_execution_service() -> WorkExecutionService:
    """Provide WorkExecutionService instance."""
    return WorkExecutionService()


def get_evidence_storage(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> EvidenceObjectStorage:
    """Provide private S3-compatible object storage client."""
    return S3CompatibleStorageClient(settings)


def get_evidence_service(
    storage: Annotated[EvidenceObjectStorage, Depends(get_evidence_storage)],
) -> EvidenceService:
    """Provide EvidenceService wired to configured private object storage."""
    return EvidenceService(storage=storage)


def get_http_client(request: Request) -> httpx.AsyncClient | None:
    """Provide the FastAPI lifespan shared asynchronous HTTP client when initialized."""
    client = getattr(request.app.state, "http_client", None)
    return client if isinstance(client, httpx.AsyncClient) else None


def get_gemini_client(request: Request) -> object | None:
    """Provide the FastAPI lifespan shared Google GenAI SDK client when initialized."""
    return getattr(request.app.state, "gemini_client", None)


def get_vision_provider_override() -> VisionProvider | None:
    """Dependency hook allowing tests to inject a fake VisionProvider cleanly."""
    return None


def get_ai_circuit_breaker(request: Request) -> ModelCircuitBreaker | None:
    """Provide the FastAPI-app-scoped model circuit breaker when initialized."""
    breaker = getattr(request.app.state, "ai_circuit_breaker", None)
    return breaker if isinstance(breaker, ModelCircuitBreaker) else None


def get_ai_budget_tracker(request: Request) -> LocalUsageBudgetTracker | None:
    """Provide the FastAPI-app-scoped conservative local usage budget tracker."""
    tracker = getattr(request.app.state, "ai_budget_tracker", None)
    return tracker if isinstance(tracker, LocalUsageBudgetTracker) else None


def get_ai_inspection_service(
    storage: Annotated[EvidenceObjectStorage, Depends(get_evidence_storage)],
    provider: Annotated[VisionProvider | None, Depends(get_vision_provider_override)],
    circuit_breaker: Annotated[ModelCircuitBreaker | None, Depends(get_ai_circuit_breaker)],
    budget_tracker: Annotated[LocalUsageBudgetTracker | None, Depends(get_ai_budget_tracker)],
) -> AIInspectionService:
    """Provide AIInspectionService wired to private storage, breaker, and budget tracker."""
    return AIInspectionService(
        storage=storage,
        provider=provider,
        circuit_breaker=circuit_breaker,
        budget_tracker=budget_tracker,
    )


def get_geofence_service() -> GeofenceService:
    """Provide GeofenceService instance."""
    return GeofenceService()


def get_dependency_service() -> DependencyService:
    """Provide DependencyService instance."""
    return DependencyService()


def get_human_inspection_service() -> HumanInspectionService:
    """Provide HumanInspectionService instance."""
    return HumanInspectionService()


def get_audit_service() -> AuditService:
    """Provide AuditService instance."""
    return AuditService()


def get_checklist_admin_service() -> ChecklistAdminService:
    """Provide ChecklistAdminService instance."""
    return ChecklistAdminService()


def get_platform_admin_service() -> PlatformAdminService:
    """Provide PlatformAdminService instance."""
    return PlatformAdminService()


def get_invitation_service() -> InvitationService:
    """Provide InvitationService instance."""
    return InvitationService()


def get_payment_milestone_service() -> PaymentMilestoneService:
    """Provide PaymentMilestoneService instance."""
    return PaymentMilestoneService()


def get_rate_limiter(request: Request) -> SlidingWindowRateLimiter:
    """Provide FastAPI-app-scoped sliding-window rate limiter."""
    limiter = getattr(request.app.state, "rate_limiter", None)
    if isinstance(limiter, SlidingWindowRateLimiter):
        return limiter
    limiter = SlidingWindowRateLimiter()
    request.app.state.rate_limiter = limiter
    return limiter


def get_request_id(request: Request) -> str | None:
    """Extract correlation request ID attached by middleware."""
    rid = getattr(request.state, "request_id", None)
    return rid if isinstance(rid, str) and rid else None


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    """Resolve and validate the currently authenticated active user."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise AppError(
            code="UNAUTHENTICATED",
            message="Authentication credentials were not provided.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            headers=BEARER_CHALLENGE_HEADER,
        )

    return auth_service.authenticate_token(
        db,
        token=credentials.credentials,
        settings=settings,
    )


def get_project_membership(
    project_id: Annotated[uuid.UUID, Path()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db_session)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
) -> ProjectAuthContext:
    """Resolve active PostgreSQL project membership for the current user."""
    return authz_service.resolve_project_context(
        db,
        user=current_user,
        project_id=project_id,
    )


def require_project_roles(
    *allowed_roles: RoleCode,
) -> Callable[..., ProjectAuthContext]:
    """Dependency factory enforcing one of the specified project roles."""
    if not allowed_roles:
        raise ValueError("require_project_roles requires at least one RoleCode.")

    def _dependency(
        project_id: Annotated[uuid.UUID, Path()],
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db_session)],
        authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    ) -> ProjectAuthContext:
        return authz_service.resolve_project_context(
            db,
            user=current_user,
            project_id=project_id,
            required_roles=allowed_roles,
        )

    return _dependency


def require_project_permission(
    permission: Permission,
) -> Callable[..., ProjectAuthContext]:
    """Dependency factory enforcing a capability from the centralized permission matrix."""

    def _dependency(
        project_id: Annotated[uuid.UUID, Path()],
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db_session)],
        authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    ) -> ProjectAuthContext:
        return authz_service.resolve_project_context(
            db,
            user=current_user,
            project_id=project_id,
            required_permission=permission,
        )

    return _dependency


def require_contractor_scope(
    permission: Permission | None = None,
) -> Callable[..., ProjectAuthContext]:
    """Dependency factory verifying contractor-scoped callers match optional contractor_id."""

    def _dependency(
        project_id: Annotated[uuid.UUID, Path()],
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db_session)],
        authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
        contractor_id: Annotated[uuid.UUID | None, Query()] = None,
    ) -> ProjectAuthContext:
        ctx = authz_service.resolve_project_context(
            db,
            user=current_user,
            project_id=project_id,
            required_permission=permission,
        )
        if ctx.is_contractor_scoped and contractor_id is not None:
            authz_service.enforce_contractor_scope(
                ctx,
                resource_project_id=project_id,
                resource_contractor_id=contractor_id,
            )
        return ctx

    return _dependency


def require_platform_permission(
    permission: PlatformPermission,
) -> Callable[..., PlatformAuthContext]:
    """Dependency factory enforcing server-resolved Platform Administrator privileges."""

    def _dependency(
        current_user: Annotated[User, Depends(get_current_user)],
        db: Annotated[Session, Depends(get_db_session)],
        authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    ) -> PlatformAuthContext:
        return authz_service.resolve_platform_context(
            db,
            user=current_user,
            required_permission=permission,
        )

    return _dependency
