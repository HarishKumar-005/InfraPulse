# InfraPulse — Complete Hands-On Demonstration & Project Understanding Guide

> **Audience:** You (the InfraPulse builder & presenter), keeping this guide open beside your browser (`http://localhost:5173`) and PowerShell terminal to run a complete manual end-to-end demonstration across all 4 roles and confidently explain every technical layer behind it.
>
> **Implementation Truthfulness Note:** Everything in this guide is verified directly against the live codebase (API routers, SQLAlchemy/PostGIS models, Alembic migrations, CLI commands, and React UI). Where a capability is CLI-only (user/project creation), API-only (activity compatibility editing), or intentionally deferred (`VISION_ENABLED=false` AI pothole screening), this guide explicitly calls that out so you are never surprised during a live demo.

---

## Table of Contents

1. [What InfraPulse Actually Does (Plain-English Big Picture)](#1-what-infrapulse-actually-does-plain-english-big-picture)
2. [Prerequisites & Application Startup (Windows PowerShell)](#2-prerequisites--application-startup-windows-powershell)
3. [Demo Accounts, Environment Setup & Current Scope Boundaries](#3-demo-accounts-environment-setup--current-scope-boundaries)
4. [Role-by-Role Capability Overview (RBAC Cheat Sheet)](#4-role-by-role-capability-overview-rbac-cheat-sheet)
5. [Sequential End-to-End Live Demonstration Walkthrough](#5-sequential-end-to-end-live-demonstration-walkthrough)
   - [Part A: Project Administrator — Infrastructure, Contractors, Members & Zones](#part-a-project-administrator--infrastructure-contractors-members--zones)
   - [Part B: Contractor Supervisor — Availability Preview, 3D Conflict Check & Dependency Blocking](#part-b-contractor-supervisor--availability-preview-3d-conflict-check--dependency-blocking)
   - [Part C: Field Engineer — Field Execution & Private S3 Evidence Upload](#part-c-field-engineer--field-execution--private-s3-evidence-upload)
   - [Part D: Quality Inspector & Rework Loop — Reject → Reopen → Resubmit → Accept](#part-d-quality-inspector--rework-loop--reject--reopen--resubmit--accept)
   - [Part E: Project Administrator / Quality Inspector — Append-Only Audit Verification](#part-e-project-administrator--quality-inspector--append-only-audit-verification)
6. [Alternative Scenarios & Troubleshooting Recovery](#6-alternative-scenarios--troubleshooting-recovery)
7. [Architecture & Core Concepts Explained (Speaker Notes)](#7-architecture--core-concepts-explained-speaker-notes)
8. [Final Pre-Demo Checklist](#8-final-pre-demo-checklist)

---

## 1. What InfraPulse Actually Does (Plain-English Big Picture)

Municipal road works often break because one utility contractor digs up a street right after another contractor finishes paving it, or crews schedule conflicting work in the same junction at the same time, or contractors claim road repairs are finished without verifiable photos.

InfraPulse prevents this using **four coordinated layers**:

1. **Spatial Boundaries (PostGIS Work Zones):** Administrators draw valid road corridors (`MultiPolygon` in SRID 4326) on an interactive Chennai-centered Leaflet map.
2. **3D Coordination & Sequencing Engine:** Supervisors book time windows (`Asia/Kolkata` IST in the UI, converted to UTC for storage) for activities (`ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`). PostgreSQL checks **Space × Time × Activity Compatibility** inside an advisory transaction lock and enforces **mandatory Task Dependencies** (`BLOCKED` until predecessors are `ACCEPTED`).
3. **Private Photographic Evidence & Human QA Sign-Off:** Assigned Field Engineers upload JPEG/PNG photos to private SeaweedFS S3 object storage (validated by magic bytes, EXIF-stripped, and hashed with SHA-256). A separate **Quality Inspector** reviews those photos alongside an explicit non-binding AI advisory placeholder and signs `REWORK_REQUIRED` or `ACCEPTED`.
4. **Immutable Audit Trail:** Every significant action inserts a row into `audit_events` guarded by both least-privilege database roles and PostgreSQL `ENABLE ALWAYS` triggers blocking `UPDATE`, `DELETE`, and `TRUNCATE`.

---

## 2. Prerequisites & Application Startup (Windows PowerShell)

### Required Tools
- **Windows 11** with **PowerShell**
- **Docker Desktop** running (`docker compose` v2+)
- **Python 3.13** (`backend/.venv` installed from `backend/requirements-dev.txt`)
- **Node.js 24+** (`frontend/node_modules` installed)
- **Three sample JPEG or PNG images** on your laptop (e.g., `before.jpg`, `surface.jpg`, `wide.jpg`, each `< 10 MB`) for the Field Engineer upload step.

### Step 2.1 — Configure `.env` (One-Time Setup)

> **Security rule:** `.env` is Git-ignored and holds your real local secrets. Never share or commit it; only copy from `.env.example`.

From the repository root (`InfraPulse\`):

```powershell
# Only if you do not already have a .env file:
Copy-Item .env.example .env
```

Open `.env` in your editor and make sure:
1. Database, `JWT_SECRET_KEY` (32+ chars), and SeaweedFS secrets are replaced from placeholder text.
2. Timezone and Chennai map defaults are present (these are the defaults in `.env.example`):
   ```ini
   APP_ENV=development
   APP_TIMEZONE=Asia/Kolkata
   VITE_APP_TIMEZONE=Asia/Kolkata
   VITE_MAP_DEFAULT_LAT=13.0827
   VITE_MAP_DEFAULT_LNG=80.2707
   VITE_MAP_DEFAULT_ZOOM=12
   ```
3. To enable the development demo seeder, set strong 12–128 character demo passwords in `.env`:
   ```ini
   DEMO_SEED_ENABLED=true
   DEMO_ADMIN_PASSWORD=YourStrongDemoAdminPassword!2026
   DEMO_SUPERVISOR_PASSWORD=YourStrongDemoSupervisorPassword!2026
   DEMO_ENGINEER_PASSWORD=YourStrongDemoEngineerPassword!2026
   DEMO_INSPECTOR_PASSWORD=YourStrongDemoInspectorPassword!2026
   ```

### Step 2.2 — Start Containers, Provision DB Roles, Migrate & Initialize Storage

Run these commands from the repository root in **Windows PowerShell**:

```powershell
# 1. Start PostgreSQL (PostGIS 17-3.5) and SeaweedFS first
docker compose up -d db seaweedfs

# 2. Provision separated DB roles idempotently (infrapulse_owner, infrapulse_migrator, infrapulse_runtime)
$env:PYTHONPATH = "backend"
backend\.venv\Scripts\python.exe backend\scripts\provision_db_roles.py

# 3. Run Alembic migrations (creates the 18 tables, audit triggers, 4 roles, 3 activities, 3 restoration evidence reqs)
backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini current

# 4. Build and start the Backend API (:8000) and Frontend Vite app (:5173)
docker compose up -d --build backend frontend
docker compose ps

# 5. Create/verify the private SeaweedFS S3 bucket ("infrapulse-evidence")
Push-Location backend
.\.venv\Scripts\python.exe -m app.cli init-storage
Pop-Location
```

### Step 2.3 — Run Health Checks

Verify in your browser or PowerShell before opening the app:
- **Frontend UI:** Open `http://localhost:5173/login`
- **Backend Health:** Open `http://localhost:8000/api/v1/health` → expected JSON shows `"status": "ok"`, `"vision_enabled": false`
- **Swagger API Docs (optional inspection):** `http://localhost:8000/api/v1/docs`

> **Host-Dev Alternative:** If you prefer hot-reloading Python/Vite outside containers for backend+frontend, keep only `db` and `seaweedfs` in Docker (`docker compose stop backend frontend`), run `backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --port 8000` in one PowerShell tab, and `Set-Location frontend; npm run dev` in another. Never run both Docker `backend`/`frontend` and host `uvicorn`/`npm run dev` on ports `8000`/`5173` at the same time.

---

## 3. Demo Accounts, Environment Setup & Current Scope Boundaries

### Step 3.1 — Preview and Seed Demo Data (`seed-demo`)

InfraPulse intentionally disables public self-signup (`Sign up` / `Register` does not exist). Instead, use the guarded development seeder:

```powershell
# Step A: Dry-run preview (makes ZERO database changes)
Push-Location backend
.\.venv\Scripts\python.exe -m app.cli seed-demo --dry-run

# Step B: Apply demo seed idempotently (includes 5th platformadmin account when DEMO_PLATFORM_ADMIN_PASSWORD is set)
.\.venv\Scripts\python.exe -m app.cli seed-demo

# Step C (optional standalone): Provision or verify only the local dev PLATFORM_ADMINISTRATOR demo account
.\.venv\Scripts\python.exe -m app.cli seed-demo-platform-admin
Pop-Location
```

**Expected Result:** Prints `=== InfraPulse Development Demo Seed [APPLIED] ===` along with the created/reused IDs for the project, contractors, 4 project-role accounts (plus the 5th `platformadmin@infrapulse.example.com` account when `DEMO_PLATFORM_ADMIN_PASSWORD` is configured), 6 compatibility rules, 2 work zones, 3 work packages, and 1 dependency edge (`WP1 -> WP3`), without printing any passwords.

> **Local Demo Restriction:** All demo accounts — including `platformadmin@infrapulse.example.com` (local demo password `123456789012345`) — are strictly restricted to local development (`APP_ENV=development` and `DEMO_SEED_ENABLED=true`). They are never provisioned automatically in staging or production, and they leave existing installation administrators untouched without bypassing the one-time `bootstrap-platform-admin` lock.

### What `seed-demo` Creates for You

| Entity | Exact Seeded Values | Notes |
|---|---|---|
| **Project** | `Metro Corridor Phase 1 (Demo)` | Status `ACTIVE` |
| **Contractors** | `Alpha Civil Works`, `Beta Utility Networks` | Both `ACTIVE` and linked to the project |
| **Account 1** | `admin@infrapulse.example.com` | `PROJECT_ADMINISTRATOR` (Project-wide, no contractor) |
| **Account 2** | `supervisor@infrapulse.example.com` | `CONTRACTOR_SUPERVISOR` (Bound to `Alpha Civil Works`) |
| **Account 3** | `engineer@infrapulse.example.com` | `FIELD_ENGINEER` (Bound to `Alpha Civil Works`) |
| **Account 4** | `inspector@infrapulse.example.com` | `QUALITY_INSPECTOR` (Project-wide, no contractor) |
| **Account 5** | `platformadmin@infrapulse.example.com` (password: `123456789012345`) | `PLATFORM_ADMINISTRATOR` (Installation-wide; signs in at `http://localhost:5173/login`, accesses `http://localhost:5173/platform-admin`; provisioned via `seed-demo` with `DEMO_PLATFORM_ADMIN_PASSWORD` or `seed-demo-platform-admin`, development-only) |
| **Activity Rules** | Same-activity pairs = `COMPATIBLE` (`3` rules); Different-activity pairs (`ROAD_CUTTING`, `UNDERGROUND_CABLE_INSTALLATION`, `ROAD_RESTORATION`) = `INCOMPATIBLE` (`3` rules) | Enforced symmetrically (`A ↔ B`) |
| **Work Zones** | `Zone A — North Arterial Corridor`, `Zone B — East Junction Utility Bay` | Both `ACTIVE`, Chennai polygons near `13.0600, 80.2400–80.2500` |
| **WP1** | `Trench Excavation — North Corridor` | `ROAD_CUTTING` · `Zone A` · `Alpha Civil Works` · Assigned to `Demo Field Engineer` · `READY_TO_START` · Tomorrow `09:00–17:00 IST` |
| **WP2** | `Surface Reinstatement — East Junction` | `ROAD_RESTORATION` · `Zone B` · `Alpha Civil Works` · Assigned to `Demo Field Engineer` · `READY_TO_START` · Tomorrow `09:00–17:00 IST` · **Has 3 seeded evidence photo requirements** |
| **WP3** | `Fiber Conduit Installation — North Corridor` | `UNDERGROUND_CABLE_INSTALLATION` · `Zone A` · `Beta Utility Networks` · Unassigned · `BLOCKED` · Day after tomorrow `09:00–17:00 IST` |
| **Dependency** | `WP1 -> WP3` (`MANDATORY`) | `WP3` stays `BLOCKED` until `WP1` becomes `ACCEPTED` |

### Important Implemented Scope Boundaries (Read Before Demonstrating!)

1. **Creating New Users & New Projects is CLI-only:**
   - The UI manages contractors, memberships, zones, work packages, dependencies, evidence, and inspections inside existing projects.
   - Creating a brand-new user uses `.\.venv\Scripts\python.exe -m app.cli create-user`.
   - Creating a brand-new project uses `.\.venv\Scripts\python.exe -m app.cli create-project --name "<Name>" --admin-email <existing-admin-email>`.
2. **Activity Compatibility Matrix is Seeded/API-managed:**
   - There is no UI screen to add/edit `activity_compatibility` pairs (`PUT /api/v1/projects/{project_id}/activity-compatibility/{a}/{b}`). The 6 standard rules are pre-seeded by `seed-demo`.
3. **Field Engineer Assignment on Work Packages:**
   - The `Submit Work Request` UI form (`WorkRequestFormPanel`) intentionally creates a work package (`POST /api/v1/projects/{project_id}/work-packages`) without an `assigned_engineer_id` picker.
   - Backend execution (`WorkExecutionService`) strictly enforces `require_engineer_assignment=True` (`wp.assigned_engineer_id == current_user.id`).
   - **Demo Impact:** Use **newly created work packages** in Part B to demonstrate **3D conflicts**, **reservations**, and **dependency blocking**, and use seeded **`WP2: Surface Reinstatement — East Junction`** (pre-assigned to `engineer@infrapulse.example.com`) for **Part C & Part D (Execution → Photo Upload → Inspection → Rework → Resubmit → Accept)**.
4. **Evidence Requirements Checklist Coverage:**
   - Initial Alembic migration seeds `evidence_requirements` (`BEFORE_RESTORATION`, `COMPLETED_SURFACE`, `FINAL_WIDE_VIEW`) **only for `ROAD_RESTORATION`**.
   - `ROAD_CUTTING` (`WP1`) has **no** configured checklist rows, so if transitioned to `EVIDENCE_PENDING`, the UI displays `CHECKLIST_NOT_CONFIGURED` and keeps `Submit for Inspection` disabled (this is an intentional fail-closed guard!).
5. **AI Pothole Screening Status:**
   - `VISION_ENABLED` defaults to `false` in `.env.example` and `backend/app/core/config.py`, and `backend/app/vision/` currently contains only `__init__.py` (YOLOX-S ONNX inference integration is deferred).
   - On `HumanInspectionPanel`, the UI renders `<ScreeningAdvisory />`: **`AI ADVISORY — NON-BINDING`** — *"Screening unavailable. Automated pothole screening is not available in this version. No AI result has been produced here."*
6. **Multi-Role Session Behaviour:**
   - JWT tokens are kept **strictly in React memory** (never in `localStorage` or `sessionStorage`).
   - Opening **4 separate browser tabs** (one per role account) lets you switch between roles instantly during a live demo without logging out each time! *(Tip: do not hard-refresh F5 a tab or you will clear its in-memory JWT and return to `/login`.)*

---

## 4. Role-by-Role Capability Overview (RBAC Cheat Sheet)

Auth is stored in PostgreSQL (`user_project_roles`), **never** inside JWT role claims, and checked on every endpoint:

| Capability | `PROJECT_ADMINISTRATOR` | `CONTRACTOR_SUPERVISOR` | `FIELD_ENGINEER` | `QUALITY_INSPECTOR` |
|---|---|---|---|---|
| **Scope** | Entire Project | Bound Contractor Only (`Alpha Civil Works`) | Bound Contractor + Assigned Work Packages Only | Entire Project |
| Edit/Archive Project | Yes | Read-only | Read-only | Read-only |
| Attach/Create/Deactivate Contractors | Yes | Read-only | Read-only | Read-only |
| Assign/Edit/Deactivate Member Roles | Yes | No (`403`) | No (`403`) | No (`403`) |
| Draw/Edit/Activate/Suspend/Archive Work Zones | Yes | Read-only | Read-only | Read-only |
| Check Availability & Create Work Requests/Packages | Yes (`work_package:manage`) | Yes (for own contractor) | No | No |
| Cancel `CONFIRMED` Reservation | Yes (any) | Yes (own contractor) | No | No |
| Add / Remove Task Dependencies | Yes | No | No | No |
| Start Work / Mark Work Completed / Upload Photos / Reopen Rework | **No** (strictly `FIELD_ENGINEER`) | **No** | Yes (if assigned to package) | **No** |
| View Submitted Photos & Record `ACCEPTED` / `REWORK_REQUIRED` | Read-only (no decision button) | Read-only | Read-only | **Yes (Exclusive)** |
| View `AUDIT HISTORY — APPEND ONLY` | Yes | **No (`403`)** | **No (`403`)** | Yes |

---

## 5. Sequential End-to-End Live Demonstration Walkthrough

**Preparation:** Open 4 normal browser tabs at `http://localhost:5173/login`:
- **Tab 1:** `admin@infrapulse.example.com`
- **Tab 2:** `supervisor@infrapulse.example.com`
- **Tab 3:** `engineer@infrapulse.example.com`
- **Tab 4:** `inspector@infrapulse.example.com`

---

### Part A: Project Administrator — Infrastructure, Contractors, Members & Zones

#### Step A1 — Sign In, Verify Operator Profile & See the Chennai Map Canvas
- **Who:** `PROJECT_ADMINISTRATOR` (`admin@infrapulse.example.com`) in **Tab 1**.
- **Where:** `http://localhost:5173/login` → after login, you land on `/` (`MAP` icon in left rail).
- **Action:**
  1. Enter `admin@infrapulse.example.com` and your `DEMO_ADMIN_PASSWORD` from `.env`, then click **Sign in**.
  2. Look at the live **Work-Zone Coordination Canvas** centered over **Chennai, Tamil Nadu, India** (`13.0827, 80.2707 · Asia/Kolkata (IST)`), automatically displaying `Zone A — North Arterial Corridor` and `Zone B — East Junction Utility Bay` in Survey Blue (`ACTIVE`).
  3. Click **Demo Project Administrator** (top-right utility bar) or **ACC** in the left rail to inspect `/profile`, then click **PRJ** (`Projects`) → click **Metro Corridor Phase 1 (Demo)**.
- **Expected Result:**
  - `/profile` shows account UUID, email, status `ACTIVE`, `Created (IST)`, profile display-name update form, and change-password form.
  - Project Detail (`/projects/:projectId`) shows `ACTIVE`, `Your Project Role: PROJECT_ADMINISTRATOR`, and navigation buttons: `All projects`, `Coordination workspace`, `Work zones map`, `Contractor roster`, `Manage memberships`, `Audit trail`.
- **Why:** Proves fail-closed auth, in-memory token isolation, Chennai map defaults, and role-gated project navigation.
- **Behind the Scenes:** `POST /api/v1/auth/login` verifies Argon2id password hash; `GET /api/v1/projects` and `GET /api/v1/projects/{id}/work-zones` query PostgreSQL + PostGIS (`ST_AsGeoJSON`), and frontend formats timestamps to `Asia/Kolkata`.

#### Step A2 — Create & Link a Contractor + Inspect Membership RBAC
*(Optional live admin setup — builds a 3rd contractor and verifies membership constraints without disturbing demo accounts.)*
- **Who:** `PROJECT_ADMINISTRATOR` in **Tab 1**.
- **Where:** Project Detail → click **Contractor roster** (`/projects/:projectId/contractors`).
- **Action:**
  1. Inspect the roster showing `Alpha Civil Works` and `Beta Utility Networks` (`ACTIVE`).
  2. Under **Create & Associate New Contractor**:
     - **Organisation name:** `Southern Fiber & Drainage Ltd`
     - **Contact person:** `Karthik Raman`
     - **Contact email:** `karthik@southernfiber.example`
     - **Contact phone:** `+91-44-28150000`
     - Click **Create & associate contractor**.
  3. Click **All projects** / **Metro Corridor Phase 1 (Demo)** → **Manage memberships** (`/projects/:projectId/members`).
  4. Observe all 4 members in the roster. Under **Assign Membership**, select `Project role = QUALITY_INSPECTOR` (notice the **Contractor organisation** dropdown stays hidden) and then switch it to `CONTRACTOR_SUPERVISOR` (notice **Contractor organisation** becomes required). Leave existing roles unchanged or assign only if you created an extra CLI user.
- **Expected Result:** `Southern Fiber & Drainage Ltd` appears immediately in the contractor roster (`ACTIVE`) and becomes selectable in `Assign Membership`.
- **Why:** Demonstrates global contractor canonicalization (`contractors`) + per-project link (`project_contractors`) and how RBAC strictly enforces contractor binding for field/supervisor roles while forbidding it for admin/inspector roles.
- **Behind the Scenes:** `POST /api/v1/projects/{project_id}/contractors/create-and-associate` acquires `LOCK_NAMESPACE_CONTRACTOR` advisory lock, prevents duplicate names, links the contractor, and writes an `AuditEvent`.

#### Step A3 — Draw a New Draft Work Zone & Activate It on the Map
- **Who:** `PROJECT_ADMINISTRATOR` in **Tab 1**.
- **Where:** Project Detail → click **Work zones map** (`/projects/:projectId/work-zones`).
- **Action:**
  1. Click **Draw new draft zone** (top-right header).
  2. Click **3 or more points** on the Chennai map (avoid overlapping `Zone B`, or place it adjacent to `Zone A` around Guindy / Anna Salai / Adyar) and **double-click** the last point to close the polygon. *(Accessibility alternative: expand **Keyboard / GeoJSON polygon input fallback** and paste a valid WGS84 polygon.)*
  3. Enter **Work-zone name:** `Zone C — Anna Salai South Spur` and click **Save draft zone**.
  4. Verify the new zone renders with a **dashed graphite border (`DRAFT`)**.
  5. With `Zone C` selected in the right inspector, click **Activate zone** → in the native confirmation dialog (`Confirm Work Zone Activation`), click **Confirm Activate**. *(Optionally show **Edit draft boundary** before activating; notice once `ACTIVE`, geometry becomes immutable and **Edit draft boundary** disappears!)*
- **Expected Result:** Zone transitions from `DRAFT` (dashed grey) to `ACTIVE` (solid Survey Blue `#315A73`), and the inspector states: *"Active work-zone geometry is immutable."*
- **Why:** Prevents active work zones from shifting underneath booked contractor reservations.
- **Behind the Scenes:** `POST /api/v1/projects/{project_id}/work-zones` validates the polygon in PostGIS (`ST_IsValid`, non-empty, non-zero area, SRID `4326`), normalizes `Polygon` → `MultiPolygon`, and stores it with a `GiST` spatial index. `PATCH .../status` transitions `DRAFT -> ACTIVE` and records `WORK_ZONE_STATUS_CHANGED` in `audit_events`.

---

### Part B: Contractor Supervisor — Availability Preview, 3D Conflict Check & Dependency Blocking

#### Step B1 — Preview Availability & Trigger a Real 3D Spatial/Temporal/Activity Conflict (`BLOCKED`)
- **Who:** `CONTRACTOR_SUPERVISOR` (`supervisor@infrapulse.example.com`) in **Tab 2**.
- **Where:** Log in → **PRJ** → **Metro Corridor Phase 1 (Demo)** → **Coordination workspace** (`/projects/:projectId/coordination`).
- **Action:**
  1. Confirm on the right workbench (**01 Plan / Submit Work Request**) that `Zone A — North Arterial Corridor` and `Zone B — East Junction Utility Bay` (and `Zone C`) appear in **Active work zone** (`DRAFT` zones never appear!).
  2. Intentionally create a **conflicting request** against seeded **`WP1` (`Trench Excavation — North Corridor`, `ROAD_CUTTING`, `Zone A`, tomorrow `09:00–17:00 IST`)**:
     - **Work-package title:** `WP-CHN-RESTORE-CONFLICT`
     - **Description:** `Intentional overlap test against active ROAD_CUTTING trenching`
     - **Active work zone:** `Zone A — North Arterial Corridor`
     - **Active activity:** `ROAD_RESTORATION — Road Restoration`
     - **Planned start (IST — Asia/Kolkata → UTC):** Tomorrow's date at `10:00` (e.g., `2026-12-07T10:00`)
     - **Planned end (IST — Asia/Kolkata → UTC):** Tomorrow's date at `14:00` (e.g., `2026-12-07T14:00`)
  3. Notice the dual preview box below the inputs showing `IST (Asia/Kolkata)` and `UTC API Payload` (`-05:30` shifted accurately).
  4. Click **Check availability** (advisory preview — does NOT persist anything).
  5. Observe the **RESERVATION CONFLICT** card showing `NONE (BLOCKED)` and all **3 independent dimensions**:
     - `1. Spatial Intersection` (`Zone A` intersects `Zone A`)
     - `2. Time-Window Overlap (IST)` (`Existing: ... 09:00:00 IST – 17:00:00 IST`)
     - `3. Activity Compatibility` (`Pair: ROAD_RESTORATION ↔ ROAD_CUTTING · Rule: INCOMPATIBLE`)
  6. Click **Focus Work Zone on Map** on the conflict card to watch the map pan/highlight `Zone A` in Hazard Crimson dotted border.
  7. Now click **Create work package** anyway to prove **authoritative backend persistence**: the system creates the work package in `BLOCKED` status with **zero reservation** and surfaces the same **RESERVATION CONFLICT** card!
- **Expected Result:** Table **01 Work register** shows `WP-CHN-RESTORE-CONFLICT` with badge `[HALT] BLOCKED`; the **Reservations** tab confirms no `CONFIRMED` reservation was granted for it.
- **Why:** Shows both client-friendly non-persistent conflict checking AND authoritative server-side concurrency validation (even if a supervisor skips preview or races another team).
- **Behind the Scenes:** `POST .../reservations/check` and `POST .../work-packages` acquire PostgreSQL project-scoped advisory lock (`pg_advisory_xact_lock`, namespace `2001`), evaluate `ST_Intersects(existing_geom, requested_geom)` AND `existing_start < requested_end AND requested_start < existing_end` AND `activity_compatibility.rule = 'INCOMPATIBLE'`.

#### Step B2 — Create a Conflict-Free Reservation (`CLEAR` → `READY_TO_START`)
- **Who:** `CONTRACTOR_SUPERVISOR` in **Tab 2**.
- **Where:** Same **Submit Work Request** panel on `/projects/:projectId/coordination`.
- **Action:**
  1. Enter a **non-overlapping window** (or use `Zone C — Anna Salai South Spur` / `Zone B` two days from now):
     - **Work-package title:** `WP-CHN-CABLE-CLEAR`
     - **Active work zone:** `Zone C — Anna Salai South Spur` (or `Zone A` on day `+3`)
     - **Active activity:** `UNDERGROUND_CABLE_INSTALLATION — Underground Cable Installation`
     - **Planned start:** `3 days from today` at `09:00`
     - **Planned end:** `3 days from today` at `13:00`
  2. Click **Check availability** → confirms **`CLEAR`** result banner (`Available for reservation`).
  3. Click **Create work package**.
- **Expected Result:** Package `WP-CHN-CABLE-CLEAR` is created as `[READY] READY_TO_START` alongside a `CONFIRMED` reservation in the **Reservations** tab.
- **Why:** Demonstrates happy-path 3D scheduling when any of the 3 conflict dimensions does not collide.
- **Behind the Scenes:** Under `pg_advisory_xact_lock`, no conflicts exist and there are no mandatory unaccepted predecessors, so `WorkPackage.status = READY_TO_START` and `Reservation.status = CONFIRMED` are committed atomically with audit logs.

#### Step B3 — Demonstrate Mandatory Task Dependencies & Readiness Blocking (in Tab 1 Admin)
- **Who:** Switch to `PROJECT_ADMINISTRATOR` in **Tab 1** (note: only `PROJECT_ADMINISTRATOR` holds dependency management buttons — `CONTRACTOR_SUPERVISOR` sees them read-only!).
- **Where:** Tab 1 → `/projects/:projectId/coordination`.
- **Action:**
  1. In the **Work Packages & Reservations** table, click **Inspect** on **`Fiber Conduit Installation — North Corridor` (`WP3`)**.
  2. Scroll/jump to **02 Readiness (`Task Dependencies & Readiness`)** on the right workbench.
  3. Point out to your audience: `WP3` is `[HALT] BLOCKED` because `Prerequisites: 0/1 accepted (1 blocking)` — mandatory predecessor **`Trench Excavation — North Corridor` (`READY_TO_START`)** is not `ACCEPTED`. Click **View Impact Graph** to display the dependency chain.
  4. **Recommended live-unblock setup for Part D:** Select `WP-CHN-CABLE-CLEAR` (created in Step B2) in the table → under **Add Prerequisite Work Package**, select **`Surface Reinstatement — East Junction` (`WP2`)**, keep **Mandatory acceptance gate before READY_TO_START** checked, and click **Add prerequisite**.
  5. **Expected Result:** `WP-CHN-CABLE-CLEAR` immediately transitions from `READY_TO_START` → **`[HALT] BLOCKED`**, waiting for `WP2` to be inspected and `ACCEPTED` in Part D! *(Tip: try adding `WP-CHN-CABLE-CLEAR` back as a prerequisite of `WP2` to demonstrate backend **cycle detection** rejecting circular dependencies cleanly!)*
- **Why:** Separates spatial/time reservations from engineering sequence gates: you can reserve a slot ahead of time, yet field work cannot start until mandatory predecessors pass Quality Inspection.
- **Behind the Scenes:** `POST /api/v1/projects/{project_id}/work-packages/{successor_id}/dependencies` runs BFS cycle detection under `LOCK_NAMESPACE_DEPENDENCY`, inserts `task_dependencies`, and recomputes `WorkPackage` readiness (`READY_TO_START` ↔ `BLOCKED`).

---

### Part C: Field Engineer — Field Execution & Private S3 Evidence Upload

#### Step C1 — Verify Blocking Enforcement & Start Assigned Work Package `WP2`
- **Who:** `FIELD_ENGINEER` (`engineer@infrapulse.example.com`) in **Tab 3**.
- **Where:** Log in → **PRJ** → **Metro Corridor Phase 1 (Demo)** → **Coordination workspace**.
- **Action:**
  1. Notice how **Submit Work Request**, **Cancel reservation**, and **Add prerequisite** controls are hidden from `FIELD_ENGINEER`. Notice also `WP3` (unassigned / `Beta Utility Networks`) is either outside Alpha scope or has no `Start Work` button.
  2. Click **Start Work** on **`Surface Reinstatement — East Junction` (`WP2`)** (`[READY] READY_TO_START`, `ROAD_RESTORATION`, assigned to `Demo Field Engineer`).
  3. Wait for transition confirmation: status becomes **`[ACTIVE] IN_PROGRESS`**, and the action button changes to **Mark Work Completed**.
  4. Click **Mark Work Completed**.
- **Expected Result:** `WP2` transitions `IN_PROGRESS` → **`[ACTIVE] EVIDENCE_PENDING`**, unlocking upload controls in **03 Evidence (`Completion Evidence & QA Hand-off`)** with `0 / 3 required items satisfied`.
- **Why:** Enforces the server-side execution state machine (`READY_TO_START -> IN_PROGRESS -> EVIDENCE_PENDING`); a field engineer cannot upload completion photos before completing physical work.
- **Behind the Scenes:** `POST .../work-packages/{id}/start` and `POST .../work-packages/{id}/submit-for-evidence` lock both namespaces (`2001 -> 2002`), verify `auth.role_code == FIELD_ENGINEER`, `contractor_id` match, `assigned_engineer_id == auth.user_id`, re-check dependency readiness, update status, and append audit rows.

#### Step C2 — Upload All 3 Mandatory Completion Photographs (Submission Cycle #1)
- **Who:** `FIELD_ENGINEER` in **Tab 3**.
- **Where:** Panel **03 Evidence (`Completion Evidence & QA Hand-off`)** with `WP2` selected.
- **Action:**
  1. Review the 3 required checklist rows for `ROAD_RESTORATION`:
     - `1. BEFORE_RESTORATION` — *Before-restoration work-area photo* (`MANDATORY`)
     - `2. COMPLETED_SURFACE` — *Completed road-surface photo* (`MANDATORY`)
     - `3. FINAL_WIDE_VIEW` — *Wide-angle final work-area photo* (`MANDATORY`)
  2. For each of the 3 rows: click **Choose File**, select a valid `.jpg` or `.png` photo (`< 10 MB`), and click **Upload**.
  3. Watch each row show `SATISFIED`, image dimensions (`width × height px`), byte size, IST upload timestamp, truncated `SHA-256`, and a **View photo** button.
  4. Click **View photo** on one item to prove the photo streams cleanly through the authenticated backend endpoint (never a public SeaweedFS URL!), then close the modal.
  5. Notice **Submit for Inspection** stays disabled until **all 3** mandatory items are uploaded; once all 3 are satisfied, click **Submit for Inspection**.
- **Expected Result:** Notice banner displays: *"Submission #1 locked. Work package is now UNDER_INSPECTION and awaiting Quality Inspector review."* All upload inputs disappear and status becomes **`[ACTIVE] UNDER_INSPECTION`**.
- **Why:** Guarantees zero unverified/corrupted/spoofed files enter storage and locks the evidence snapshot before inspector review.
- **Behind the Scenes:** `POST .../evidence` reads raw bytes, checks file signature magic bytes (`JPEG` `\xff\xd8\xff` or `PNG`), decodes via Pillow (`<= 40 MP`), auto-orients and strips EXIF GPS/device metadata, computes SHA-256, uploads bytes via Boto3 to private SeaweedFS bucket `infrapulse-evidence` with a non-guessable UUID object key, and inserts `Evidence` inside PostgreSQL (compensating S3 delete if DB commit fails). Images are later served only via RBAC-checked `GET .../evidence/{id}/content`.

---

### Part D: Quality Inspector & Rework Loop — Reject → Reopen → Resubmit → Accept

#### Step D1 — Inspect Evidence, Inspect AI Advisory Boundary & Record `REWORK_REQUIRED`
- **Who:** `QUALITY_INSPECTOR` (`inspector@infrapulse.example.com`) in **Tab 4**.
- **Where:** Log in → **PRJ** → **Metro Corridor Phase 1 (Demo)** → **Coordination workspace** → click **Inspect** on `Surface Reinstatement — East Junction` (`WP2`).
- **Action:**
  1. Scroll down to the full-width **Human Inspection Panel** (`A. Original Evidence Canvas` on left, `B. AI Advisory + Human Inspection Decision` on right).
  2. Use the numbered evidence switcher buttons (`1. BEFORE_RESTORATION`, `2. COMPLETED_SURFACE`, `3. FINAL_WIDE_VIEW`) to inspect every Cycle #1 photo alongside its uploader, IST timestamp, and full SHA-256 hash.
  3. Point out the **`AI ADVISORY — NON-BINDING`** notice (`Screening unavailable...`) physically separated by a solid dark graphite border above **`HUMAN INSPECTION DECISION`** (`QUALITY_INSPECTOR AUTHORITY`).
  4. Under **Select Authoritative Outcome**, select **`REWORK_REQUIRED — Reject & Flag Defects`**.
  5. In **Rework Reason / Defect Findings (Required)**, enter two lines:
     ```text
     Compaction seam uneven along south curb edge
     Retake COMPLETED_SURFACE photo in daylight showing full lane width
     ```
  6. Add optional **Inspection Remarks:** `Hold acceptance pending curb edge rework.`
  7. Click **Record inspection decision** → in **Confirm Quality Inspection Decision**, click **Confirm Rework Required** (button text confirms `REWORK_REQUIRED`).
- **Expected Result:**
  - `WP2` transitions `UNDER_INSPECTION` → **`[REWORK] REWORK_REQUIRED`** in Hazard Crimson (`#A8323A`).
  - Downstream `WP-CHN-CABLE-CLEAR` (from Step B3) remains **`BLOCKED`**.
- **Why:** Enforces human accountability and structured defect tracking rather than silent overwrites.
- **Behind the Scenes:** `POST .../inspection-decision` verifies `QUALITY_INSPECTOR` role, verifies `evidence_submissions` status, creates an immutable `human_decisions` row linked to the `evidence_submission`, marks submission `REJECTED`, updates `WorkPackage.status = REWORK_REQUIRED`, and appends `HUMAN_INSPECTION_REWORK_REQUIRED` to `audit_events`.

#### Step D2 — Field Engineer Reopens for Rework & Resubmits Fresh Evidence (Cycle #2)
- **Who:** `FIELD_ENGINEER` in **Tab 3**.
- **Where:** Click **Inspect** on `WP2` (refresh/re-select if needed) and view **03 Evidence**.
- **Action:**
  1. Read the Hazard Crimson **REWORK_REQUIRED · CORRECTIONS NEEDED** card displaying both defect bullet items and the inspector remarks from Step D1.
  2. Click **Reopen for Rework** → in the confirmation modal, check the acknowledgement checkbox (if prompted) and click **Confirm Reopen for Rework**.
  3. Observe the alert: **Rework Resubmission Cycle Active (Submission #2)** — *"Previous evidence from superseded submissions does not carry over; upload fresh photographs for every mandatory requirement below."* Checklist resets cleanly to **0% (0/3)**.
  4. Upload 3 fresh photographs for `BEFORE_RESTORATION`, `COMPLETED_SURFACE`, and `FINAL_WIDE_VIEW`.
  5. Click **Submit for Inspection**.
- **Expected Result:** Submission `#1` is preserved as `SUPERSEDED` (never deleted!), Submission `#2` becomes `SUBMITTED`, and `WP2` returns to **`UNDER_INSPECTION`**.
- **Why:** Prevents contractors from reusing stale photos after defects are flagged while preserving Cycle #1 evidence and decisions for forensic traceability.
- **Behind the Scenes:** `POST .../reopen-for-rework` marks prior unaccepted cycle `SUPERSEDED`, inserts a brand-new `EvidenceSubmission(submission_number=2, status='DRAFT')`, and transitions `WorkPackage` back to `EVIDENCE_PENDING`.

#### Step D3 — Quality Inspector Approves Cycle #2 (`ACCEPTED`) & Auto-Unblocks Downstream Work
- **Who:** `QUALITY_INSPECTOR` in **Tab 4**.
- **Where:** `Coordination workspace` → click **Inspect** on `WP2`.
- **Action:**
  1. Notice the **Submission History** pill selector showing both **Submission #1 (`SUPERSEDED`)** and **Submission #2 (`SUBMITTED`)** — switch briefly to `#1` to show historical evidence & decisions remain inspectable read-only, then click back to **Submission #2**.
  2. Review the new Cycle #2 photos.
  3. Select **`ACCEPTED — Approve Completed Work`**.
  4. Optional remarks: `Cycle #2 asphalt finish and curb compaction verified.`
  5. Click **Record inspection decision** → confirm in the dialog.
- **Expected Result:**
  - `WP2` transitions `UNDER_INSPECTION` → **`[SIGNED] ACCEPTED`**, rendered in **Approval Pine (`#276247`)** — the *only* place green/pine appears in the entire UI!
  - Check **Inspection Timeline (Read-Only)** at the bottom of the inspector ledger to see Cycles #1 and #2 chronologically.
  - Look back at **`WP-CHN-CABLE-CLEAR`** in the Work Packages table: it has **automatically unblocked** from `BLOCKED` → **`READY_TO_START`**!
- **Why:** Proves the end-to-end closed loop: quality sign-off is both human-accountable and automatically drives safe downstream construction scheduling.
- **Behind the Scenes:** `POST .../inspection-decision` (`ACCEPTED`) executes inside `LOCK_NAMESPACE_RESERVATION -> LOCK_NAMESPACE_DEPENDENCY`, inserts `human_decisions`, sets `WP2.status = ACCEPTED`, recalculates downstream readiness for every successor (`WP-CHN-CABLE-CLEAR`), updates it to `READY_TO_START`, and writes atomic `audit_events`.

---

### Part E: Project Administrator / Quality Inspector — Append-Only Audit Verification

#### Step E1 — Inspect Immutable Audit Trail & Verify RBAC Enforcement
- **Who:** `PROJECT_ADMINISTRATOR` (Tab 1) or `QUALITY_INSPECTOR` (Tab 4), followed by `FIELD_ENGINEER` (Tab 3).
- **Where:** Click **Audit trail** in the Coordination header (or navigate to `/projects/:projectId/audit`).
- **Action:**
  1. Point out the section heading: **`AUDIT HISTORY — APPEND ONLY`** with **zero edit or delete buttons**.
  2. Filter by **Work Package = `Surface Reinstatement — East Junction`** and verify the chronological ledger records every step you just performed (`WORK_PACKAGE_STARTED`, `WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE`, `EVIDENCE_UPLOADED`, `WORK_PACKAGE_SUBMITTED_FOR_INSPECTION`, `HUMAN_INSPECTION_REWORK_REQUIRED`, `WORK_PACKAGE_REOPENED_FOR_REWORK`, `HUMAN_INSPECTION_ACCEPTED`, downstream readiness transition), each with **IST timestamp**, actor name, role code, entity ID, and correlation `request_id`.
  3. Test **Start Date (IST)** = today's date: explain that choosing a calendar day in IST queries `[day 00:00:00 IST → day 23:59:59.999 IST]` converted to exact UTC bounds (`prev day 18:30:00Z .. day 18:29:59.999Z`), then click **Reset**.
  4. Now test security: switch to **Tab 3 (`FIELD_ENGINEER`)** and manually change the browser URL to `/projects/<PROJECT_ID>/audit`.
- **Expected Result:** `FIELD_ENGINEER` sees **`Audit Trail Restricted (403)`** — proving access control is enforced by PostgreSQL/FastAPI on the backend, not merely by hiding navigation links.
- **Why:** Demonstrates accountability, midnight-safe timezone querying, secret sanitization (`object_key` is never exposed in audit JSON), and strict RBAC.
- **Behind the Scenes:** `GET /api/v1/projects/{project_id}/audit-events` requires `Permission.AUDIT_READ` (`PROJECT_ADMINISTRATOR` or `QUALITY_INSPECTOR`), paginates deterministically `(occurred_at DESC, id DESC)`, sanitizes JSON details via `audit_sanitizer.py`, and queries `audit_events`, where triggers `trg_audit_events_immutable` and `trg_audit_events_no_truncate` + `infrapulse_runtime` grants (`SELECT, INSERT` only) block mutation even at SQL level.

---

## 6. Alternative Scenarios & Troubleshooting Recovery

### Alternative Scenarios Ready to Demo Anytime

| Scenario | How to Trigger | Expected Result & Lesson |
|---|---|---|
| **Reservation Cancellation (`CONFIRMED -> CANCELLED`)** | As `CONTRACTOR_SUPERVISOR` (Tab 2), open **Reservations** tab in **01 Work register**, click **Cancel reservation** on `WP-CHN-CABLE-CLEAR` (only works while package is not `IN_PROGRESS`/`EVIDENCE_PENDING`/`UNDER_INSPECTION`/`ACCEPTED`), enter a reason, click **Confirm cancel**. | Frees the spatial-time slot (`CANCELLED`) and cancels the work package while keeping history in `audit_events`. Afterward, overlapping requests on that same slot become `CLEAR`! |
| **Missing Compatibility Rule Fails Closed** | Via Swagger (`http://localhost:8000/api/v1/docs`) as Admin, `DELETE /api/v1/projects/{id}/activity-compatibility/{a}/{b}` for a pair, then preview an overlapping work request in UI. | Conflict card fails closed with `ACTIVITY_RULE_UNCONFIGURED` (`compatibility_rule: null`), refusing to guess compatibility. Re-restore rule via `PUT` or `seed-demo`. |
| **Unconfigured Checklist (`CHECKLIST_NOT_CONFIGURED`)** | As `FIELD_ENGINEER` (Tab 3), click **Start Work** then **Mark Work Completed** on **`WP1: Trench Excavation — North Corridor`** (`ROAD_CUTTING`). | Transitions to `EVIDENCE_PENDING`, shows `CHECKLIST_NOT_CONFIGURED` cleanly, and disables `Submit for Inspection` because `ROAD_CUTTING` has no seeded `evidence_requirements`. |
| **Invalid File / Spoofed Extension** | Rename a `.txt` file to `fake.jpg` and upload in `WP2`. | Backend magic-byte validator (`image_processor.py`) rejects it (`HTTP 422`) without writing to SeaweedFS or PostgreSQL. |
| **Dependency Cycle Rejection** | As Admin (Tab 1), try making `WP3` a prerequisite of `WP1` (when `WP1 -> WP3` already exists). | Backend BFS detector rejects it with `HTTP 422` (`CYCLIC_DEPENDENCY`), preserving a valid DAG. |

### Common Mistakes & Recovery Commands

| Symptom | Root Cause | Fix |
|---|---|---|
| Pressing **F5 / Refresh** in a browser tab sends you to `/login` | JWT is stored strictly in **React memory** (`AuthContext`), not `localStorage`, to prevent XSS token theft. | Re-enter that tab's role email and password from `.env` at `/login`. |
| `seed-demo` fails with `APP_ENV` or `DEMO_SEED_ENABLED` error | Security guard refuses seeding outside `APP_ENV=development` or when `DEMO_SEED_ENABLED=false`. | Set `APP_ENV=development`, `DEMO_SEED_ENABLED=true`, and 12+ char `DEMO_*_PASSWORD`s in `.env`. |
| Photo upload returns `StorageBucketMissingError` or `503` | `infrapulse-evidence` bucket was not initialized or `seaweedfs` container is stopped. | Run `docker compose up -d seaweedfs` then `Push-Location backend; .\.venv\Scripts\python.exe -m app.cli init-storage; Pop-Location`. |
| Database role permission denied during migration or API call | Roles not provisioned or `alembic` run with runtime credentials instead of `MIGRATOR_DB_*`. | Run `provision_db_roles.py` and `backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head`. |
| Changes made in code don't show on `localhost:5173` | Docker `frontend`/`backend` containers copy code at build time instead of bind-mounting. | Rebuild running containers: `docker compose up -d --build backend frontend`. |

---

## 7. Architecture & Core Concepts Explained (Speaker Notes)

Use these concise definitions when presenting InfraPulse technically:

- **What is a Work Zone?**
  A geospatial road/corridor polygon (`work_zones` table) persisted as PostGIS `MultiPolygon` in WGS84 (`SRID 4326`) with a `GiST` spatial index. Its lifecycle (`DRAFT -> ACTIVE -> SUSPENDED -> ARCHIVED`) locks geometry once `ACTIVE` so booked reservations can't have boundaries shifted underneath them.
- **What is a Work Package?**
  A scheduled construction job (`work_packages` table) owned by a project contractor for a specific `work_zone_id`, `activity_type_id`, and `[planned_start_at, planned_end_at)` time window, optionally assigned to a `FIELD_ENGINEER`.
- **What is a Reservation & Why Do Conflicts Occur?**
  A `Reservation` (`CONFIRMED` / `CANCELLED`) reserves space-time for an eligible work package. Conflicts occur **if and only if all 3 predicates hold simultaneously**:
  1. `ST_Intersects(existing_geom, requested_geom)` (even touching boundaries count),
  2. Half-open UTC interval overlap (`existing_start < requested_end AND requested_start < existing_end`), and
  3. `activity_compatibility.rule = 'INCOMPATIBLE'` (or missing rule → fail closed as `ACTIVITY_RULE_UNCONFIGURED`).
  Concurrency is protected by transaction-scoped PostgreSQL advisory locks (`pg_advisory_xact_lock`).
- **What is a Task Dependency?**
  A directed edge (`task_dependencies`) in a cycle-checked DAG. Successor packages can be planned (`BLOCKED`) in advance, but cannot become `READY_TO_START` or `IN_PROGRESS` until every `is_mandatory=True` predecessor reaches `ACCEPTED`.
- **What is RBAC (Project-Scoped Role-Based Access Control)?**
  Access checks query `user_project_roles` in PostgreSQL on every API call (`AuthorizationService` + `permissions.py`). Cross-project unauthorized probes return `404` (concealment), unauthorized same-project actions return `403`, and contractor roles are strictly scoped to their `contractor_id`.
- **What is Evidence Verification?**
  Uploads never go straight to disk or public URLs. FastAPI validates real JPEG/PNG magic bytes, limits dimensions (`<= 40 MP`), strips EXIF telemetry (privacy + safety), computes **SHA-256**, stores bytes privately in SeaweedFS (`infrapulse-evidence`), and streams them back only to authorized users via authenticated endpoints.
- **Why Are AI Screening and Human Approval Strictly Separate?**
  Database tables (`ai_findings` vs. `human_decisions`), roles (only `QUALITY_INSPECTOR` holds `inspection:decide`), UI styling (`advisory-indigo` `AI ADVISORY — NON-BINDING` vs. `approval-pine` `HUMAN INSPECTION DECISION`), and failure semantics ensure an AI model (when enabled in Phase 3) can never approve work or display `"no defect detected"` on a failed/disabled run.
- **Why Is Audit History Append-Only?**
  `audit_events` captures an immutable compliance timeline (`occurred_at` UTC, actor, role, entity, `request_id`, sanitized JSON). Application ORM hooks, `infrapulse_runtime` minimal DB grants (`SELECT, INSERT` only), and unconditional PostgreSQL `ENABLE ALWAYS` triggers guarantee historical records cannot be altered or purged.

---

## 8. Final Pre-Demo Checklist

- [ ] Docker containers healthy: `docker compose ps` shows `db` (healthy), `seaweedfs` (healthy), `backend` (healthy), `frontend` (running).
- [ ] Alembic schema at head: `backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini check` reports no pending upgrades.
- [ ] Storage initialized: `init-storage` confirmed `infrapulse-evidence` bucket exists.
- [ ] Demo seeded: `seed-demo` applied cleanly (`Metro Corridor Phase 1 (Demo)` + 4 accounts + 2 Chennai zones + 3 work packages).
- [ ] 3 valid JPEG/PNG sample images (`< 10 MB` each) ready in an easy folder (e.g., `Pictures\demo-evidence\`) — plus optionally 1 `.txt` renamed `.jpg` if showing negative validation.
- [ ] 4 browser tabs open to `http://localhost:5173/login`, one logged in for each role (`admin`, `supervisor`, `engineer`, `inspector`).
- [ ] Verify automated test health if demonstrating engineering rigor:
  - Backend: `backend\.venv\Scripts\python.exe -m pytest backend\tests -q`
  - Frontend: `Set-Location frontend; npm test -- --run`
