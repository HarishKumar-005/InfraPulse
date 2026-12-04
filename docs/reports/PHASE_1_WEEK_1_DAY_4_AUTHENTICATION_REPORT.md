# INFRAPULSE — PHASE 1 / WEEK 1 / DAY 4 AUTHENTICATION REPORT

**Phase / Week / Day:** Phase 1 / Week 1 / Day 4 — Authentication & User Management  
**Date:** 2026-12-03  
**Final Status:** **PASS**

---

## 1. Git Status

- **Current branch (`git branch --show-current`):** `main` (no branches created, switched, renamed, or deleted).
- **Working-tree status (`git status --short --branch`):** `## main...origin/main`
  - **Pre-existing uncommitted files preserved:** `.env.example`, `scripts/agent_hooks/guard_policy.py`, `.dockerignore`, `scripts/verify_infra.py`, plus Day 3 files (`backend/alembic.ini`, `backend/app/db/base.py`, `backend/app/models/*`, `backend/migrations/env.py`, `backend/migrations/versions/d0cbec7f6c49_initial_schema_and_reference_data.py`, `backend/pyproject.toml`, `backend/tests/test_models_and_schema.py`).
  - **Day 4 modified files:**
    - `backend/app/core/config.py`
    - `backend/app/core/security.py`
    - `backend/app/db/session.py`
    - `backend/app/models/user.py`
    - `backend/app/api/v1/dependencies.py`
    - `backend/app/api/v1/error_handlers.py`
    - `backend/app/api/v1/routers/__init__.py`
    - `backend/migrations/env.py`
    - `frontend/src/app/App.tsx`
    - `frontend/src/app/App.test.tsx`
    - `frontend/src/components/layout/AppShell.tsx`
  - **Day 4 created files:**
    - `backend/migrations/versions/8e26a8724235_add_user_token_version_and_lower_email_.py`
    - `backend/app/repositories/user_repository.py`
    - `backend/app/repositories/audit_repository.py`
    - `backend/app/schemas/auth.py`
    - `backend/app/services/auth_service.py`
    - `backend/app/api/v1/routers/auth.py`
    - `backend/app/cli.py`
    - `backend/tests/test_auth.py`
    - `frontend/src/types/auth.ts`
    - `frontend/src/services/apiClient.ts`
    - `frontend/src/services/authApi.ts`
    - `frontend/src/hooks/useAuth.ts`
    - `frontend/src/features/auth/AuthContext.tsx`
    - `frontend/src/features/auth/LoginPage.tsx`
    - `frontend/src/features/auth/ProfilePage.tsx`
    - `frontend/src/features/auth/AuthFlow.test.tsx`
    - `frontend/src/routes/ProtectedRoute.tsx`
    - `docs/reports/PHASE_1_WEEK_1_DAY_4_AUTHENTICATION_REPORT.md`

---

## 2. Authentication Architecture

