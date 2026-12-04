"""Persistence and PostGIS spatial-temporal query repository for Reservation records."""
from __future__ import annotations

import uuid
from datetime import datetime

from geoalchemy2 import WKBElement
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.reservation import Reservation


class ReservationRepository:
    """Database persistence and 3D overlap candidate queries for Reservation entities."""

    def list_overlapping_confirmed_for_geometry(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        requested_geometry: WKBElement,
        requested_start_at: datetime,
        requested_end_at: datetime,
    ) -> list[Reservation]:
        """Find all CONFIRMED reservations in project_id overlapping both geometry and UTC window.

        Uses PostGIS ``ST_Intersects`` (GiST-indexed ``ix_reservations_geometry_gist``, including
        boundary-touching polygons) and strict half-open UTC interval overlap
        ``existing.start_at < requested_end_at AND existing.end_at > requested_start_at``.
        CANCELLED reservations and external projects are strictly excluded.
        """
        stmt = (
            select(Reservation)
            .options(
                joinedload(Reservation.work_package),
                joinedload(Reservation.work_zone),
                joinedload(Reservation.activity_type),
            )
            .where(
                Reservation.project_id == project_id,
                Reservation.status == "CONFIRMED",
                Reservation.start_at < requested_end_at,
                Reservation.end_at > requested_start_at,
                func.ST_Intersects(Reservation.reserved_geometry, requested_geometry),
            )
            .order_by(Reservation.start_at.asc(), Reservation.id.asc())
        )
        return list(session.scalars(stmt).unique())

    def create_confirmed(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        work_package_id: uuid.UUID,
        work_zone_id: uuid.UUID,
        activity_type_id: uuid.UUID,
        reserved_geometry: WKBElement,
        start_at: datetime,
        end_at: datetime,
        created_by: uuid.UUID,
    ) -> Reservation:
        reservation = Reservation(
            project_id=project_id,
            work_package_id=work_package_id,
            work_zone_id=work_zone_id,
            activity_type_id=activity_type_id,
            reserved_geometry=reserved_geometry,
            start_at=start_at,
            end_at=end_at,
            status="CONFIRMED",
            cancellation_reason=None,
            created_by=created_by,
        )
        session.add(reservation)
        session.flush()
        return reservation

    def get_by_id_in_project(
        self,
        session: Session,
        *,
        reservation_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> Reservation | None:
        stmt = (
            select(Reservation)
            .options(
                joinedload(Reservation.work_zone),
                joinedload(Reservation.activity_type),
            )
            .where(
                Reservation.id == reservation_id,
                Reservation.project_id == project_id,
            )
        )
        return session.scalar(stmt)

    def list_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        status_filter: str | None = None,
        work_package_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Reservation], int]:
        filters = [Reservation.project_id == project_id]
        if status_filter is not None:
            filters.append(Reservation.status == status_filter)
        if work_package_id is not None:
            filters.append(Reservation.work_package_id == work_package_id)

        total = int(
            session.scalar(select(func.count(Reservation.id)).where(*filters)) or 0
        )

        stmt = (
            select(Reservation)
            .options(
                joinedload(Reservation.work_zone),
                joinedload(Reservation.activity_type),
            )
            .where(*filters)
            .order_by(Reservation.start_at.asc(), Reservation.id.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = list(session.scalars(stmt).unique())
        return rows, total
