"""Persistence and PostgreSQL recursive-CTE DAG queries for TaskDependency."""
from __future__ import annotations

import uuid

from sqlalchemy import select, text
from sqlalchemy.orm import Session, aliased, joinedload

from app.models.task_dependency import TaskDependency
from app.models.work_package import WorkPackage


class DependencyRepository:
    """Database persistence and bounded graph traversal for TaskDependency edges."""

    def get_edge(
        self,
        session: Session,
        *,
        predecessor_work_package_id: uuid.UUID,
        successor_work_package_id: uuid.UUID,
    ) -> TaskDependency | None:
        stmt = select(TaskDependency).where(
            TaskDependency.predecessor_work_package_id == predecessor_work_package_id,
            TaskDependency.successor_work_package_id == successor_work_package_id,
        )
        return session.scalar(stmt)

    def create_edge(
        self,
        session: Session,
        *,
        predecessor_work_package_id: uuid.UUID,
        successor_work_package_id: uuid.UUID,
        is_mandatory: bool,
        created_by: uuid.UUID,
    ) -> TaskDependency:
        edge = TaskDependency(
            predecessor_work_package_id=predecessor_work_package_id,
            successor_work_package_id=successor_work_package_id,
            is_mandatory=is_mandatory,
            created_by=created_by,
        )
        session.add(edge)
        session.flush()
        return edge

    def delete_edge(self, session: Session, edge: TaskDependency) -> None:
        session.delete(edge)
        session.flush()

    def path_exists(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        start_work_package_id: uuid.UUID,
        target_work_package_id: uuid.UUID,
    ) -> bool:
        """Return True iff a directed path start ->* target exists within project_id.

        Uses PostgreSQL ``WITH RECURSIVE ... UNION`` deduplication on ``node_id`` so
        arbitrary-length chains and multi-path diamonds remain O(V + E) with no
        arbitrary depth cutoff and terminate cleanly.
        """
        stmt = text(
            """
            WITH RECURSIVE reachable(node_id) AS (
                SELECT td.successor_work_package_id
                FROM task_dependencies td
                JOIN work_packages src ON src.id = td.predecessor_work_package_id
                JOIN work_packages dst ON dst.id = td.successor_work_package_id
                WHERE td.predecessor_work_package_id = :start_id
                  AND src.project_id = :project_id
                  AND dst.project_id = :project_id
                UNION
                SELECT td.successor_work_package_id
                FROM task_dependencies td
                JOIN reachable r ON td.predecessor_work_package_id = r.node_id
                JOIN work_packages dst ON dst.id = td.successor_work_package_id
                WHERE dst.project_id = :project_id
            )
            SELECT 1
            FROM reachable
            WHERE node_id = :target_id
            LIMIT 1
            """
        )
        found = session.execute(
            stmt,
            {
                "project_id": project_id,
                "start_id": start_work_package_id,
                "target_id": target_work_package_id,
            },
        ).scalar_one_or_none()
        return found is not None

    def list_predecessors_for_package(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
    ) -> list[TaskDependency]:
        """List all incoming prerequisite edges with loaded predecessor WorkPackage."""
        stmt = (
            select(TaskDependency)
            .join(WorkPackage, WorkPackage.id == TaskDependency.predecessor_work_package_id)
            .options(
                joinedload(TaskDependency.predecessor).joinedload(WorkPackage.contractor),
            )
            .where(TaskDependency.successor_work_package_id == work_package_id)
            .order_by(TaskDependency.created_at.asc(), TaskDependency.id.asc())
        )
        return list(session.scalars(stmt).unique())

    def list_successors_for_package(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
    ) -> list[TaskDependency]:
        """List all outgoing dependent edges with loaded successor WorkPackage."""
        stmt = (
            select(TaskDependency)
            .join(WorkPackage, WorkPackage.id == TaskDependency.successor_work_package_id)
            .options(
                joinedload(TaskDependency.successor).joinedload(WorkPackage.contractor),
            )
            .where(TaskDependency.predecessor_work_package_id == work_package_id)
            .order_by(TaskDependency.created_at.asc(), TaskDependency.id.asc())
        )
        return list(session.scalars(stmt).unique())

    def get_impact_graph(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        root_work_package_id: uuid.UUID,
    ) -> tuple[set[uuid.UUID], set[uuid.UUID], list[WorkPackage], list[TaskDependency]]:
        """Return deduplicated ancestors, descendants, ordered nodes, and project-scoped edges.

        Uses PostgreSQL ``WITH RECURSIVE ... UNION`` traversal in both upstream and
        downstream directions with global node_id deduplication and no depth cutoff.
        """
        ancestors_sql = text(
            """
            WITH RECURSIVE ancestors(node_id) AS (
                SELECT td.predecessor_work_package_id
                FROM task_dependencies td
                JOIN work_packages src ON src.id = td.predecessor_work_package_id
                JOIN work_packages dst ON dst.id = td.successor_work_package_id
                WHERE td.successor_work_package_id = :root_id
                  AND src.project_id = :project_id
                  AND dst.project_id = :project_id
                UNION
                SELECT td.predecessor_work_package_id
                FROM task_dependencies td
                JOIN ancestors a ON td.successor_work_package_id = a.node_id
                JOIN work_packages src ON src.id = td.predecessor_work_package_id
                WHERE src.project_id = :project_id
            )
            SELECT node_id FROM ancestors
            """
        )
        descendants_sql = text(
            """
            WITH RECURSIVE descendants(node_id) AS (
                SELECT td.successor_work_package_id
                FROM task_dependencies td
                JOIN work_packages src ON src.id = td.predecessor_work_package_id
                JOIN work_packages dst ON dst.id = td.successor_work_package_id
                WHERE td.predecessor_work_package_id = :root_id
                  AND src.project_id = :project_id
                  AND dst.project_id = :project_id
                UNION
                SELECT td.successor_work_package_id
                FROM task_dependencies td
                JOIN descendants d ON td.predecessor_work_package_id = d.node_id
                JOIN work_packages dst ON dst.id = td.successor_work_package_id
                WHERE dst.project_id = :project_id
            )
            SELECT node_id FROM descendants
            """
        )
        params = {"project_id": project_id, "root_id": root_work_package_id}
        raw_ancestors: list[object] = list(session.execute(ancestors_sql, params).scalars().all())
        raw_descendants: list[object] = list(
            session.execute(descendants_sql, params).scalars().all()
        )
        ancestor_ids = {uuid.UUID(str(row)) for row in raw_ancestors}
        descendant_ids = {uuid.UUID(str(row)) for row in raw_descendants}
        ancestor_ids.discard(root_work_package_id)
        descendant_ids.discard(root_work_package_id)

        all_node_ids = sorted(ancestor_ids | descendant_ids | {root_work_package_id})
        nodes_stmt = (
            select(WorkPackage)
            .options(joinedload(WorkPackage.contractor))
            .where(
                WorkPackage.project_id == project_id,
                WorkPackage.id.in_(all_node_ids),
            )
            .order_by(WorkPackage.planned_start_at.asc(), WorkPackage.id.asc())
        )
        nodes = list(session.scalars(nodes_stmt).unique())

        pred_wp = aliased(WorkPackage)
        succ_wp = aliased(WorkPackage)
        edges_stmt = (
            select(TaskDependency)
            .join(pred_wp, pred_wp.id == TaskDependency.predecessor_work_package_id)
            .join(succ_wp, succ_wp.id == TaskDependency.successor_work_package_id)
            .where(
                pred_wp.project_id == project_id,
                succ_wp.project_id == project_id,
                TaskDependency.predecessor_work_package_id.in_(all_node_ids),
                TaskDependency.successor_work_package_id.in_(all_node_ids),
            )
            .order_by(
                TaskDependency.predecessor_work_package_id.asc(),
                TaskDependency.successor_work_package_id.asc(),
            )
        )
        edges = list(session.scalars(edges_stmt))
        return ancestor_ids, descendant_ids, nodes, edges
