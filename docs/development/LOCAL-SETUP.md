# InfraPulse — Local Development Setup Guide

Back to [README](../../README.md) · Related: [Environment Configuration](ENVIRONMENT-CONFIGURATION.md) · [Database Guide](../database/DATABASE-GUIDE.md) · [Testing Guide](../testing/TESTING-GUIDE.md)

This guide walks a new developer from cloning the repository to running, inspecting, and troubleshooting InfraPulse locally.

---

## 1. Prerequisites

Verified against `backend/pyproject.toml`, `infrastructure/docker/backend.Dockerfile`, `infrastructure/docker/frontend.Dockerfile`, and `docker-compose.yml`:

| Tool | Required / Verified Version | Purpose |
|---|---|---|
| **Operating System** | Windows 10/11 (PowerShell 5.1+ / 7+), macOS, or Linux | Host execution & Docker Desktop |
| **Git** | Any current version | Cloning repository |
| **Docker Desktop / Engine** | With Docker Compose v2+ (`docker compose version`) | PostgreSQL/PostGIS, SeaweedFS, optional full-stack containers |
| **Python** | **3.13** (`requires-python = ">=3.13,<3.14"`; Docker uses `python:3.13.18-slim`) | Host-side role provisioning, Alembic migrations, CLI, backend tests, local `uvicorn` |
| **Node.js & npm** | **Node.js 24+** (`node:24.23.0-alpine` in Docker) and npm | Frontend dependencies, dev server, Vitest, lint, build |

> **No GPU or local ML model files required.** All core InfraPulse features run without AI credentials or ONNX models. Cloud AI integrations are optional and disabled by default.

---

## 2. Initial Setup (Docker Compose Mode — Recommended)

### Step 1: Clone and enter the repository

```powershell
git clone <repository-url> InfraPulse
cd InfraPulse
```

### Step 2: Create your local `.env`

Copy the safe template and edit `.env` locally to replace placeholder passwords and generate a strong `JWT_SECRET_KEY` (at least 32 characters):

**Windows PowerShell:**
```powershell
Copy-Item .env.example .env
```

**Linux / macOS:**
```bash
cp .env.example .env
```

Generate a random 32+ character JWT secret (never paste it into Git or chat):

```powershell
py -3.13 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Keep `.env` Git-ignored. See [ENVIRONMENT-CONFIGURATION.md](ENVIRONMENT-CONFIGURATION.md) for every variable and important default differences between `.env.example`, `docker-compose.yml`, and `backend/app/core/config.py`.

### Step 3: Set up the Python 3.13 virtual environment

Even if you run the API inside Docker, a host virtual environment is used for role provisioning (`provision_db_roles.py`), Alembic migrations, CLI commands (`app.cli`), and automated tests.

**Windows PowerShell:**
```powershell
py -3.13 -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install --upgrade pip
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
```

**Linux / macOS:**
```bash
python3.13 -m venv backend/.venv
backend/.venv/bin/python -m pip install --upgrade pip
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
backend/.venv/bin/python -m pip install -r backend/requirements.txt
```

> **Why both requirements files?** `backend/requirements-dev.txt` is currently missing `google-genai==3.11.0`, which is pinned in `backend/requirements.txt`. Installing `requirements-dev.txt` followed by `requirements.txt` ensures `app.main` imports cleanly and both runtime and dev tools (`pytest`, `ruff`, `mypy`) are available.

### Step 4: Start database & object storage, provision DB roles, and migrate

```powershell
# Start PostgreSQL/PostGIS and SeaweedFS first
docker compose up -d db seaweedfs
docker compose ps

# Provision least-privilege roles (infrapulse_owner, APP_DB_USER, MIGRATOR_DB_USER) idempotently
$env:PYTHONPATH='backend'; backend/.venv/Scripts/python.exe backend/scripts/provision_db_roles.py

# Apply all 19 Alembic migrations using MIGRATOR_DB_* credentials
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current
```

On **Linux / macOS**, replace the role provisioning line with:
```bash
PYTHONPATH=backend backend/.venv/bin/python backend/scripts/provision_db_roles.py
```

Expected Alembic revision: `2d9ef637df79 (head)`.

### Step 5: Build and start the full stack, then initialize private storage

```powershell
docker compose up -d --build
docker compose ps

# Create/verify the private S3 bucket (infrapulse-evidence)
Push-Location backend
.\.venv\Scripts\python.exe -m app.cli init-storage
Pop-Location
```

> **Note for `init-storage` on the host:** In `.env.example`, `S3_ENDPOINT_URL` is set to `http://seaweedfs:8333` for Docker-network resolution. When running `app.cli init-storage` from the host, override it to `http://localhost:8333` for that command if `seaweedfs` does not resolve on your host:
> ```powershell
> $env:S3_ENDPOINT_URL='http://localhost:8333'
> Push-Location backend; .\.venv\Scripts\python.exe -m app.cli init-storage; Pop-Location
> Remove-Item Env:S3_ENDPOINT_URL
> ```

