"""Root API v1 router registry."""
from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.routers import (
    activities,
    ai_inspection,
    audit,
    auth,
    contractors,
    dependencies,
    evidence,
    health,
    inspection,
    invitations,
    memberships,
    payment_milestones,
    payment_sandbox,
    platform_admin,
    projects,
    static_zones,
    work_packages,
    work_zones,
)

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(projects.router)
api_v1_router.include_router(platform_admin.router)
api_v1_router.include_router(invitations.router)
api_v1_router.include_router(contractors.router)
api_v1_router.include_router(memberships.router)
api_v1_router.include_router(work_zones.router)
api_v1_router.include_router(static_zones.router)
api_v1_router.include_router(activities.router)
api_v1_router.include_router(work_packages.router)
api_v1_router.include_router(dependencies.router)
api_v1_router.include_router(evidence.router)
api_v1_router.include_router(ai_inspection.router)
api_v1_router.include_router(inspection.router)
api_v1_router.include_router(audit.router)
api_v1_router.include_router(payment_milestones.router)
api_v1_router.include_router(payment_sandbox.router)