- **Password hashing (`backend/app/core/security.py`):** Argon2id via `pwdlib[argon2]` (`PasswordHash((Argon2Hasher(time_cost, memory_cost),))`). Policy enforces 12–128 characters without trimming or modifying user input and without arbitrary character-class mandates. Unknown-email logins execute verification against a precomputed Argon2id `DUMMY_PASSWORD_HASH` to reduce account-enumeration timing differences.
- **JWT configuration & expiry (`backend/app/core/config.py`, `backend/app/core/security.py`):** Signed using `PyJWT` with explicit algorithm validation (`JWT_ALGORITHM = "HS256"`), required minimum 32-character `JWT_SECRET_KEY` (with placeholder rejection in `staging`/`production`), and `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (alias `ACCESS_TOKEN_EXPIRE_MINUTES`, default `30` minutes). Claims include `sub` (UUID string), `iat`, `exp`, `type: "access"`, and `ver` (integer `token_version`).
- **Token invalidation strategy:** Server-side revocation via `users.token_version` incremented atomically in PostgreSQL (`UPDATE users SET token_version = token_version + 1 ... RETURNING token_version`) on `POST /api/v1/auth/logout` and `POST /api/v1/auth/change-password`. No refresh-token table or external session broker added.
- **Authentication dependency (`backend/app/api/v1/dependencies.py`):** `get_current_user` extracts the Bearer token via `HTTPBearer(auto_error=False)`, validates signature/claims/type/expiry, loads the `User` from PostgreSQL, enforces `is_active is True` and `user.token_version == claims.token_version`, and returns HTTP `401` with `WWW-Authenticate: Bearer` on any failure.
- **Host/Docker database resolution fix (`backend/app/db/session.py`):** Added `resolve_database_url()` shared by `get_engine()` and `backend/migrations/env.py`. Inside Docker Compose, `db` resolves via container DNS; on the host where `db` does not resolve, it maps `host="localhost"` and aligns `POSTGRES_USER`/`POSTGRES_PASSWORD`/`POSTGRES_DB` from `.env` (matching `docker-compose.yml`), resolving the Day 3 host-connectivity mismatch without altering `.env` or container passwords.

---

## 3. Database Changes

- **User model (`backend/app/models/user.py`):**
  - Added `token_version` (`Integer`, `nullable=False`, `default=1`, `server_default=text("1")`).
  - Added unique functional index `uq_users_email_lower` on `lower(email)` while retaining `uq_users_email`.
- **Day 4 Alembic revision:** `8e26a8724235` (`8e26a8724235_add_user_token_version_and_lower_email_.py`), chained cleanly onto untouched Day 3 revision `d0cbec7f6c49`.
- **Schema integrity:** All 17 application tables remain intact; no new tables were added; `roles` (4), `activity_types` (3), and `evidence_requirements` (3) remain intact; `users` has 0 test rows left behind.

---

## 4. API Endpoints

| Endpoint | HTTP Method | Auth Required | Purpose | Observed Test Status |
|---|---|---|---|---|
| `/api/v1/auth/login` | `POST` | No | Normalize email, verify Argon2id password, issue Bearer JWT + `UserPublic`, audit login | `200` (valid), `401` (bad password / unknown / inactive) |
| `/api/v1/auth/me` | `GET` | Yes (`Bearer`) | Return authenticated `UserPublic` profile | `200` (valid), `401` (missing / malformed / tampered / expired / wrong type / revoked / inactive) |
| `/api/v1/auth/me` | `PATCH` | Yes (`Bearer`) | Update permitted `display_name` only (`extra="forbid"`) | `200` (valid), `422` (disallowed extra fields) |
| `/api/v1/auth/logout` | `POST` | Yes (`Bearer`) | Atomically increment `token_version` to revoke issued tokens and audit logout | `200` (subsequent `/me` → `401`) |
| `/api/v1/auth/change-password` | `POST` | Yes (`Bearer`) | Verify current password, enforce 12–128 policy, update Argon2id hash, bump `token_version` | `200` (old tokens → `401`), `400` (wrong current password) |

---

## 5. User Provisioning

- **CLI command:** `python -m app.cli create-user` (`backend/app/cli.py`, run with `backend/.venv/Scripts/python.exe` from `backend/` or `PYTHONPATH=backend`).
- **Password prompt security:** Uses `getpass.getpass()` for password and confirmation; never accepts passwords as CLI arguments and never prints plaintext passwords or hashes.
- **Duplicate prevention:** Normalizes email (`strip().lower()`), checks `lower(email)` via `UserRepository.get_by_email`, and enforces uniqueness in PostgreSQL via `uq_users_email_lower`.
- **Role-assignment boundary:** Creates active users with `token_version=1` and zero `user_project_roles` rows; no public self-registration endpoint exists.
- **Audit logging:** Writes `USER_CREATED_CLI`, `AUTH_LOGIN_SUCCEEDED`, `AUTH_LOGOUT`, `AUTH_PROFILE_UPDATED`, and `AUTH_PASSWORD_CHANGED` to append-only `audit_events` (`project_id=None`, `actor_user_id=user.id`).

---

## 6. Frontend Implementation

- **Login page (`frontend/src/features/auth/LoginPage.tsx`):** Implements `DESIGN.md` warm survey-paper / drafting-white / Survey Blue / 1px hairline styling, email & password inputs with accessible show/hide toggle (`aria-pressed`), validation, loading state (`Signing in...`), generic invalid-credentials alert, and no self-registration link.
- **Authentication provider & API client (`frontend/src/features/auth/AuthContext.tsx`, `frontend/src/hooks/useAuth.ts`, `frontend/src/services/apiClient.ts`, `frontend/src/services/authApi.ts`):** Stores `accessToken` and `user` strictly in React in-memory state (never in `localStorage`, `sessionStorage`, or URLs), attaches `Authorization: Bearer` headers, clears TanStack Query cache on logout, and clears session on HTTP `401`.
- **Protected routes (`frontend/src/routes/ProtectedRoute.tsx`, `frontend/src/app/App.tsx`):** Redirects unauthenticated visitors on `/` and `/profile` to `/login`; leaves `/login` public.
- **Profile & password-change UI (`frontend/src/features/auth/ProfilePage.tsx`, `frontend/src/components/layout/AppShell.tsx`):** Displays safe account fields (`email`, `is_active`, `id`, UTC `created_at`) and provides `display_name` update, password change (12–128 chars + confirmation match), and sign-out controls.

---

## 7. Security Verification

- Plaintext passwords never persisted (`$argon2id$` verified); passwords never trimmed on verification.
- `JWT_SECRET_KEY` validated for >= 32 characters and placeholder rejection outside dev/test.
- Expired, malformed, tampered, wrong-type (`type != "access"`), and revoked (`ver != token_version`) JWTs all return HTTP `401` with `WWW-Authenticate: Bearer`.
- Inactive accounts (`is_active=False`) cannot log in or use previously issued tokens (`401`).
- `UserPublic` schema and API responses never expose `password_hash` or `token_version`; `UpdateProfileRequest` rejects extra fields (`extra="forbid"`).
- **Remaining deployment limitation:** Login rate limiting is not implemented in-process (and a process-local limiter would not provide distributed protection); place rate limiting / brute-force protection at an edge proxy / API gateway in deployment.

---

## 8. Test & Verification Results

| Check | Command | Result |
|---|---|---|
| Backend tests | `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | **PASS** — `18 passed, 1 warning in 23.94s` |
| Ruff lint | `backend/.venv/Scripts/python.exe -m ruff check backend` | **PASS** — `All checks passed!` |
| Mypy types | `backend/.venv/Scripts/python.exe -m mypy backend/app` | **PASS** — `Success: no issues found in 45 source files` |
| Frontend typecheck | `npm run typecheck` (in `frontend/`) | **PASS** — `tsc -b --noEmit` exited `0` |
| Frontend ESLint | `npm run lint` (in `frontend/`) | **PASS** — `eslint .` exited `0` |
| Frontend build | `npm run build` (in `frontend/`) | **PASS** — `vite v8.4.1` built 76 modules in 222ms |
| Frontend Vitest | `npm test -- --run` (in `frontend/`) | **PASS** — `2` files, `4 passed` |
| Dev DB Alembic state | `alembic -c backend/alembic.ini current / heads / check` | **PASS** — `8e26a8724235 (head)`, `No new upgrade operations detected.` |
| Disposable DB round-trip | `upgrade head` → `downgrade -1` → `upgrade head` on `infrapulse_migration_test` | **PASS** — returned to `8e26a8724235 (head)` cleanly |
| Live Compose stack | `docker compose up -d --build backend frontend` + HTTP probes | **PASS** — `/health` `200`, `/api/v1/health` `200`, `/api/v1/auth/me` (unauth) `401 Bearer`, frontend `/` `200` |

---

## 9. Known Issues & Notes

- **`.env.example` / `.env` password alignment:** `.env.example` retains `POSTGRES_PASSWORD=infrapulse05` alongside `DATABASE_URL=...:local_only_change_me_123@...`. `resolve_database_url()` safely bridges this for host-side Python execution without modifying `.env`; aligning `.env` manually remains optional for the owner.
- **Browser UI visual walkthrough (`/browser`):** Automated unit/component tests (`Vitest` + `Testing Library`) passed, while a live browser walkthrough of `/login` and `/profile` against the running stack was not executed in this Day 4 task (full visual QA is scheduled with `/browser` as UI workflows expand).
- **Test warning:** `starlette.testclient` emits `StarletteDeprecationWarning` for `httpx` vs `httpx2` under the pinned `httpx` baseline; all 18 backend tests pass cleanly.

---

## 10. Final Status

**PASS** — Authentication, Argon2id hashing, PyJWT access tokens, token-version revocation, Day 4 Alembic migration, CLI provisioning, audit logging, and React login/profile integration are verified and ready for **Phase 1 / Week 1 / Day 5 — Four-Role RBAC & Project Membership**.
