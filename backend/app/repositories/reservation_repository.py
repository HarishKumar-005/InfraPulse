"""Persistence and PostGIS spatial-temporal query repository for Reservation records."""
from __future__ import annotations

import uuid
from datetime import datetime

from geoalchemy2 import WKBElement
from sqlalchemy import ColumnElement, case, func, or_, select
from sqlalchemy.orm import Session, aliased, joinedload

from app.models.reservation import Reservation
from app.models.static_zone import StaticZone
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone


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
                joinedload(Reservation.static_zone),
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
        activity_type_id: uuid.UUID,
        reserved_geometry: WKBElement,
        start_at: datetime,
        end_at: datetime,
        created_by: uuid.UUID,
        assigned_zone_mode: str = "DYNAMIC",
        work_zone_id: uuid.UUID | None = None,
        static_zone_id: uuid.UUID | None = None,
    ) -> Reservation:
        reservation = Reservation(
            project_id=project_id,
            work_package_id=work_package_id,
            assigned_zone_mode=assigned_zone_mode,
            work_zone_id=work_zone_id if assigned_zone_mode == "DYNAMIC" else None,
            static_zone_id=static_zone_id if assigned_zone_mode == "STATIC" else None,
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

    def has_confirmed_reservation(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
    ) -> bool:
        """Return True when the work package holds at least one CONFIRMED reservation."""
        stmt = (
            select(Reservation.id)
            .where(
                Reservation.work_package_id == work_package_id,
                Reservation.status == "CONFIRMED",
            )
            .limit(1)
        )
        return session.scalar(stmt) is not None

    def get_confirmed_for_work_package(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
        project_id: uuid.UUID,
        for_update: bool = False,
    ) -> Reservation | None:
        """Fetch an active CONFIRMED reservation for a project work package."""
        stmt = (
            select(Reservation)
            .where(
                Reservation.project_id == project_id,
                Reservation.work_package_id == work_package_id,
                Reservation.status == "CONFIRMED",
            )
            .order_by(Reservation.created_at.desc(), Reservation.id.desc())
            .limit(1)
        )
        if for_update:
            stmt = stmt.with_for_update(of=Reservation)
        return session.scalar(stmt)

    def get_latest_status_for_work_package(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
    ) -> str | None:
        """Return 'CONFIRMED' if any active reservation exists, else latest 'CANCELLED' or None."""
        priority = case((Reservation.status == "CONFIRMED", 0), else_=1)
        stmt = (
            select(Reservation.status)
            .where(Reservation.work_package_id == work_package_id)
            .order_by(
                priority.asc(),
                Reservation.updated_at.desc(),
                Reservation.created_at.desc(),
                Reservation.id.desc(),
            )
            .limit(1)
        )
        return session.scalar(stmt)

    def get_by_id_in_project(
        self,
        session: Session,
        *,
        reservation_id: uuid.UUID,
        project_id: uuid.UUID,
        for_update: bool = False,
    ) -> Reservation | None:
        stmt = (
            select(Reservation)
            .options(
                joinedload(Reservation.work_package),
                joinedload(Reservation.work_zone),
                joinedload(Reservation.static_zone),
                joinedload(Reservation.activity_type),
            )
            .where(
                Reservation.id == reservation_id,
                Reservation.project_id == project_id,
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=Reservation)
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
                joinedload(Reservation.static_zone),
                joinedload(Reservation.activity_type),
            )
            .where(*filters)
            .order_by(Reservation.start_at.asc(), Reservation.id.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = list(session.scalars(stmt).unique())
        return rows, total

    @staticmethod
    def _confirmed_pair_overlap_filters(
        r1: type[Reservation],
        r2: type[Reservation],
        *,
        project_id: uuid.UUID,
    ) -> list[ColumnElement[bool]]:
        return [
            r1.project_id == project_id,
            r2.project_id == project_id,
            r1.status == "CONFIRMED",
            r2.status == "CONFIRMED",
            r1.start_at < r2.end_at,
            r2.start_at < r1.end_at,
            func.ST_Intersects(r1.reserved_geometry, r2.reserved_geometry),
        ]

    def list_confirmed_pair_overlaps(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        canonical_activity_a_id: uuid.UUID,
        canonical_activity_b_id: uuid.UUID,
        limit: int = 25,
    ) -> tuple[int, list[tuple[Reservation, Reservation]]]:
        """Find existing CONFIRMED reservation pairs overlapping in geometry and UTC window.

        Strictly read-only diagnostic query: never mutates, locks, or cancels reservations.
        """
        r1 = aliased(Reservation)
        r2 = aliased(Reservation)

        pair_filters = self._confirmed_pair_overlap_filters(
            r1,
            r2,
            project_id=project_id,
        )
        if canonical_activity_a_id == canonical_activity_b_id:
            pair_filters.extend(
                [
                    r1.activity_type_id == canonical_activity_a_id,
                    r2.activity_type_id == canonical_activity_a_id,
                    r1.id < r2.id,
                ]
            )
        else:
            pair_filters.extend(
                [
                    r1.activity_type_id == canonical_activity_a_id,
                    r2.activity_type_id == canonical_activity_b_id,
                ]
            )

        total_count = int(
            session.scalar(
                select(func.count())
                .select_from(r1)
                .join(r2, r1.project_id == r2.project_id)
                .where(*pair_filters)
            )
            or 0
        )
        if total_count == 0:
            return 0, []

        stmt = (
            select(r1, r2)
            .options(
                joinedload(r1.work_package),
                joinedload(r1.work_zone),
                joinedload(r1.static_zone),
                joinedload(r1.activity_type),
                joinedload(r2.work_package),
                joinedload(r2.work_zone),
                joinedload(r2.static_zone),
                joinedload(r2.activity_type),
            )
            .where(*pair_filters)
            .order_by(r1.start_at.asc(), r1.id.asc(), r2.id.asc())
            .limit(limit)
        )
        rows = [(row[0], row[1]) for row in session.execute(stmt).unique().all()]
        return total_count, rows

    def list_zone_ids_with_confirmed_reservations(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_mode: str = "DYNAMIC",
    ) -> set[uuid.UUID]:
        """Return distinct zone IDs holding at least one CONFIRMED reservation in ``zone_mode``."""
        zone_id_expr = (
            Reservation.static_zone_id if zone_mode == "STATIC" else Reservation.work_zone_id
        )
        rows = session.scalars(
            select(zone_id_expr)
            .where(
                Reservation.project_id == project_id,
                Reservation.assigned_zone_mode == zone_mode,
                Reservation.status == "CONFIRMED",
            )
            .distinct()
        ).all()
        return {row for row in rows if row is not None}

    def list_confirmed_overlap_activity_pairs_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
    ) -> list[
        tuple[uuid.UUID, str, uuid.UUID, uuid.UUID, uuid.UUID, str, uuid.UUID, uuid.UUID]
    ]:
        """Return spatially & temporally overlapping CONFIRMED reservation pairs in a project.

        Each tuple is
        ``(res_a_id, mode_a, zone_a_id, act_a_id, res_b_id, mode_b, zone_b_id, act_b_id)``.
        """
        r1 = aliased(Reservation)
        r2 = aliased(Reservation)
        pair_filters = self._confirmed_pair_overlap_filters(
            r1,
            r2,
            project_id=project_id,
        )
        stmt = (
            select(
                r1.id,
                r1.assigned_zone_mode,
                func.coalesce(r1.work_zone_id, r1.static_zone_id),
                r1.activity_type_id,
                r2.id,
                r2.assigned_zone_mode,
                func.coalesce(r2.work_zone_id, r2.static_zone_id),
                r2.activity_type_id,
            )
            .where(*pair_filters, r1.id < r2.id)
            .order_by(r1.id.asc(), r2.id.asc())
        )
        rows = session.execute(stmt).all()
        return [
            (row[0], str(row[1]), row[2], row[3], row[4], str(row[5]), row[6], row[7])
            for row in rows
        ]

    def list_requested_overlap_pairs_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
    ) -> list[
        tuple[uuid.UUID, str, uuid.UUID, uuid.UUID, uuid.UUID, str, uuid.UUID, uuid.UUID]
    ]:
        """Return REQUESTED work packages overlapping CONFIRMED reservations in space & UTC time.

        Handles both DYNAMIC and STATIC zone references while excluding archived dynamic zones
        and inactive static zones. Each tuple is
        ``(wp_id, wp_mode, wp_zone_id, wp_act_id, res_id, res_mode, res_zone_id, res_act_id)``.
        """
        stmt = (
            select(
                WorkPackage.id,
                WorkPackage.assigned_zone_mode,
                func.coalesce(WorkPackage.work_zone_id, WorkPackage.static_zone_id),
                WorkPackage.activity_type_id,
                Reservation.id,
                Reservation.assigned_zone_mode,
                func.coalesce(Reservation.work_zone_id, Reservation.static_zone_id),
                Reservation.activity_type_id,
            )
            .outerjoin(WorkZone, WorkPackage.work_zone_id == WorkZone.id)
            .outerjoin(StaticZone, WorkPackage.static_zone_id == StaticZone.id)
            .join(Reservation, Reservation.project_id == WorkPackage.project_id)
            .where(
                WorkPackage.project_id == project_id,
                WorkPackage.status == "REQUESTED",
                or_(
                    WorkZone.status != "ARCHIVED",
                    StaticZone.is_active.is_(True),
                ),
                Reservation.status == "CONFIRMED",
                Reservation.start_at < WorkPackage.planned_end_at,
                Reservation.end_at > WorkPackage.planned_start_at,
                func.ST_Intersects(
                    Reservation.reserved_geometry,
                    func.coalesce(WorkZone.geometry, StaticZone.geometry),
                ),
            )
            .order_by(WorkPackage.id.asc(), Reservation.id.asc())
        )
        rows = session.execute(stmt).all()
        return [
            (row[0], str(row[1]), row[2], row[3], row[4], str(row[5]), row[6], row[7])
            for row in rows
        ]

    def list_confirmed_work_package_ids_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
    ) -> set[uuid.UUID]:
        rows = session.scalars(
            select(Reservation.work_package_id)
            .where(
                Reservation.project_id == project_id,
                Reservation.status == "CONFIRMED",
            )
            .distinct()
        ).all()
        return set(rows)
