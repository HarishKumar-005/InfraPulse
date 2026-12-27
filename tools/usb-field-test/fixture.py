"""Disposable test fixture for the loopback API. Never imported by the product."""

import hashlib
import math
from datetime import timedelta
from threading import Lock

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select


class Setup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lat: float = Field(gt=-85, lt=85)
    lon: float = Field(gt=-179.9, lt=179.9)
    passphrase: SecretStr = Field(min_length=10, max_length=64)


def test_app():
    from app.core.config import get_settings
    from app.core.permissions import RoleCode
    from app.core.security import hash_password
    from app.db.base import utc_now
    from app.db.session import get_engine, get_session_factory
    from app.main import app
    from app.models import (
        ActivityType,
        Contractor,
        Project,
        ProjectContractor,
        Role,
        StaticZone,
        User,
        UserProjectRole,
        WorkPackage,
        WorkZone,
    )
    from app.repositories.work_zone_repository import WorkZoneRepository

    settings = get_settings()
    engine = get_engine()
    if (
        engine.url.database != "infrapulse_usb_test"
        or engine.url.host != "127.0.0.1"
        or settings.APP_ENV != "test"
        or settings.FIELD_CAPTURE.google
    ):
        raise RuntimeError("USB isolation check failed")
    lock = Lock()
    session_factory = get_session_factory()

    def existing(db):
        return db.scalar(select(Project.id).limit(1)) is not None

    @app.get("/api/v1/usb-setup")
    def status():
        with session_factory() as db:
            return {"ready": existing(db)}

    @app.post("/api/v1/usb-setup")
    def provision(body: Setup, request: Request):
        if request.headers.get("origin") != "https://localhost":
            raise HTTPException(403)
        with lock, session_factory.begin() as db:
            if existing(db):
                raise HTTPException(409)

            def user(name):
                return User(
                    email=name + "@usb.example.com",
                    display_name="USB " + name.capitalize(),
                    password_hash=hash_password(
                        body.passphrase.get_secret_value(), settings
                    ),
                )

            fe, qi = user("engineer"), user("inspector")
            db.add_all([fe, qi])
            db.flush()
            p = Project(
                name="USB Field Test",
                description="Temporary local camera and GPS exercise",
                status="ACTIVE",
                created_by=fe.id,
            )
            c = Contractor(name="USB Crew", status="ACTIVE")
            db.add_all([p, c])
            db.flush()
            db.add(
                ProjectContractor(
                    project_id=p.id,
                    contractor_id=c.id,
                    is_active=True,
                    added_by_user_id=fe.id,
                )
            )
            for actor, code, crew in [
                (fe, RoleCode.FIELD_ENGINEER, c.id),
                (qi, RoleCode.QUALITY_INSPECTOR, None),
            ]:
                role = db.scalar(select(Role.id).where(Role.code == code.value))
                db.add(
                    UserProjectRole(
                        project_id=p.id,
                        role_id=role,
                        user_id=actor.id,
                        contractor_id=crew,
                        is_active=True,
                    )
                )
            activity = db.scalar(
                select(ActivityType.id).where(ActivityType.code == "ROAD_RESTORATION")
            )
            for index, title in enumerate(
                ("01 · Nearby", "02 · Static zone", "03 · Outside zone")
            ):
                y = round(body.lat, 3)
                x = round(body.lon, 3)
                if index == 2:
                    y += 0.025
                dy = 0.003
                dx = dy / math.cos(math.radians(y))
                ring = [
                    [x - dx, y - dy],
                    [x + dx, y - dy],
                    [x + dx, y + dy],
                    [x - dx, y + dy],
                    [x - dx, y - dy],
                ]
                geo = WorkZoneRepository().validate_and_normalize_geometry(
                    db, geojson_dict={"type": "Polygon", "coordinates": [ring]}
                )
                fixed = index == 1
                fields = {
                    "project_id": p.id,
                    "name": title,
                    "geometry": geo.wkb_element,
                    "created_by": fe.id,
                }
                if fixed:
                    zone = StaticZone(
                        **fields,
                        zone_code="USB",
                        geometry_sha256=hashlib.sha256(
                            bytes(geo.wkb_element.data)
                        ).hexdigest(),
                    )
                else:
                    zone = WorkZone(**fields, status="ACTIVE")
                db.add(zone)
                db.flush()
                start = utc_now() - timedelta(hours=4 - index)
                db.add(
                    WorkPackage(
                        project_id=p.id,
                        contractor_id=c.id,
                        activity_type_id=activity,
                        assigned_zone_mode="STATIC" if fixed else "DYNAMIC",
                        work_zone_id=None if fixed else zone.id,
                        static_zone_id=zone.id if fixed else None,
                        assigned_engineer_id=fe.id,
                        title=title,
                        created_by=fe.id,
                        status="EVIDENCE_PENDING",
                        planned_start_at=start,
                        planned_end_at=start + timedelta(minutes=50),
                        description="USB exercise only. Play Integrity disabled. Review required.",
                    )
                )
        return {"ready": True}

    return app