### Step 6: Verify endpoints

| URL | Expected Result |
|---|---|
| `http://localhost:5173` | InfraPulse web app (`/login` when signed out) |
| `http://localhost:8000/health` | `{"status":"ok","service":"InfraPulse API"}` |
| `http://localhost:8000/api/v1/health` | `{"status":"ok","service":"InfraPulse API","environment":"development","vision_enabled":false}` |
| `http://localhost:8000/api/v1/docs` | FastAPI interactive Swagger UI (disabled when `APP_ENV=production`) |
| `http://localhost:8000/api/v1/redoc` | ReDoc OpenAPI viewer (disabled when `APP_ENV=production`) |
| `http://localhost:8000/api/v1/openapi.json` | Live generated OpenAPI JSON schema (disabled when `APP_ENV=production`) |

Check health from PowerShell:
```powershell
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod http://localhost:8000/api/v1/health
(Invoke-WebRequest -Uri http://localhost:5173/ -UseBasicParsing).StatusCode
```

---

## 3. Provisioning Accounts & Sample Data (CLI)

InfraPulse has no public self-registration. All initial provisioning runs through `python -m app.cli` from `backend/`.

### Option A: Development Demo Seeder (Local Dev Only)

Guarded by `APP_ENV=development` **and** `DEMO_SEED_ENABLED=true` (refused in `test`, `staging`, or `production`).

1. Set `DEMO_SEED_ENABLED=true` and your own 12–128 character passwords in your Git-ignored `.env`:
   - `DEMO_ADMIN_PASSWORD`
   - `DEMO_SUPERVISOR_PASSWORD`
   - `DEMO_ENGINEER_PASSWORD`
   - `DEMO_INSPECTOR_PASSWORD`
   - `DEMO_PLATFORM_ADMIN_PASSWORD` *(optional; needed for `seed-demo-platform-admin` or including the 5th role)*
2. Preview first (zero writes), then seed:
   ```powershell
   Push-Location backend
   .\.venv\Scripts\python.exe -m app.cli seed-demo --dry-run
   .\.venv\Scripts\python.exe -m app.cli seed-demo
   .\.venv\Scripts\python.exe -m app.cli seed-demo-platform-admin
   Pop-Location
   ```
3. Reset `DEMO_SEED_ENABLED=false` in `.env` when finished.

Demo user emails provisioned (using the passwords you configured in `.env`):
- `admin@infrapulse.example.com` (`PROJECT_ADMINISTRATOR`)
- `supervisor@infrapulse.example.com` (`CONTRACTOR_SUPERVISOR`)
- `engineer@infrapulse.example.com` (`FIELD_ENGINEER`)
- `inspector@infrapulse.example.com` (`QUALITY_INSPECTOR`)
- `platformadmin@infrapulse.example.com` (`PLATFORM_ADMINISTRATOR`)

> Sessions store the short-lived JWT access token in React memory per browser tab (refresh uses an `HttpOnly` cookie), so use separate browser profiles/incognito windows when testing different roles simultaneously.

### Option B: Manual Controlled CLI Provisioning

```powershell
Push-Location backend

# Bootstrap the initial installation-wide PLATFORM_ADMINISTRATOR (one-time lock once active)
.\.venv\Scripts\python.exe -m app.cli bootstrap-platform-admin --email <admin-email> --create-if-missing --display-name "Platform Admin"

# Or create individual users and project roles directly
.\.venv\Scripts\python.exe -m app.cli create-user
.\.venv\Scripts\python.exe -m app.cli create-project --name "Metro Corridor Phase 1" --admin-email <admin-email>
.\.venv\Scripts\python.exe -m app.cli assign-project-role --project-id <PROJECT_UUID> --email <user-email> --role QUALITY_INSPECTOR
.\.venv\Scripts\python.exe -m app.cli assign-project-role --project-id <PROJECT_UUID> --email <sup-email> --role CONTRACTOR_SUPERVISOR --contractor-id <CONTRACTOR_UUID>

Pop-Location
```

For the full 19-stage end-to-end operator walkthrough, see [INFRAPULSE-COMPLETE-USER-GUIDE-AND-DEMO-MANUAL.pdf](../guides/INFRAPULSE-COMPLETE-USER-GUIDE-AND-DEMO-MANUAL.pdf).

---

## 4. Host-Dev Mode (Hot Reload Outside Containers)

Choose **either** Docker mode (above) **or** host-dev mode so ports `8000` and `5173` do not conflict.

