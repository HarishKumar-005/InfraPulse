"""PostgreSQL transaction-scoped advisory lock helpers."""
from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

# Lock namespaces prevent cross-domain key collisions between subsystems.
# Canonical acquisition order when combining namespaces in one transaction:
# 1000 -> 1001 -> 1002 -> 1003 -> 1004 -> 1005 -> 2001 -> 2002 -> 2003 -> 2004 -> 2005
LOCK_NAMESPACE_PLATFORM_ADMIN = 1000
LOCK_NAMESPACE_MEMBERSHIP = 1001
LOCK_NAMESPACE_CONTRACTOR = 1002
LOCK_NAMESPACE_WORK_ZONE = 1003
LOCK_NAMESPACE_ACTIVITY_COMPATIBILITY = 1004
LOCK_NAMESPACE_EVIDENCE_REQUIREMENT = 1005
LOCK_NAMESPACE_RESERVATION = 2001
LOCK_NAMESPACE_DEPENDENCY = 2002
LOCK_NAMESPACE_AI_SCREENING = 2003
LOCK_NAMESPACE_PAYMENT = 2004
LOCK_NAMESPACE_PAYMENT_EXECUTION = 2005

PLATFORM_GLOBAL_LOCK_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")


def _project_lock_subkey(project_id: uuid.UUID) -> int:
    """Derive a deterministic signed 32-bit integer key from a project UUID."""
    digest = hashlib.blake2b(project_id.bytes, digest_size=4).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)


def acquire_project_advisory_lock(
    session: Session,
    *,
    namespace: int,
    project_id: uuid.UUID,
) -> None:
    """Acquire a transaction-scoped exclusive PostgreSQL advisory lock.

    Must be called inside an open database transaction; PostgreSQL releases the
    lock automatically on COMMIT or ROLLBACK.
    """
    subkey = _project_lock_subkey(project_id)
    session.execute(
        text("SELECT pg_advisory_xact_lock(:ns, :key)"),
        {"ns": namespace, "key": subkey},
    )


def acquire_evidence_advisory_lock(
    session: Session,
    *,
    namespace: int,
    evidence_id: uuid.UUID,
) -> None:
    """Acquire a transaction-scoped exclusive PostgreSQL advisory lock keyed by evidence_id."""
    subkey = _project_lock_subkey(evidence_id)
    session.execute(
        text("SELECT pg_advisory_xact_lock(:ns, :key)"),
        {"ns": namespace, "key": subkey},
    )
