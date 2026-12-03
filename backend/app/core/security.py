"""Security primitives module (Argon2id & JWT implemented in Phase 1 / Week 1 / Day 4)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TokenClaims:
    """Minimal placeholder claim contract for Day 4 authentication implementation."""

    subject: str
    email: str