```powershell
# 1. Run only infrastructure services in Docker
docker compose stop backend frontend
docker compose up -d db seaweedfs

# 2. Terminal 1 — FastAPI backend with auto-reload (uses localhost DB fallback via resolve_database_url)
$env:S3_ENDPOINT_URL='http://localhost:8333'
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000

# 3. Terminal 2 — Vite frontend dev server (proxies /api/v1 -> http://localhost:8000 when VITE_API_PROXY_TARGET unset)
cd frontend
npm install
$env:VITE_API_PROXY_TARGET='http://localhost:8000'
npm run dev
```

On **Linux / macOS**, use `backend/.venv/bin/python` and `EXPORT_VAR=val <cmd>`.

> **Host-mode note:** If your `.env` sets `VITE_API_PROXY_TARGET=http://backend:8000` for Docker Compose, overriding it to `http://localhost:8000` in Terminal 2 is required when running `npm run dev` on the host.

---

## 5. Inspecting Logs & Managing Services

```powershell
# Service status
docker compose ps

# Follow logs for a single service
docker compose logs -f backend
docker compose logs -f frontend
docker compose logs -f db
docker compose logs -f seaweedfs

# Restart or rebuild a single service after .env or code changes
docker compose restart backend
docker compose up -d --build backend frontend

# Validate merged Compose config without starting containers
docker compose config

# Stop all containers safely (preserves postgres_data and seaweedfs_data volumes)
docker compose down
```

> **Never run `docker compose down -v`** unless you explicitly intend to permanently wipe both the PostgreSQL database and SeaweedFS evidence storage volumes.

---

## 6. Troubleshooting

| Symptom | Likely Cause | Fix |
|---|---|---|
| `backend` exits or restarts with `ValidationError` on `APP_DB_PASSWORD` | `.env` missing or `APP_DB_PASSWORD` unset | Copy `.env.example` to `.env` and populate `APP_DB_PASSWORD` (Compose marks it mandatory). |
| `backend` exits with `ValidationError` on `GEMINI_HELIUM_RPM/TPM/RPD` | Empty strings or missing explicit Helium limits when `GEMINI_HELIUM_ENABLED=true` | Keep `GEMINI_HELIUM_ENABLED=false`, or set all three (`5`, `250000`, `20`). |
| `backend` exits with `CLOUDFLARE_ACCOUNT_ID` or `GEMINI_API_KEY` error | `AI_INSPECTION_ENABLED=true` without matching non-placeholder credentials | Keep `AI_INSPECTION_ENABLED=false` unless testing cloud AI with valid credentials. |
| `ModuleNotFoundError: No module named 'google'` on host | Only `requirements-dev.txt` installed (missing `google-genai`) | Run `backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt`. |
| DB connection refused / `password authentication failed` | `db` not healthy yet or `provision_db_roles.py` not run | Run `docker compose up -d db`, wait for `(healthy)`, then run `provision_db_roles.py` with `PYTHONPATH=backend`. |
| `alembic upgrade head` fails with permission error | Connecting as `APP_DB_USER` instead of `MIGRATOR_DB_USER` | Ensure `MIGRATOR_DB_USER` & `MIGRATOR_DB_PASSWORD` are set in `.env` and `provision_db_roles.py` has been run. |
| Evidence upload returns storage error | `infrapulse-evidence` bucket not initialized or wrong `S3_ENDPOINT_URL` | Run `python -m app.cli init-storage` (using `http://localhost:8333` from host, `http://seaweedfs:8333` inside Compose). |
| Frontend `npm ci` / `npm run dev` fails or proxies return `502` | `VITE_API_PROXY_TARGET` points to `http://backend:8000` on host, or `backend` is down | Check `docker compose ps`; in host-dev mode set `VITE_API_PROXY_TARGET=http://localhost:8000`. |
| Browser shows `401` on `/api/v1/auth/refresh` on `/login` | Expected when unauthenticated with no refresh cookie yet | Sign in at `/login` with a provisioned user account. |
| `403` CSRF / Origin error on `/api/v1/auth/refresh` or `/logout` | Origin missing from `CORS_ORIGINS` / `FRONTEND_BASE_URL` | Add the exact frontend origin (e.g., `http://localhost:5173`) to `CORS_ORIGINS` and restart `backend`. |
| Basemap tiles fail while zone polygons still render | Network/CARTO rate limit or invalid optional `VITE_CARTO_BASEMAP_API_KEY` | Click **Retry basemap** or inspect `VITE_MAP_PROVIDER` / `VITE_MAP_TILE_URL` settings; zone geometry remains usable offline. |
| `ERR_CACHE_READ_FAILURE` on Leaflet CSS in Vite dev | Browser disk cache corruption | Hard refresh (`Ctrl+Shift+R`) or clear site cache in DevTools. |
