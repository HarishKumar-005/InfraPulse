# InfraPulse — Complete User Guide & Step-by-Step Demo Manual

> **Audience:** First-time operators, project authors preparing a live walkthrough, and Virtusa evaluators.  
> **Written in plain English.** You do not need to read source code to follow this guide. Keep this manual open on one side of your screen and InfraPulse (`http://localhost:5173`) on the other.

> **Verification Legend (used on every stage):**
> - **`BROWSER VERIFIED`** — Executed step-by-step inside the running application (`http://localhost:5173` at `1440×900`) on an isolated temporary demo project (`OMR Guide Demo (c9d0c5)` — archived and temporary accounts deactivated after capture).
> - **`CODE VERIFIED`** — Verified against the live React UI components, FastAPI routers, and PostgreSQL rules, but not executed in this browser run (with the reason noted).
> - **`NOT VERIFIED`** — Could not be confirmed in this run.

---

## Table of Contents

1. [Welcome to InfraPulse](#1-welcome-to-infrapulse)
2. [What Problem Does InfraPulse Solve?](#2-what-problem-does-infrapulse-solve)
3. [How the Entire Application Works](#3-how-the-entire-application-works)
4. [Understanding the Five User Roles](#4-understanding-the-five-user-roles)
5. [Understanding the Project Lifecycle](#5-understanding-the-project-lifecycle)
6. [Understanding Important InfraPulse Terms](#6-understanding-important-infrapulse-terms)
7. [Before You Start — Local Demo Environment](#7-before-you-start--local-demo-environment)
8. [Preparing the Five Demo Accounts](#8-preparing-the-five-demo-accounts)
9. [My Standard InfraPulse Demo Dataset](#9-my-standard-infrapulse-demo-dataset)
10. [Stage 1 — Platform Administrator Creates the Project](#10-stage-1--platform-administrator-creates-the-project)
11. [Stage 2 — Project Administrator Opens the Project](#11-stage-2--project-administrator-opens-the-project)
12. [Stage 3 — Register Contractors](#12-stage-3--register-contractors)
13. [Stage 4 — Add and Assign Project Members](#13-stage-4--add-and-assign-project-members)
14. [Stage 5 — Configure Activities and Compatibility Rules](#14-stage-5--configure-activities-and-compatibility-rules)
15. [Stage 6 — Configure Evidence Checklists](#15-stage-6--configure-evidence-checklists)
16. [Stage 7 — Create Dynamic Zones](#16-stage-7--create-dynamic-zones)
17. [Stage 8 — Register Static Zones (Optional Demonstration)](#17-stage-8--register-static-zones-optional-demonstration)
18. [Stage 9 — Request and Reserve Work](#18-stage-9--request-and-reserve-work)
19. [Stage 10 — Recover From a Reservation Conflict](#19-stage-10--recover-from-a-reservation-conflict)
20. [Stage 11 — Create and Configure Dependencies](#20-stage-11--create-and-configure-dependencies)
21. [Stage 12 — Field Engineer Executes Work](#21-stage-12--field-engineer-executes-work)
22. [Stage 13 — Capture and Submit Evidence](#22-stage-13--capture-and-submit-evidence)
23. [Stage 14 — AI Visual Screening](#23-stage-14--ai-visual-screening)
24. [Stage 15 — Quality Inspector Reviews Evidence](#24-stage-15--quality-inspector-reviews-evidence)
25. [Stage 16 — Rework and Resubmission](#25-stage-16--rework-and-resubmission)
26. [Stage 17 — Final Human Acceptance](#26-stage-17--final-human-acceptance)
27. [Stage 18 — Dependency Unlock](#27-stage-18--dependency-unlock)
28. [Stage 19 — Project Completion and Archival](#28-stage-19--project-completion-and-archival)
29. [Troubleshooting Guide](#29-troubleshooting-guide)
30. [Status Glossary](#30-status-glossary)
31. [Role-Handoff Cheat Sheet](#31-role-handoff-cheat-sheet)
32. [Before Every Demonstration — Preparation Checklist](#32-before-every-demonstration--preparation-checklist)
33. [Complete Demo Narration](#33-complete-demo-narration)
34. [Quick Demo Reference & Time Plans](#34-quick-demo-reference--time-plans)
35. [Verified Limitations, Important Notes & Known Operational Friction](#35-verified-limitations-important-notes--known-operational-friction)

---

## 1. Welcome to InfraPulse

InfraPulse is a web application that helps cities, infrastructure owners, contractors, field engineers, and quality inspectors coordinate **road and utility work** safely in shared streets.

Think of a real city road:
- One crew cuts the road open (`Road Cutting`).
- Another crew lays underground cables (`Underground Cable Installation`).
- A third crew closes and resurfaces the road (`Road Restoration`).

Without coordination, crews show up at the same stretch of road at the same time, pave over unfinished trenches, or mark work finished without proof. InfraPulse prevents that by turning the whole process into one guided, map-linked, evidence-backed workflow.

**What this manual gives you:**
- Exact pages to open, exact buttons to click, and exact sample values to type.
- Clear explanations of **why** each step exists and **which user role** must perform it.
- Real screenshots captured from the live running application (`docs/guides/assets/`).
- A reusable demo dataset so you can repeat the presentation anytime without stale dates.

---

## 2. What Problem Does InfraPulse Solve?

In traditional multi-contractor road projects, four expensive problems happen every week:

1. **Double-booked streets:** Two contractors schedule conflicting work on the exact same road segment at the same time.
2. **Wrong work order:** A restoration crew tries to pave a road before the excavation or cable crew has actually been approved.
3. **Missing proof:** Work is reported "done" verbally with no tamper-evident photo checklist proving safety barriers, trench depth, or final road quality.
4. **Unclear accountability:** Nobody can prove *who* booked a zone, *who* submitted photos, *what* changed after rework, or *who* approved the final result.

InfraPulse solves all four with five strict rules enforced by the backend server:

- **3D Conflict Check:** Every reservation checks **(1) map overlap**, **(2) time overlap**, and **(3) activity compatibility**.
- **Dependency Gate:** Follow-on work cannot start until every mandatory prerequisite is **Accepted** by a Quality Inspector.
- **Evidence Checklist Lock:** Field work cannot be submitted for inspection until every mandatory photo item is uploaded to private storage.
- **Advisory AI Only:** Optional AI visual screening can flag visible concerns on photographs, but **AI never approves or rejects work**. Only a human Quality Inspector can accept work or request corrections.
- **Permanent History:** Every booking, submission, rework cycle, decision, and change is saved in an append-only audit trail.

---

## 3. How the Entire Application Works

Here is the complete end-to-end journey from creating a project to closing it:

```mermaid
flowchart LR
    A["1. Project Setup\n(Platform Admin)"] --> B["2. Contractors & Team\n(Project Admin)"]
    B --> C["3. Zones, Rules & Checklists\n(Project Admin)"]
    C --> D["4. Work Request & Slot Reservation\n(Contractor Supervisor)"]
    D --> E["5. Planning & Dependencies\n(Project Admin)"]
    E --> F["6. Start & Complete Work\n(Field Engineer)"]
    F --> G["7. Upload Evidence & Submit\n(Field Engineer)"]
    G --> H["8. AI Advisory Screening\n(Automatic if enabled)"]
    H --> I["9. Human Inspection\n(Quality Inspector)"]
    I -->|Defects found| J["10a. Rework & Fresh Upload\n(Field Engineer)"]
    J --> G
    I -->|Acceptable| K["10b. Accepted\n(Quality Inspector)"]
    K --> L["11. Dependent Work Unlocks\n(Automatic)"]
    L --> M["12. Completion & Archival\n(Project Admin)"]
```

And here is the **Role-Handoff Flow** — showing who owns each part of the work:

```mermaid
flowchart TD
    PA_PLAT["Platform Administrator\nCreates project + assigns initial Project Admin"]
    PA["Project Administrator\nRegisters contractors, assigns team, configures rules, checklists, zones & dependencies"]
    CS["Contractor Supervisor\nRequests work, checks availability, reserves slot (recovers from conflicts)"]
    FE["Field Engineer\nStarts work, marks complete, uploads mandatory photos, submits & fixes rework"]
    QI["Quality Inspector\nReviews photos + advisory AI notes, requests corrections OR accepts work"]

    PA_PLAT -->|Project created| PA
    PA -->|Ready to schedule| CS
    CS -->|Slot reserved + engineer assigned| FE
    PA -.->|Optional: adds mandatory dependency| FE
    FE -->|Submitted for inspection| QI
    QI -->|Corrections required| FE
    QI -->|Accepted| PA
    QI -.->|Automatically unlocks next dependent package| FE
```

### Login Screen (`http://localhost:5173/login`)

- **Page title:** `InfraPulse — Infrastructure Work-Zone Coordination`
- **Heading:** `Sign in to InfraPulse`
- **Fields:** `Email address *`, `Password *` (with `Show` password toggle)
- **Main button:** `Sign in`
- **Onboarding link:** `Accept an invitation` (goes to `/invitations/accept` — used by newly invited Project Administrators)
- **Helpful accordion (collapsed by default):** `Understanding InfraPulse roles` (explains all five roles in plain language)

> **Screenshot note:** A screenshot of `/login` is **not** included in `docs/guides/assets/` because the browser security policy automatically withholds screenshots of login pages. The text labels above were directly verified in the running app at `1440×900`.

### One Helpful Tip About Browser Tabs

InfraPulse stores your active session carefully per browser context. When practicing alone as all five roles, you can either:
- Click **`Sign out`** in the top-right corner and sign in as the next role, **or**
- Open separate incognito/browser profiles if you want two roles open side by side (remember: signing into another account in the same normal browser window shares refresh cookies). For beginners, **using `Sign out` → `Sign in` in one tab** is the safest and easiest way to avoid role confusion.

---

## 4. Understanding the Five User Roles

Every user has specific responsibilities and permissions. **Roles are intentionally separated** — one person cannot silently both do the road work and approve their own work.

### Role 1 — Platform Administrator
- **Purpose:** Governs the entire InfraPulse installation (not just one project).
- **Why it creates projects:** In real organizations, a central platform office creates new project workspaces and appoints each project's leader (`Project Administrator`) so project access stays cleanly separated.
- **Responsibilities:** Create new projects, assign or invite each project's initial Project Administrator, manage the Platform Administrator roster, archive eligible projects, and read the installation-wide System Audit Trail.
- **Main landing page:** `/platform-admin` (if zero project memberships) or `My Workspace` (if they also belong to a project).
- **Important navigation items:** `My Workspace`, `Operator Profile`, `Platform Admin` (tabs: `Projects & Onboarding`, `Platform Administrators`, `System Audit Trail`).
- **Can do:** Create projects, assign/invite Project Administrators, use the opt-in checkbox `Also assign me as the initial Project Administrator`, manage platform admins, view system audit events, archive eligible projects.
- **Cannot do (unless explicitly assigned a project role):** Draw work zones, manage contractors, submit work requests, upload field photos, or record quality inspection decisions.
- **Hands work to:** **Project Administrator** immediately after creating the project.

### Role 2 — Project Administrator
- **Purpose:** Runs and configures a single assigned project.
- **Responsibilities:** Set up contractors, add team members, configure activity compatibility rules, customize evidence checklists, create and activate work zones (Dynamic or Static), manage mandatory work-package dependencies, monitor progress, inspect the project audit trail, and archive the project when all work is finished.
- **Main landing page:** `My Workspace` (`/` — displays the `Project Overview` and `Project Setup Guide` for their assigned project).
- **Important navigation items:** `Overview`, `Work & Schedule`, `Zones & Analysis` (`Zone Registry & Map`, `Spatial Analysis`), `Team & Standards` (`Contractors`, `Team Members`, `Activity Rules`, `Evidence Checklists`), `Audit`.
- **Can do:** Manage project setup, contractors, members, compatibility rules, checklists, zones, work packages, reservations, dependencies, run advisory AI screening manually, view evidence/inspections/audit, archive the project when eligible.
- **Cannot do:** Create new platform-wide projects, manage Platform Administrators, or record the final human Accept / Request Corrections decision (`Quality Inspector` only).
- **Hands work to:** **Contractor Supervisor** once contractors, members, rules, checklists, and active zones are ready.

### Role 3 — Contractor Supervisor
- **Purpose:** Coordinates work requests and schedules for one assigned contractor company.
- **Responsibilities:** Browse the project's active zones, check slot availability, submit work requests, recover from reservation conflicts using `Reserve Slot`, assign/coordinate Field Engineers from their contractor, and track booking status.
- **Main landing page:** `My Workspace` (`/` — shows **`Schedule & Requests`**).
- **Important navigation items:** `Schedule & Requests`, `Work & Schedule`, `Zones & Analysis` (read-only view).
- **Can do:** Request work, preview availability, confirm/recover reservations for their contractor, view work packages and evidence for their contractor.
- **Cannot do:** Edit project rules or checklists, draw/activate zones, assign other contractors' users, view the project Audit Trail, or accept/reject inspections.
- **Hands work to:** **Field Engineer** once a work package is reserved and ready to start.

### Role 4 — Field Engineer
- **Purpose:** Executes assigned field work and submits photographic proof.
- **Responsibilities:** Review assigned work on `My Tasks`, check dependency blockers, start work, mark work completed, capture or upload all required checklist photos, submit for inspection, read Quality Inspector correction feedback, reopen rejected work, and resubmit fresh photos.
- **Main landing page:** `My Workspace` (`/` — shows **`My Tasks`**).
- **Important navigation items:** `My Tasks`, `Work & Schedule` (read-only context), assigned Work-Package Workspaces (`Overview`, `Planning`, `Evidence`, `Inspection`, `History`).
- **Can do:** Start assigned `Ready to start` work, mark `In progress` work completed, upload photos to `Evidence needed` packages, submit completed checklists for inspection, reopen `Corrections required` packages for rework, view advisory AI status (read-only).
- **Cannot do:** Create work packages, reserve slots, edit zones/rules/checklists, manually trigger AI screening, view the project Audit Trail, or accept/reject work.
- **Hands work to:** **Quality Inspector** upon clicking `Submit for Inspection`.

### Role 5 — Quality Inspector
- **Purpose:** Independent final quality authority for the project.
- **Responsibilities:** Monitor `Pending Inspections`, review submitted evidence photos and location checks, read advisory AI findings (keeping in mind AI is non-binding), review submission history, request corrections with clear rework reasons, or accept completed work.
- **Main landing page:** `My Workspace` (`/` — shows **`Pending Inspections`**).
- **Important navigation items:** `Pending Inspections`, `Work & Schedule`, `Audit`, Work-Package Inspection workspaces.
- **Can do:** Review all submitted evidence, view and manually re-run AI advisory screening, record **`Accept completed work`** or **`Request corrections`** (exclusive authority), view chronological decision history and project Audit Trail.
- **Cannot do:** Edit project setup/contractors/members/rules/zones, create or reserve work packages, upload field evidence, or start/complete field work.
- **Hands work to:** **Field Engineer** (if `Request corrections`) OR **Project Administrator / downstream work** (if `Accept completed work`).

### Role-Responsibility Matrix

| Capability | Platform Admin | Project Admin | Contractor Supervisor | Field Engineer | Quality Inspector |
|---|:---:|:---:|:---:|:---:|:---:|
| Create new projects | Yes | No | No | No | No |
| Assign/invite initial Project Admin | Yes | No | No | No | No |
| Register contractors & link to project | No* | Yes | View only | View only | View only |
| Assign project team members | No* | Yes | No | No | No |
| Configure activity rules & checklists | No* | Yes | No | No | No |
| Create & activate work zones | No* | Yes | View only | View only | View only |
| Request work & reserve zone slots | No* | Yes | Yes (own contractor) | No | No |
| Add/remove work dependencies | No* | Yes | No | No | No |
| Start work / mark work completed | No* | No | No | Yes (assigned) | No |
| Upload evidence & submit for inspection | No* | Yes (role-scoped)** | Yes (role-scoped)** | Yes (assigned) | No |
| Re-run AI advisory screening manually | No* | Yes | No (view only) | No (view only) | Yes |
| Accept work / request corrections | No | No | No | No | **Yes (exclusive)** |
| View project Audit Trail | System Audit | Yes | No (`403`) | No (`403`) | Yes |
| Archive eligible project | Yes | Yes | No | No | No |

*\*Unless the Platform Administrator was explicitly also given a project-scoped role (for example via the self-assign checkbox during project creation).*  
*\*\*In the backend permissions table, `PROJECT_ADMINISTRATOR` and `CONTRACTOR_SUPERVISOR` hold `evidence:submit`, while the **Evidence** upload UI is strictly enabled only for the assigned `FIELD_ENGINEER` when the work package is in `Evidence needed` state.*

---

## 5. Understanding the Project Lifecycle

Every **Work Package** moves through a controlled set of statuses enforced by the server (nobody can jump straight from `Requested` to `Accepted`):

```text
REQUESTED (slot not reserved yet)
    │
    ▼  (Reserve a non-conflicting zone + time slot)
SCHEDULED / READY_TO_START  ────►  BLOCKED (if a mandatory prerequisite is not Accepted)
    │                                  │
    │                                  └──► automatically unlocks to READY_TO_START when prerequisite is Accepted
    ▼  (Field Engineer clicks "Start Work")
IN_PROGRESS
    │
    ▼  (Field Engineer clicks "Mark Work Completed")
EVIDENCE_PENDING ("Evidence needed")
    │
    ▼  (All mandatory photos uploaded → "Submit for Inspection")
UNDER_INSPECTION ("Awaiting inspection" — Submission snapshot locked; AI runs if enabled)
    │
    ├──► Quality Inspector selects "Request corrections"
    │        ▼
    │    REWORK_REQUIRED ("Corrections required")
    │        ▼  (Field Engineer clicks "Reopen for Rework" → creates Submission #N+1, marks old SUPERSEDED)
    │    EVIDENCE_PENDING → upload fresh photos → UNDER_INSPECTION
    │
    └──► Quality Inspector selects "Accept completed work"
             ▼
         ACCEPTED (final, immutable — unlocks dependent packages & advances completion %)
```

---

## 6. Understanding Important InfraPulse Terms

Use this plain-English glossary before starting the walkthrough:

- **Project:** One complete infrastructure initiative — for example, coordinating all road cutting, cable laying, and road resurfacing along the OMR corridor. Every project has its own members, contractors, rules, zones, work packages, and audit trail.
- **Work Zone:** A specific area on the map where work happens. Every zone has a valid geographic boundary saved in standard GPS coordinates (`latitude / longitude`).
  - **Dynamic Zone:** A custom shape drawn directly on the map (or pasted as GeoJSON) for flexible project corridors. You save it as a `Draft`, adjust it if needed, and `Activate` it to lock its boundary for scheduling.
  - **Static Zone:** A pre-defined, fixed boundary (such as a city ward or grid sector with a `Zone code` and optional `Pincode`). Both Dynamic and Static zone records stay safely preserved when a project switches modes.
- **Contractor:** A company doing physical work (for example, `Cauvery Utility Works`). A contractor is **not** a user login — first you register the company, then you assign human users (`Contractor Supervisor` or `Field Engineer`) to that company.
- **Activity:** The type of physical work being done. InfraPulse includes three built-in global activities:
  1. `Road Cutting` (`ROAD_CUTTING`) — opening the pavement/trench.
  2. `Underground Cable Installation` (`UNDERGROUND_CABLE_INSTALLATION`) — bedding, conduits, cables, warning tape.
  3. `Road Restoration` (`ROAD_RESTORATION`) — closing and resurfacing the road cleanly.
- **Activity Compatibility Rule:** Tells InfraPulse whether two activities are safe to run **at the same time in overlapping areas**:
  - **Allowed (`COMPATIBLE`):** Safe to overlap (for example, two separate `Road Cutting` crews working along the same corridor).
  - **Not permitted (`INCOMPATIBLE`):** Unsafe or destructive to overlap (for example, `Road Cutting` and `Road Restoration` at the same place and time).
  - **Not configured (fail-closed default):** InfraPulse **refuses** to guess that an unconfigured pair is safe. It blocks overlapping reservations with `ACTIVITY_RULE_UNCONFIGURED` until the Project Administrator sets an explicit rule.
- **Work Package:** The main unit of work in InfraPulse. Think of it as one assigned job card that connects: **who** (`Contractor` + assigned `Field Engineer`), **what** (`Activity`), **where** (`Work Zone`), **when** (`Start/End IST` + `Reservation`), **in what order** (`Dependencies`), **proof** (`Evidence`), **quality check** (`AI Advisory` + `Human Decision`), and **record** (`History`).
- **Reservation:** A confirmed time-and-space booking on a work zone. **A Work Package and a Reservation are not the same thing!** You can have a `Requested` work package **without** a confirmed reservation if its first requested time collided with another job. You then use `Reserve Slot` to attach a valid reservation to that same work package.
- **Dependency:** A sequencing rule saying Package B must wait for Package A. When marked as a **Mandatory acceptance gate**, Package B can still be planned and reserved in advance, but it stays **`Blocked`** until a Quality Inspector marks Package A **`Accepted`**.
- **Evidence:** Photographs proving a job was done safely and properly. Each activity has an **Evidence Checklist** (for example, 3 mandatory photos). Photos are stored privately in SeaweedFS object storage with SHA-256 tamper-check fingerprints and stripped EXIF metadata — never publicly exposed. You cannot click `Submit for Inspection` until every mandatory photo item has at least one uploaded photo.
- **AI Screening (Advisory Only):** An optional automated visual check run against submitted photographs (using either Google Gemini Decision 2 or Cloudflare Clef-flash when enabled). It examines separate visual criteria (like perimeter barriers or warning signage) and reports `VISIBLY_SATISFIED`, `VISIBLE_ISSUE`, `INCONCLUSIVE`, or `INSUFFICIENT_EVIDENCE`. **It is strictly advisory** — it never accepts, rejects, or changes work-package status, and its model confidence percentages are **not** calibrated engineering accuracy scores.
- **Human Inspection:** The authoritative review performed by a **`Quality Inspector`**. Only a human Quality Inspector can select **`Accept completed work`** or **`Request corrections`**.
- **Rework:** What happens when the Quality Inspector finds a defect and selects **`Request corrections`** with a written reason. The package moves to `Corrections required`. The Field Engineer reads the feedback, clicks **`Reopen for Rework`** (creating a brand-new `Submission #2` while preserving `Submission #1` as `Superseded` in history), uploads fresh photos, and resubmits for inspection.
- **Project Completion vs. Archival:**
  - **Completion progress** measures how many *active* (non-cancelled) work packages have been **`Accepted`** by a Quality Inspector. For example, 1 accepted out of 2 active = **`50%`**.
  - **Archival** locks the entire project as read-only once work is finished. InfraPulse **blocks archival** while any open (non-Accepted, non-Cancelled) work package or confirmed reservation remains.

---

## 7. Before You Start — Local Demo Environment

Run all commands below in **Windows PowerShell** from the repository root folder (`InfraPulse/`).

> **Security rule:** Never copy real passwords, API keys, JWT secrets, or `.env` contents into documents, screenshots, or chat. This guide lists **environment-variable names only**.

### Step 7.1 — Choose Docker Mode (Recommended for Demos)

InfraPulse runs four containers defined in `docker-compose.yml`:
- `infrapulse-db` — PostgreSQL 17 + PostGIS 3.5 (port `5432`)
- `infrapulse-seaweedfs` — Private S3-compatible photo storage (ports `8333`, `9333`, `8888`)
- `infrapulse-backend` — FastAPI API server (port `8000`)
- `infrapulse-frontend` — React + Vite web application (port `5173`)

If `.env` does not exist yet on a fresh machine, copy `.env.example` to `.env` and fill in your local passwords/secrets before starting:

```powershell
Copy-Item .env.example .env
```

Start and build all four services:

```powershell
docker compose up -d --build
docker compose ps
```

**Expected result:** All four containers (`infrapulse-db`, `infrapulse-seaweedfs`, `infrapulse-backend`, `infrapulse-frontend`) show `Up` (with `db`, `seaweedfs`, and `backend` showing `(healthy)`).

*(If you stop the stack later, run `docker compose down`. Never add `-v` unless you intentionally want to wipe your database and stored photos.)*

### Step 7.2 — Initialize Database Roles, Migrations & Storage Bucket (First-Time Setup Only)

Run these commands once on a fresh database (safe to re-run to verify):

```powershell
# 1. Provision restricted runtime & migration database roles
$env:PYTHONPATH='backend'
backend/.venv/Scripts/python.exe backend/scripts/provision_db_roles.py

# 2. Apply all Alembic database migrations & seed global reference data
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current

# 3. Ensure the private evidence storage bucket exists
Push-Location backend
.\.venv\Scripts\python.exe -m app.cli init-storage
Pop-Location
```

**Expected result:** `alembic current` prints the latest head revision (during this manual's verification: `4434a4cb32d8 (head)`), and `init-storage` prints `Verified private evidence bucket 'infrapulse-evidence'.`.

### Step 7.3 — Verify Backend Health, Frontend URL & API Docs

```powershell
Invoke-RestMethod http://localhost:8000/api/v1/health | ConvertTo-Json
```

**Expected result:** Returns HTTP `200` with:
- `"status": "ok"`
- `"service": "InfraPulse API"`
- `"environment": "development"`
- `"vision_enabled": false` (legacy local ONNX detector — separate from cloud AI screening)

Open `http://localhost:5173` in your browser. You should see **`Sign in to InfraPulse`**.  
*(Optional API docs: `http://localhost:8000/api/v1/docs`.)*

### Step 7.4 — Check AI Screening Configuration (Important!)

InfraPulse ships with **safe repository defaults** (`false` in `.env.example` and `docker-compose.yml`):

| Environment variable | Safe default | Purpose |
|---|---|---|
| `AI_INSPECTION_ENABLED` | `false` | Turns cloud AI advisory visual screening on/off |
| `VISION_ENABLED` | `false` | Legacy local ONNX pothole model (kept off) |
| `AI_PROVIDER` | `cloudflare` | Selects active provider: `gemini` or `cloudflare` |
| `AI_POLICY_VERSION` | `2026-12-v2` | Inspection criteria catalog version |
| `GEMINI_MODEL` | `gemini-decision-2` | Model ID when `AI_PROVIDER=gemini` |
| `GEMINI_API_KEY` | *(empty)* | Backend-only secret key for Google Gemini |
| `AI_MODEL_ID` | `@cf/cloudflare/clef-flash` | Model ID when `AI_PROVIDER=cloudflare` |
| `CLOUDFLARE_ACCOUNT_ID` | *(empty)* | Backend-only Cloudflare account ID |
| `CLOUDFLARE_API_TOKEN` | *(empty)* | Backend-only Cloudflare API token |

**Current environment observed while writing this manual:**
- Repository defaults (`.env.example` / `docker-compose.yml`) keep `AI_INSPECTION_ENABLED=false` and `VISION_ENABLED=false`.
- On this local demo machine, the backend runtime had `AI_INSPECTION_ENABLED=True`, `AI_PROVIDER=gemini`, `VISION_ENABLED=False`, and `AI_POLICY_VERSION=2026-12-v2`. That is why live Gemini Decision 2 screening ran automatically during Stage 13–16 of this walkthrough.
- If you run on a machine where `AI_INSPECTION_ENABLED=false`, uploading evidence and human inspection **still work 100%** — AI screening simply stays off.

To change AI settings in your own local `.env`, update the variables above and restart the backend container:

```powershell
docker compose up -d --force-recreate backend
```

*(Never share `.env`, paste API keys in chat, or commit `.env` to Git.)*

### Step 7.5 — Check Email / Invitation Delivery Mode

- Default in `.env.example`: `SMTP_ENABLED=false` and `INVITATION_EXPIRE_HOURS=72`.
- When `SMTP_ENABLED=false`, InfraPulse does **not** send emails automatically. Instead, after issuing a Project Administrator invitation, the UI displays a **one-time invitation link/token** so you can share it manually to `/invitations/accept`.

### Step 7.6 — Synthetic Demo Evidence Photos Ready

Never upload real worker faces or private customer photos to external AI providers. InfraPulse already includes synthetic test photos in `AI-01-9-Synthetic-Evaluation-Dataset/`:

- **For `Road Cutting` (used in this manual's main walkthrough):**
  - `AI-01-9-Synthetic-Evaluation-Dataset/02_Excavation_Safety/06_trench_protected.png` (markout / depth view)
  - `AI-01-9-Synthetic-Evaluation-Dataset/02_Excavation_Safety/07_trench_missing_protection.png` (deliberate defect for Submission #1 / rework!)
  - `AI-01-9-Synthetic-Evaluation-Dataset/02_Excavation_Safety/08_trench_barricades.png` (corrected protection for Submission #2!)
- **For `Road Restoration` (optional follow-on package):**
  - `AI-01-9-Synthetic-Evaluation-Dataset/01_Road_Restoration/02_road_potholes.png` (before restoration)
  - `AI-01-9-Synthetic-Evaluation-Dataset/01_Road_Restoration/01_road_complete.png` (completed surface)
  - `AI-01-9-Synthetic-Evaluation-Dataset/01_Road_Restoration/wide_angle_view.png` (final wide view)
- **For `Underground Cable Installation` (optional):**
  - `AI-01-9-Synthetic-Evaluation-Dataset/03_Underground_Installation/11_conduit_bedding.png`
  - `AI-01-9-Synthetic-Evaluation-Dataset/03_Underground_Installation/13_warning_tape_present.png`

---

## 8. Preparing the Five Demo Accounts

InfraPulse intentionally disables public self-registration so random people cannot create accounts. You have **two official ways** to prepare the five demo accounts:

### Option A — Quick Development Demo Seeder (`seed-demo`)

Best for a ready-made sandbox project on local dev (`APP_ENV=development` and `DEMO_SEED_ENABLED=true` required in `.env`, plus 12–128 character passwords set in `DEMO_ADMIN_PASSWORD`, `DEMO_SUPERVISOR_PASSWORD`, `DEMO_ENGINEER_PASSWORD`, `DEMO_INSPECTOR_PASSWORD`, and `DEMO_PLATFORM_ADMIN_PASSWORD`):

```powershell
# Preview without changing the database
Push-Location backend; .\.venv\Scripts\python.exe -m app.cli seed-demo --dry-run; Pop-Location

# Apply safely (idempotent — does not overwrite edited records)
Push-Location backend; .\.venv\Scripts\python.exe -m app.cli seed-demo; Pop-Location

# Optional: provision ONLY the dedicated demo Platform Administrator
Push-Location backend; .\.venv\Scripts\python.exe -m app.cli seed-demo-platform-admin; Pop-Location
```

After running `seed-demo`, you can sign in using the emails printed by the CLI and the passwords you set in your local `.env`.

### Option B — Fresh Individual Accounts via CLI (Recommended for Repeating From Scratch)

When you want to demonstrate **creating a brand-new project from zero**, create five clean accounts using the interactive CLI (passwords are typed hidden with `getpass`):

```powershell
cd backend

# Run once for each of the 5 people (Platform Admin, Project Admin, CS, FE, QI):
.\.venv\Scripts\python.exe -m app.cli create-user

# On a brand-new installation with NO Platform Admin yet, bootstrap the first one:
.\.venv\Scripts\python.exe -m app.cli bootstrap-platform-admin --email <platform-admin-email> --create-if-missing

cd ..
```

*(Note: `bootstrap-platform-admin` is locked automatically once at least one active Platform Administrator exists. Existing Platform Administrators can grant additional Platform Admins inside `/platform-admin` → `Platform Administrators`.)*

### How Project Administrator Invitations Work (`/invitations/accept`)

Instead of selecting an existing user during project creation, the Platform Administrator can invite a brand-new Project Administrator by email:
1. During project creation (or later inside `/platform-admin` inspector), choose **`Send single-use Project Administrator onboarding invitation by email`**.
2. Open the full one-time link (including `#token=...`) at `http://localhost:5173/invitations/accept` (or paste the token into the `Invitation token` box and click `Verify Invitation`).
3. New users fill in display name and a 12–128 character password and click to register and accept; existing users sign in and accept.
4. Once accepted, the invitation becomes used and the user immediately gains `Project Administrator` access to that project.

> **Important distinction:** In the current implementation, the `/invitations/accept` email-invitation workflow is for **Project Administrator onboarding**. Team members (`Contractor Supervisor`, `Field Engineer`, `Quality Inspector`) must already exist as active users (created via `create-user` or `seed-demo`) before the Project Administrator assigns them in **`Team Members`**.

### Avoiding Role Confusion During a Demo

| Demo Step | Account Role to Sign In As | How to Confirm You Are on the Right Account |
|---|---|---|
| Stage 1 | **Platform Administrator** | Top header shows `Platform administration` and sidebar shows `Platform Admin` |
| Stages 2–7, 11, 19 | **Project Administrator** | Top bar shows your project name and badge `Project Administrator` |
| Stages 9–10 | **Contractor Supervisor** | Landing page says `Schedule & Requests` and sidebar shows contractor scope |
| Stages 12–13, 16b | **Field Engineer** | Landing page says `My Tasks` |
| Stages 14–15, 16a, 17 | **Quality Inspector** | Landing page says `Pending Inspections` |

Always check the **user name chip in the top-right corner** before clicking any action button.

---

## 9. My Standard InfraPulse Demo Dataset

Reuse these exact values whenever you practice or present. Replace `<SUFFIX>` with a short tag (for example `D1`, `V2`, or today's initials) so project and contractor names stay unique every time you repeat the demo.

**Reusable Date Convention (IST — `Asia/Kolkata`):**
- **`Demo Day + 1`** = tomorrow's date (YYYY-MM-DD). *Example used in screenshots: `2026-12-20`.*
- **`Demo Day + 2`** = the day after tomorrow (YYYY-MM-DD). *Example used in screenshots: `2026-12-21`.*

### Master Reference Table

| Item | Field | Standard Example Value | Notes |
|---|---|---|---|
| **Project** | Project Name | `OMR Guide Demo (<SUFFIX>)` | Unique, max 200 chars |
| | Description | `Guided demonstration corridor for multi-contractor road cutting, utility installation, and road restoration coordination.` | Optional, max 2000 chars |
| | Initial Project Admin | Your **Project Administrator** user | Assign directly (or invite via email) |
| **Users** | Platform Admin | `<your-platform-admin-email>` | Password `<set-via-cli-or-env>` |
| | Project Admin | `<your-project-admin-email>` | Password `<set-via-cli-or-env>` |
| | Contractor Supervisor | `<your-supervisor-email>` | Linked to contractor below |
| | Field Engineer | `<your-engineer-email>` | Linked to contractor below |
| | Quality Inspector | `<your-inspector-email>` | No contractor (independent!) |
| **Contractor** | Organisation name | `Cauvery Utility Works (<SUFFIX>)` | Register **before** assigning CS/FE |
| | Contact person | `Ravi Shankar` | Optional |
| | Contact email | `ops@cauvery-demo.example.com` | Optional |
| | Contact phone | `+91 98400 12345` | Optional |
| **Activities** | Predecessor activity | `Road Cutting` (`ROAD_CUTTING`) | Built-in global activity |
| | Follow-on activity | `Road Restoration` (`ROAD_RESTORATION`) | Built-in global activity |
| | Optional third activity | `Underground Cable Installation` (`UNDERGROUND_CABLE_INSTALLATION`) | Built-in global activity |
| **Compatibility Rules (6 pairs)** | Same-activity pairs (3) | `Allowed` (`COMPATIBLE`) | `Cut↔Cut`, `Cable↔Cable`, `Restore↔Restore` |
| | Cross-activity pairs (3) | `Not permitted` (`INCOMPATIBLE`) | `Cut↔Cable`, `Cut↔Restore`, `Cable↔Restore` |
| **Dynamic Zone** | Work-zone name | `Sector A — OMR Corridor` | Drawn or GeoJSON (Chennai/OMR) |
| | GeoJSON Polygon | `{"type":"Polygon","coordinates":[[[80.245,13.060],[80.252,13.060],[80.252,13.065],[80.245,13.065],[80.245,13.060]]]}` | `[longitude, latitude]` WGS84 |
| **Static Zone** *(optional)* | Zone code / Name | `WARD-04-N` / `Fixed Sector Boundary A` | Optional pincode `600001` |
| **Work Package 1 (Predecessor)** | Title | `WP-GUIDE-CUT-001` | `Road Cutting` · `Sector A — OMR Corridor` |
| | Execution window | `Demo Day + 1`, `09:00` → `13:00` IST | Assigned to your Field Engineer |
| **Work Package 2 (Conflict + Dependent)** | Title | `WP-GUIDE-RESTORE-002` | `Road Restoration` · `Sector A — OMR Corridor` |
| | Deliberate conflict window | `Demo Day + 1`, `10:00` → `14:00` IST | Collides with WP-1 (`Cut ↔ Restore`) |
| | Recovered valid window | `Demo Day + 2`, `09:00` → `13:00` IST | Same package, recovered via `Reserve Slot` |
| **Dependency** | Mandatory gate | `WP-GUIDE-CUT-001` → `WP-GUIDE-RESTORE-002` | WP-2 waits until WP-1 is `Accepted` |
| **Checklist (`Road Cutting`)** | 3 global mandatory items | `Pre-Cut Corridor Markout`, `Active Excavation & Shoring Safety`, `Completed Trench Depth & Geometry` | Inherited automatically; JPEG/PNG ≤ 10 MB |
| **Demo Evidence Files** | Submission #1 (with defect) | `06_trench_protected.png`, `07_trench_missing_protection.png`, `06_trench_protected.png` | Triggers real issue flags for rework demo |
| | Submission #2 (corrected) | `06_trench_protected.png`, `08_trench_barricades.png`, `06_trench_protected.png` | Fresh photos for final human review |

---

## 10. Stage 1 — Platform Administrator Creates the Project

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Creating a brand-new, isolated project workspace and appointing its first Project Administrator in a single safe step. Project creation lives at the Platform Administrator level so normal project teams cannot spin up unauthorized workspaces across the whole installation.

**Which account should I use?**  
**Platform Administrator** (an account with the installation-wide `PLATFORM_ADMINISTRATOR` role).

**Where should I go?**  
`Login → Platform Admin` (`/platform-admin`).  
*(If this Platform Administrator has zero project memberships, InfraPulse takes you directly to `/platform-admin` right after signing in.)*

![Platform Administration dashboard](./assets/02-platform-admin.png)

**What should I click?**
1. On `/login`, enter your Platform Administrator email and password, then click **`Sign in`**.
2. Confirm you land on **`Platform Administration`** (tabs: `Projects & Onboarding`, `Platform Administrators`, `System Audit Trail`).
3. Click **`+ Create Project`** in the top-right corner.
4. Wait for the **`Create Infrastructure Project`** dialog to open.
5. Click **`Project Name *`** and enter your project name.
6. Click **`Description`** and enter a short project scope summary.
7. Under **`Initial Project Administrator *`**, choose **one** of these three options:
   - Leave **`Assign an existing active installation user immediately`** selected and pick your Project Administrator from the **`Initial Project Administrator *`** dropdown *(used in this demo)*, **OR**
   - Check **`Also assign me as the initial Project Administrator`** if you want your own Platform Admin account to administer the project directly too *(unchecked by default so role separation stays clean)*, **OR**
   - Select **`Send single-use Project Administrator onboarding invitation by email`** if the administrator does not have an account yet.
8. Click **`Create Project`**.

![Create Infrastructure Project dialog filled in](./assets/03-create-project.png)

**What values should I enter?**

| Field | Example value | Explanation |
|---|---|---|
| `Project Name *` | `OMR Guide Demo (<SUFFIX>)` | Unique project identifier (max 200 characters) |
| `Description` | `Guided demonstration corridor for multi-contractor road cutting, utility installation, and road restoration coordination.` | Helps teams recognize the project scope (optional, max 2000 characters) |
| `Also assign me as the initial Project Administrator` | Unchecked | Keeps platform governance separate from daily project operations |
| Onboarding mode radio | `Assign an existing active installation user immediately` | Grants immediate access to your prepared Project Admin user |
| `Initial Project Administrator *` | `<your-project-admin-email>` | Person who will configure contractors, rules, zones, and team |

**What should I see after clicking?**
- Success banner: `Project "OMR Guide Demo (<SUFFIX>)" created successfully. <admin-email> is now its active Project Administrator.` (with buttons `View in Project Register` and `Dismiss`).
- The new project appears in the table as **`Active`** with **`Admins: 1`**, **`Invites: 0`**, **`Members: 1`**.
- **Notice:** The Platform Admin inspector shows **`Archive Project`**, **`Assign Administrator`**, and **`Send Invitation`**, with **no button to open the project workspace** — because creating a project does **not** automatically make the Platform Admin a project member.

**What does this mean?**  
The project exists and has its first authorized owner. Platform Admin governance and project-level operations stay cleanly separated.

**What should I do next?**  
Click **`Sign out`** (top-right corner) and sign in using your **Project Administrator** account.

**Common mistakes**
- *Expecting to see a "Location" field:* The Create Project dialog only has `Project Name *`, `Description`, and `Initial Project Administrator *`. Locations are created later as geographic **Work Zones** on the map.
- *Expecting Platform Admin to open the project:* Without checking `Also assign me as the initial Project Administrator`, Platform Admin cannot open `/projects/<id>`.
- *Duplicate project name:* Change `<SUFFIX>` if a project with the same name already exists.

**Checkpoint**
- [ ] Success banner appeared confirming your Project Administrator is active.
- [ ] You see the new project listed as `Active` with `Admins: 1` and `Members: 1`.

---

## 11. Stage 2 — Project Administrator Opens the Project

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Signing in as the Project Administrator to see the empty project dashboard, understand the five top navigation tabs, and follow the built-in setup sequence.

**Which account should I use?**  
**Project Administrator**.

**Where should I go?**  
`Login → My Workspace (/) → Project Overview` (`/projects/<projectId>`).

![Project Overview showing Operational summary and setup guidance](./assets/04-project-overview.png)

**What should I click?**
1. Enter your Project Administrator email and password on `/login`.
2. Click **`Sign in`**.
3. You land on **`My Workspace`**, which shows **`Project Setup Guide`** (`1 of 5 complete` — Step 4 *Evidence Checklists* starts green because global defaults are already inherited!) and lists `Step 1 Register Contractors` as `Recommended next`.
4. Open your project (`OMR Guide Demo (<SUFFIX>)`) to view its **`Overview`** tab (`/projects/<projectId>`).
5. Look at the five top tabs in the project header:
   - **`Overview`** — KPIs, `Project Summary`, `Zone Management Mode`, `Project Administration` (`Archive project`).
   - **`Work & Schedule`** — Coordination Hub map, Work Packages, Reservations, `+ Request Work`.
   - **`Zones & Analysis`** — `Zone Registry & Map` and `Spatial Analysis`.
   - **`Team & Standards`** — `Contractors`, `Team Members`, `Activity Rules`, `Evidence Checklists`.
   - **`Audit`** — Append-only project history (visible to PA and QI only).

**What values should I enter?**  
No values to enter in this stage — just confirm you are looking at the right project.

**What should I see after clicking?**
- Five KPI cards under `Operational summary`:
  - `Work packages`: `0` (`0 in active field work`)
  - `Blocked`: `0` (`Waiting on prerequisite or slot`)
  - `Awaiting inspection`: `0` (`Submitted for Quality Inspector review`)
  - `Corrections required`: `0` (`Returned for rework`)
  - `Accepted work packages`: `0` (`No work packages yet`)
- Setup banner: `Initial Project Setup Sequence` — `Set up Contractors → Team Members → Activity Rules → Evidence Checklists → Work Zones before scheduling work.` with CTA button **`Register Contractors`**.
- Note: **`Archive project`** is enabled because zero active packages or reservations exist yet.

**What does this mean?**  
Your project is empty and ready for setup in the exact recommended order: **Contractors → Team Members → Activity Rules → Evidence Checklists → Work Zones**.

**What should I do next?**  
Stay signed in as **Project Administrator** and click **`Register Contractors`** (Stage 3).

**Common mistakes**
- *Looking for Work Zones under a top-level tab named "Map":* Inside a project, zones live under **`Zones & Analysis` → `Zone Registry & Map`**.
- *Trying to assign a Field Engineer first:* Don't skip Stage 3 — contractor-scoped roles require an associated contractor to exist first!

**Checkpoint**
- [ ] Top badge shows `Active`, `Dynamic zone mode`, and `Project Administrator`.
- [ ] Project name matches `OMR Guide Demo (<SUFFIX>)`.

---

## 12. Stage 3 — Register Contractors

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Registering a contractor organization (`Cauvery Utility Works`) and linking it to this project. You must do this **before** you can assign any Contractor Supervisor or Field Engineer.

**Which account should I use?**  
**Project Administrator**.

**Where should I go?**  
`Project Overview → Team & Standards → Contractors` (`/projects/<projectId>/contractors`).

![Registered contractor listed in Associated Contractors table](./assets/05-contractor-management.png)

**What should I click?**
1. Click **`Register Contractors`** on the Overview banner (or click **`Team & Standards`** → **`Contractors`**).
2. Scroll to **`Create & Associate New Contractor`** *(or use the link dropdown if attaching an existing contractor already registered in InfraPulse)*.
3. Click **`Organisation name *`** and type the contractor name.
4. Click **`Contact person`**, **`Contact email`**, and **`Contact phone`** and enter the example details.
5. Click **`Create & associate contractor`**.

**What values should I enter?**

| Field | Example value | Explanation |
|---|---|---|
| `Organisation name *` | `Cauvery Utility Works (<SUFFIX>)` | Required; identifies the contractor across jobs and filters |
| `Contact person` | `Ravi Shankar` | Optional primary contact name |
| `Contact email` | `ops@cauvery-demo.example.com` | Optional contact email (validated format if provided) |
| `Contact phone` | `+91 98400 12345` | Optional phone number (validated format if provided) |

**What should I see after clicking?**
- Inline banner **and** top-right toast: `Created contractor 'Cauvery Utility Works (<SUFFIX>)' and associated it with this project.`
- Under **`Associated Contractors (1)`**, the row shows:
  - `Global Status`: **`Active`**
  - `Project Link`: **`Linked`**
  - Contact details (`Ravi Shankar`, email, phone)
  - Action button: **`Deactivate link`**

**What does this mean?**  
The contractor company is now active on this project. You can now link human user accounts (`Contractor Supervisor` and `Field Engineer`) to it.

**What should I do next?**  
Stay signed in as **Project Administrator** and open **`Team Members`** (Stage 4).

**Common mistakes**
- *Invalid email or phone format:* The form validates synchronously before sending and shows a clear summary banner (`Please fix N validation errors before submitting.`) focusing the first invalid field. Leave optional fields blank if you don't need them.
- *Deactivating a contractor prematurely:* Don't click `Deactivate link` during setup — it breaks new assignments to that contractor.

**Checkpoint**
- [ ] `Associated Contractors (1)` shows `Cauvery Utility Works (<SUFFIX>)` as `Active` / `Linked`.

---

## 13. Stage 4 — Add and Assign Project Members

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Granting project roles to our three operational team members so each person sees the right workspace and permissions.

**Which account should I use?**  
**Project Administrator**.

**Where should I go?**  
`Team & Standards → Team Members` (`/projects/<projectId>/members`).

![Project Memberships table showing all four assigned roles](./assets/06-team-members.png)

**What should I click?**
1. Click **`Team Members`** in the `Team & Standards` navigation bar.
2. Under **`Assign Membership`**, add the **Contractor Supervisor**:
   - Select your supervisor user from **`Existing user *`**.
   - Select **`Contractor Supervisor`** in **`Project role *`**.
   - Notice the **`Contractor organisation *`** dropdown appears! Select `Cauvery Utility Works (<SUFFIX>)`.
   - Click **`Assign project role`**.
3. Repeat to add the **Field Engineer**:
   - Select your engineer user from **`Existing user *`**.
   - Select **`Field Engineer`** in **`Project role *`**.
   - Select `Cauvery Utility Works (<SUFFIX>)` in **`Contractor organisation *`**.
   - Click **`Assign project role`**.
4. Repeat to add the **Quality Inspector**:
   - Select your inspector user from **`Existing user *`**.
   - Select **`Quality Inspector`** in **`Project role *`**.
   - Notice **`Contractor organisation *` disappears completely** (inspectors must stay independent of contractors!).
   - Click **`Assign project role`**.

**What values should I enter?**

| User | `Project role *` | `Contractor organisation *` | Why |
|---|---|---|---|
| `<your-supervisor-email>` | `Contractor Supervisor` | `Cauvery Utility Works (<SUFFIX>)` | Requests & schedules work for this contractor |
| `<your-engineer-email>` | `Field Engineer` | `Cauvery Utility Works (<SUFFIX>)` | Executes work & uploads photo proof |
| `<your-inspector-email>` | `Quality Inspector` | *(field hidden)* | Independent final quality authority |

**What should I see after clicking?**
- Toast + banner for each assignment: `Assigned <User Name> as <Role>.`
- Table **`Assigned Project Members (4)`** lists:
  1. Your Project Admin — `Project Administrator` · Contractor: `—` · `Active`
  2. Your Contractor Supervisor — `Contractor Supervisor` · Contractor: `Cauvery Utility Works (<SUFFIX>)` · `Active`
  3. Your Field Engineer — `Field Engineer` · Contractor: `Cauvery Utility Works (<SUFFIX>)` · `Active`
  4. Your Quality Inspector — `Quality Inspector` · Contractor: `—` · `Active`

**What does this mean?**  
Every role required to plan, execute, and inspect work now belongs to this project, with strict contractor isolation.

**What should I do next?**  
Stay signed in as **Project Administrator** and open **`Activity Rules`** (Stage 5).

**Common mistakes**
- *User missing from `Existing user *`:* Remember public self-registration is off. Create the user first via `python -m app.cli create-user` (Section 8).
- *Contractor dropdown says "Register a contractor first":* Return to Stage 3 and associate a contractor first.
- *Putting Quality Inspector under a contractor:* The UI intentionally hides the contractor dropdown for `Quality Inspector` and the backend rejects it.

**Checkpoint**
- [ ] `Assigned Project Members (4)` shows PA, CS, FE, and QI all marked `Active`.
- [ ] Both CS and FE show `Cauvery Utility Works (<SUFFIX>)`.

---

## 14. Stage 5 — Configure Activities and Compatibility Rules

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Telling InfraPulse which pairs of construction activities are **Allowed (`COMPATIBLE`)** to share overlapping road areas and times, and which pairs are **Not permitted (`INCOMPATIBLE`)**. This is what powers the 3D conflict checker during reservations.

**Which account should I use?**  
**Project Administrator**.

**Where should I go?**  
`Team & Standards → Activity Rules` (`/projects/<projectId>/activities`).

![Activity Compatibility Rules matrix configured with 3 Allowed and 3 Not permitted pairs](./assets/07-activity-rules.png)

**What should I click?**
1. Click **`Activity Rules`**. Notice the initial counts: `6 total symmetric pairs`, **`0 Allowed`**, **`0 Not permitted`**, **`6 Not configured`**.
2. For each of the 6 rows in **`Effective Symmetric Activity Pair Matrix`**, click **`Configure rule`** *(or use the top button **`Add compatibility rule`**)*.
3. In the **`Configure Activity Compatibility Rule`** dialog:
   - Confirm **`Activity A`** and **`Activity B`**.
   - Select **`Compatibility decision`** (`COMPATIBLE` or `INCOMPATIBLE`).
   - Enter a clear rationale in **`Engineering / coordination rationale (optional, audited)`** (this explanation is shown directly to users whenever a conflict blocks a booking!).
   - Click **`Create rule`**.
4. Repeat until **all 6 pairs** are configured (`0 Not configured`).

**What values should I enter?**

| Pair (`A ↔ B`, symmetric both ways) | Compatibility decision | Example rationale |
|---|---|---|
| `Road Cutting ↔ Road Cutting` | `COMPATIBLE` (Allowed) | `Separate cutting crews may coordinate along the same corridor segment.` |
| `Underground Cable Installation ↔ Underground Cable Installation` | `COMPATIBLE` (Allowed) | `Coordinated cable pulling teams may share an open corridor.` |
| `Road Restoration ↔ Road Restoration` | `COMPATIBLE` (Allowed) | `Adjacent surfacing crews may work concurrently on restoration.` |
| `Road Cutting ↔ Underground Cable Installation` | `INCOMPATIBLE` (Not permitted) | `Active trench excavation cannot safely overlap with underground cable placement.` |
| `Road Cutting ↔ Road Restoration` | `INCOMPATIBLE` (Not permitted) | `Road cutting and final surface restoration conflict spatially and temporally.` |
| `Road Restoration ↔ Underground Cable Installation` | `INCOMPATIBLE` (Not permitted) | `Road restoration must wait until underground cable installation is completed.` |

**What should I see after clicking?**
- Banner after each save: `Configured symmetric rule <ACT_A> ↔ <ACT_B>: <RULE>.`
- Summary counts read: **`6 total symmetric pairs` · `3 Allowed` · `3 Not permitted` · `0 Not configured`**.
- Each row shows `Project rule`, your rationale, and actions **`Edit rule`** and **`Clear rule (block overlap)`**.

**What does this mean?**  
Rules apply **equally in both directions** (`A ↔ B` is the same as `B ↔ A`). You do **not** need to configure both orders. Leaving any pair unconfigured causes InfraPulse to **fail closed** (`ACTIVITY_RULE_UNCONFIGURED`) and block overlapping bookings until configured.

**What should I do next?**  
Stay signed in as **Project Administrator** and open **`Evidence Checklists`** (Stage 6).

**Common mistakes**
- *Forgetting same-activity pairs (like `Road Cutting ↔ Road Cutting`):* Even two identical activities are blocked from overlapping until explicitly configured.
- *Accidentally clicking `Clear rule (block overlap)`:* That reverts a pair back to the unconfigured fail-closed default.

**Checkpoint**
- [ ] Summary shows `3 Allowed`, `3 Not permitted`, `0 Not configured`.

---

## 15. Stage 6 — Configure Evidence Checklists

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Reviewing the mandatory photograph checklist that Field Engineers must complete before they can submit work for inspection. InfraPulse already gives every project **3 global mandatory items per activity** out of the box — you can inspect them as-is or add project-specific overrides.

**Which account should I use?**  
**Project Administrator**.

**Where should I go?**  
`Team & Standards → Evidence Checklists` (`/projects/<projectId>/checklists`).

![Activity Evidence Checklists page showing inherited mandatory items](./assets/08-evidence-checklists.png)

**What should I click?**
1. Click **`Evidence Checklists`**.
2. Use the **`Activity type`** dropdown to inspect each activity:
   - `Road Cutting (ROAD_CUTTING) — Global`
   - `Underground Cable Installation (UNDERGROUND_CABLE_INSTALLATION) — Global`
   - `Road Restoration (ROAD_RESTORATION) — Global`
3. Read the filter tabs: **`All requirements (3)`**, **`Inherited standards (3)`**, **`Project overrides & custom (0)`**.
4. *(Optional — only if you want to show customization)* Click **`Add project requirement`** to add a custom photo item, or **`Override for project`** on an existing row to adjust guidance wording. **For the standard demo, leave the 3 inherited global mandatory items unchanged.**

**What are the built-in global mandatory items?**

| Activity | Order | Code | Label shown to Field Engineer | Rule |
|---|:---:|---|---|---|
| `Road Cutting` | 1 | `TRENCH_MARKOUT` | `Pre-Cut Corridor Markout` | Mandatory |
| `Road Cutting` | 2 | `ACTIVE_EXCAVATION_SAFETY` | `Active Excavation & Shoring Safety` | Mandatory |
| `Road Cutting` | 3 | `TRENCH_COMPLETION` | `Completed Trench Depth & Geometry` | Mandatory |
| `Underground Cable Installation` | 1 | `TRENCH_BEDDING` | `Compacted Sand & Bedding Layer` | Mandatory |
| `Underground Cable Installation` | 2 | `CONDUIT_PLACEMENT` | `Conduit Placement & Coupler Alignment` | Mandatory |
| `Underground Cable Installation` | 3 | `WARNING_TAPE_LAYER` | `Buried Warning Tape Layer` | Mandatory |
| `Road Restoration` | 1 | `BEFORE_RESTORATION` | `Before-restoration work-area photo` | Mandatory |
| `Road Restoration` | 2 | `COMPLETED_SURFACE` | `Completed road-surface photo` | Mandatory |
| `Road Restoration` | 3 | `FINAL_WIDE_VIEW` | `Wide-angle final work-area photo` | Mandatory |

**Accepted evidence file rules (enforced by backend):**
- Allowed formats: **JPEG (`image/jpeg`)** and **PNG (`image/png`)** only.
- Max file size: **10 MB** (`10485760` bytes).
- Image dimensions (`.env.example` defaults): up to `12000×12000 px` / `40 MP` *(note: if unset in `.env`, `docker-compose.yml` fallback is `4096×4096 px` / `16 MP`)*.
- EXIF metadata (camera tags) is stripped automatically on upload, and a SHA-256 integrity hash is saved.

**What should I see after clicking?**
- Table columns: `Order`, `Requirement & Guidance`, `Rule`, `Source & Status`, `Actions`.
- Each inherited global item displays badge **`Mandatory`**, **`Inherited standard`**, and **`Active`**.

**What does this mean?**  
Whenever a Field Engineer finishes a `Road Cutting` package, InfraPulse requires **at least 1 valid photo for each of the 3 mandatory items** before enabling **`Submit for Inspection`**. Already-submitted packages keep their frozen checklist snapshot even if you edit checklists later.

**What should I do next?**  
Stay signed in as **Project Administrator** and open **`Zones & Analysis` → `Zone Registry & Map`** (Stage 7).

**Common mistakes**
- *Thinking you must add custom items for the demo to work:* You don't — inherited global standards are already active!
- *Uploading a `.webp`, `.heic`, or `.pdf`:* Rejected by backend image validation. Stick to JPEG or PNG.

**Checkpoint**
- [ ] Confirmed `3 active` mandatory checklist items for `Road Cutting` and `Road Restoration`.

---

## 16. Stage 7 — Create Dynamic Zones

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Creating and activating a geographic work zone (`Sector A — OMR Corridor`) on the map. Work packages must reference an **`Active`** zone before contractors can reserve time on it.

**Which account should I use?**  
**Project Administrator**.

**Where should I go?**  
`Zones & Analysis → Zone Registry & Map` (`/projects/<projectId>/work-zones`).

![Active Dynamic Work Zone rendered on the Work-Zone Boundary Map](./assets/09-work-zones.png)

**What should I click?**
1. Confirm **`Zone mode view:`** shows **`Dynamic Zones`** (matching **`ACTIVE MODE: DYNAMIC`**).
2. Click **`Draw new draft zone`**. The **`Create Draft Work Zone`** panel opens.
3. Choose **one** of two ways to create the polygon shape:
   - **Map drawing (visual):** Click the polygon draw tool on the Leaflet map, click 3 or more corner points around a stretch of road (note: clicking over an existing polygon works cleanly — it places vertices instead of cancelling your draft!), then click back on the **first vertex** (or click Finish) to close the shape.
   - **Keyboard / GeoJSON fallback (exact & fast for repeatable demos):** Expand **`Keyboard / GeoJSON polygon input fallback`** and paste the exact WGS84 `[longitude, latitude]` polygon below.
4. Click **`Work-zone name *`** and enter `Sector A — OMR Corridor`.
5. Click **`Save draft zone`**.
6. In **`Project Work Zones (1)`**, make sure `Sector A — OMR Corridor` is selected. Notice it starts in **`Draft`** status (you can still click **`Edit draft boundary`** if you want to reshape it).
7. Click **`Activate zone`**.
8. In the **`Transition Work Zone to ACTIVE?`** dialog, click **`Confirm ACTIVE`**.

**What values should I enter?**

| Field | Example value | Explanation |
|---|---|---|
| `Work-zone name *` | `Sector A — OMR Corridor` | Clear operational corridor name |
| `GeoJSON Polygon or MultiPolygon` *(fallback)* | `{"type":"Polygon","coordinates":[[[80.245,13.060],[80.252,13.060],[80.252,13.065],[80.245,13.065],[80.245,13.060]]]}` | Closed ring in `[longitude, latitude]` order (Chennai/OMR). Saved server-side as a valid `MultiPolygon` in SRID 4326. |

**What should I see after clicking?**
- After saving draft: banner `Saved draft work zone 'Sector A — OMR Corridor'.` and toast `Draft work zone saved`.
- Activation dialog warns: `Activating 'Sector A — OMR Corridor' freezes its geometry and makes it available for project work scheduling.`
- After clicking `Confirm ACTIVE`: banner `Work zone 'Sector A — OMR Corridor' transitioned to active.`, toast `Zone active`, badge **`Active`**, and the solid polygon rendered on the map!
- You will also see a contextual **`Analyze Selected Zone`** button that opens **`Spatial Analysis`** pre-filtered to this zone.

**What does this mean?**  
Once a zone is **`Active`**, its boundary is **immutable (frozen)** so historical reservations and inspections stay trustworthy. To change a shape later, archive that zone and create a new draft.

**What should I do next?**  
- Optional: Read Stage 8 to learn about **Static Zones**.
- Otherwise, click **`Sign out`** and sign in as **Contractor Supervisor** for **Stage 9 — Request and Reserve Work**.

**Common mistakes**
- *Swapping latitude and longitude in GeoJSON:* GeoJSON always puts **`[longitude, latitude]`** first (`80.245, 13.060` — NOT `13.060, 80.245`).
- *Forgetting to close the GeoJSON ring:* The first and last coordinate pair must match identically.
- *Leaving a zone in `Draft`:* Draft zones cannot be reserved! Always click **`Activate zone`** → **`Confirm ACTIVE`**.
- *Cancelling your draft by mistake:* Avoid clicking `Cancel` before `Save draft zone`; if you have unsaved edits, InfraPulse prompts before discarding them.

**Checkpoint**
- [ ] `Sector A — OMR Corridor` appears with badge **`Active`** on the map and in `Project Work Zones (1)`.

---

## 17. Stage 8 — Register Static Zones (Optional Demonstration)

> **Status:** `CODE VERIFIED` *(Not executed in this browser run so the live walkthrough project stayed in Dynamic mode with clean screenshots; all field/button labels below were verified directly in `StaticZoneFormPanel.tsx`, `ProjectZoneModeControl.tsx`, and `WorkZonesPage.tsx`.)*

**What are we doing?**  
Understanding how InfraPulse supports **predefined, fixed geographic zones** (such as municipal wards, grid cells, or postal boundaries) alongside flexible Dynamic Zones.

**Which account should I use?**  
**Project Administrator**.

**Where should I go?**  
`Zones & Analysis → Zone Registry & Map` (`/projects/<projectId>/work-zones`) → toggle **`Zone mode view:`** to **`Static Zones`** *(pre-configuration works safely even while the project remains in `DYNAMIC` scheduling mode!)*.

**What should I click?**
1. In the Work-Zone toolbar, click **`Static Zones`** under **`Zone mode view:`**.
   - *Tip:* Switching the *view* lets you pre-configure Static Zones **without** changing the project's active scheduling mode. (Changing the *active scheduling mode* happens separately via **`Zone Management Mode`** on `Project Overview`.)
2. Click **`Register static zone`**.
3. Fill in the static zone metadata and predefined polygon (you can paste GeoJSON or use the map helper).
4. Click **`Register static zone`** (submit button).
5. Use **`Activate static zone`** / **`Deactivate static zone`** to control scheduling availability.
6. Switch **`Zone mode view:`** back to **`Dynamic Zones`** when returning to the main demo.

**What values should I enter?**

| Field | Example value | Explanation |
|---|---|---|
| `Zone code *` | `WARD-04-N` | Short unique ward/sector identifier (max 64 chars) |
| `Pincode (optional)` | `600001` | Postal reference code (max 16 chars) |
| `Static zone name *` | `Fixed Sector Boundary A` | Descriptive sector name (max 200 chars) |
| `Locality (optional)` | `Sholinganallur` | Neighborhood/corridor reference |
| `Boundary source` | `Municipal GIS` | Provenance label (max 120 chars) |
| `Predefined GeoJSON Polygon / MultiPolygon *` | `{"type":"Polygon","coordinates":[[[80.24,13.06],[80.245,13.06],[80.245,13.063],[80.24,13.063],[80.24,13.06]]]}` | Fixed boundary in WGS84 `[lon, lat]` |

**What should I see after clicking?**
- Toast: `Static zone registered`.
- Banner explains: `Pre-configuring Static Zones while project remains in DYNAMIC mode. Registered static boundaries stay locked and will activate for scheduling once the project switches to STATIC mode.`

**What does this mean?**  
Switching a project between `Dynamic Zones` and `Static Zones` **never deletes** existing zones or historical work packages — InfraPulse validates the switch first and preserves cross-mode records safely.

**What should I do next?**  
Keep your main demo project in **`DYNAMIC`** mode, sign out, and sign in as **Contractor Supervisor** (Stage 9).

**Common mistakes**
- *Confusing "Zone mode view" (map filter) with "Zone Management Mode" (project setting):* Only the **`Zone Management Mode`** toggle on `Project Overview` changes which mode new work packages book against.

**Checkpoint**
- [ ] You understand when to use Dynamic vs Static Zones without leaving the demo project stuck in Static mode.

---

## 18. Stage 9 — Request and Reserve Work

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Submitting **Work Package 1 (`WP-GUIDE-CUT-001`)** as the Contractor Supervisor, checking availability first, and confirming a non-conflicting reservation on `Sector A — OMR Corridor`.

**Which account should I use?**  
**Contractor Supervisor**.

**Where should I go?**  
`Login → Schedule & Requests (/) → Work & Schedule` (`/projects/<projectId>/coordination`).

**What should I click?**
1. Sign out of Project Administrator and sign in as your **Contractor Supervisor**.
2. Confirm your landing page heading says **`Schedule & Requests`**.
3. Open **`Work & Schedule`** (the Coordination Hub).
4. Click **`+ Request Work`**. The **`Request Work Slot`** dialog opens.
5. Fill in the WP-1 fields from the table below.
6. Click **`Check availability`** first *(this is an advisory preview — nothing is saved yet!)*.
7. Read the green preview box: **`Availability Preview — Clear`**.
8. Click **`Create work package`** to save the work package AND atomically lock its reservation inside a database transaction.

**What values should I enter (Work Package 1 — Happy Path)?**

| Field | Example value | Explanation |
|---|---|---|
| Title | `WP-GUIDE-CUT-001` | Recognizable work package identifier |
| Description | `Corridor road cutting for fiber duct trenching in Sector A.` | Short job scope |
| Work Zone | `Sector A — OMR Corridor` | Must be an `Active` zone |
| Activity | `Road Cutting` | Predecessor activity |
| Assigned Field Engineer | `<your-engineer-name>` | Engineer from your contractor who will do the work |
| Start (IST) | `Demo Day + 1`, `09:00` *(e.g. `2026-12-20T09:00`)* | Entered in `Asia/Kolkata` (IST); stored in UTC |
| End (IST) | `Demo Day + 1`, `13:00` *(e.g. `2026-12-20T13:00`)* | Must be after Start time |

**What should I see after clicking?**
- After `Check availability`: `ADVISORY PREVIEW · CLEAR (NOT PERSISTED)` / `Availability Preview — Clear` showing `Proposed IST Window`.
- After `Create work package`: **`OUTCOME: CLEAR · NO CONFLICTS DETECTED` / `Reservation Confirmed`**, showing:
  - Work Package Status: **`[READY] Ready to start`** *(because WP-1 has no blocking prerequisites yet!)*
  - Reservation Status: **`[HELD] CONFIRMED`**

**What does this mean?**  
The contractor has officially booked `Sector A — OMR Corridor` from `09:00` to `13:00 IST` on `Demo Day + 1`. Even if two people click Submit at the exact same millisecond, InfraPulse uses a PostgreSQL advisory transaction lock to prevent double-booking.

**What should I do next?**  
Stay signed in as **Contractor Supervisor** and demonstrate conflict recovery on **WP-2** (Stage 10).

**Common mistakes**
- *Treating `Check availability` as a saved booking:* It is strictly an advisory preview. Always click **`Create work package`** to actually reserve the slot.
- *Entering a past or inverted time window:* End time must be strictly after Start time.

**Checkpoint**
- [ ] `WP-GUIDE-CUT-001` shows **`Ready to start`** and **`Work Packages (1)` / `Reservations (1)`**.

---

## 19. Stage 10 — Recover From a Reservation Conflict

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Deliberately submitting **Work Package 2 (`WP-GUIDE-RESTORE-002`)** at an **overlapping conflicting time**, watching InfraPulse block the reservation while keeping the request safely saved, and then **recovering that exact same work package** using **`Reserve Slot`** with zero duplicates!

**Which account should I use?**  
**Contractor Supervisor**.

**Where should I go?**  
`Work & Schedule` (`/projects/<projectId>/coordination`).

![Work & Reservations Register showing both reserved work packages with no duplicates](./assets/10-coordination-hub.png)

**What should I click?**

**Part A — Trigger the deliberate conflict:**
1. Click **`+ Request Work`**.
2. Fill in **WP-2** with a time window that **overlaps WP-1** (`10:00` to `14:00` on `Demo Day + 1`).
3. Click **`Check availability`**. Read the exact 3-part conflict explanation!
4. Click **`Create work package`** anyway to see how the backend safely handles a conflicted submission.

**What values should I enter (Step 1 — Conflicting Attempt)?**

| Field | Example value | Explanation |
|---|---|---|
| Title | `WP-GUIDE-RESTORE-002` | Follow-on road restoration package |
| Description | `Final asphalt surface restoration after trenching and inspection.` | Scope summary |
| Work Zone | `Sector A — OMR Corridor` | Same corridor as WP-1 |
| Activity | `Road Restoration` | `INCOMPATIBLE` with `Road Cutting` |
| Assigned Field Engineer | `<your-engineer-name>` | Same contractor's engineer |
| Start (IST) | `Demo Day + 1`, `10:00` | Overlaps WP-1 (`09:00–13:00`)! |
| End (IST) | `Demo Day + 1`, `14:00` | Overlaps WP-1! |

**What should I see after Part A?**
- **Conflict preview:** `RESERVATION CONFLICT (PREVIEW)` explaining all **3 conflict checks**:
  1. `Spatial Intersection`: `Sector A — OMR Corridor` intersects `Sector A — OMR Corridor`.
  2. `Time-Window Overlap (IST)`: overlaps `09:00–13:00 IST`.
  3. `Activity Compatibility`: `Road Restoration ↔ Road Cutting · Rule: Incompatible (cannot overlap)` plus your exact rationale from Stage 5!
- **After `Create work package`:** `RESERVATION CONFLICT` — **`Work request was saved without a confirmed reservation because 1 competing reservation triggered the coordination conflict predicate.`**
  - WP-2 status: **`[PENDING] Requested`**
  - Reservation status: **`Not reserved (blocked by conflict)`**
  - Counts: **`Work Packages (2)`**, **`Reservations (1)`**.

**Part B — Recover the existing WP-2 using `Reserve Slot` (no duplicate!):**
5. Find `WP-GUIDE-RESTORE-002` (`Requested`) in the **`Work Packages`** register.
6. Click **`Reserve Slot`** on that row. The **`Reserve Slot for Work Package`** dialog opens (subtitle: *`Choose a non-conflicting schedule window to confirm this existing request without creating a duplicate work package.`*).
7. Change **`Planned start (IST) *`** to `Demo Day + 2`, `09:00` *(e.g. `2026-12-21T09:00`)*.
8. Change **`Planned end (IST) *`** to `Demo Day + 2`, `13:00` *(e.g. `2026-12-21T13:00`)*.
9. Click **`Check availability`** → confirm **`Availability Preview — Clear`**.
10. Click **`Confirm Slot Reservation`**.

**What should I see after Part B?**
- Banner: `Reservation confirmed for "WP-GUIDE-RESTORE-002" (<Demo Day + 2> 09:00:00 IST).`
- WP-2 retains its **exact same work-package ID** (zero duplicate created!).
- Counts now show **`Work Packages (2)`** and **`Reservations (2)`**. Both packages show **`Ready to start`** / **`Slot reserved`**.

**What does this mean?**  
Instead of forcing users to delete and recreate failed requests, InfraPulse preserves the rejected request in `Requested` state and lets you attach a valid reservation safely afterward.

**What should I do next?**  
Click **`Sign out`** and sign in as **Project Administrator** to add the mandatory dependency gate (Stage 11).

**Common mistakes**
- *Clicking `+ Request Work` a second time after a conflict:* That creates a duplicate work package! Always click **`Reserve Slot`** on the existing **`Requested`** row instead.

**Checkpoint**
- [ ] `Work Packages (2)` and `Reservations (2)` — no duplicate WP-2 created.

---

## 20. Stage 11 — Create and Configure Dependencies

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Even though `WP-GUIDE-RESTORE-002` now has a valid non-overlapping time slot on `Demo Day + 2`, **road restoration must never start until the road cutting package is inspected and Accepted**. Adding a mandatory dependency locks WP-2 into **`Blocked`** state automatically.

**Which account should I use?**  
**Project Administrator** *(only `PROJECT_ADMINISTRATOR` can add or remove dependencies).*

**Where should I go?**  
`Work & Schedule → click WP-GUIDE-RESTORE-002 → Planning tab` (`/projects/<projectId>/work-packages/<wp2Id>?tab=planning`).

![WP-2 Planning tab showing Blocked status and mandatory dependency gate](./assets/11-work-package-planning.png)

**What should I click?**
1. Sign out of Contractor Supervisor and sign in as **Project Administrator**.
2. Open **`Work & Schedule`**, click **`WP-GUIDE-RESTORE-002`**, and select the **`Planning`** tab.
3. Scroll to **`Add Prerequisite Work Package`**.
4. In **`Prerequisite package *`**, select **`WP-GUIDE-CUT-001 (Ready to start)`**.
5. Keep **`Mandatory acceptance gate before work can start`** **checked**.
6. Click **`Add prerequisite`**. *(Note: there is no extra confirmation dialog — it applies immediately.)*

**What values should I enter?**

| Field | Example value | Explanation |
|---|---|---|
| `Prerequisite package *` | `WP-GUIDE-CUT-001 (Ready to start)` | Work that must finish & be accepted first |
| `Mandatory acceptance gate before work can start` | Checked | Enforces hard block until `Accepted` |

**What should I see after clicking?**
- Top status badge flips from `Ready to start` to **`Blocked`**.
- Header blocking banner: `Blocked: Waiting for WP-GUIDE-CUT-001 to be accepted before work can start.`
- Section banner: `Added prerequisite 'WP-GUIDE-CUT-001'. Readiness: BLOCKED.`
- Readiness metrics:
  - `Readiness Status`: **`Blocked`**
  - `Reservation Slot`: **`Confirmed`** *(Notice! Reservation stays intact!)*
  - `Start Eligibility`: **`Waiting on 1 mandatory prerequisite`**
  - `Prerequisites Completed`: **`0 of 1`**
- Under `Direct Predecessors (1)`: `WP-GUIDE-CUT-001` — `Mandatory gate · Blocking start` (with `Remove prerequisite` button).

**What does this mean?**  
**A Reservation is NOT the same as Readiness!** WP-2 keeps its reserved time slot on the map, but InfraPulse forbids starting work until a Quality Inspector marks WP-1 **`Accepted`**. (InfraPulse also blocks self-dependencies and circular dependency loops like `A → B → A` automatically.)

**What should I do next?**  
Click **`Sign out`** and sign in as **Field Engineer** to execute WP-1 (Stage 12).

**Common mistakes**
- *Adding the dependency on the wrong package:* Open the **successor** (`WP-GUIDE-RESTORE-002`) and pick the **predecessor** (`WP-GUIDE-CUT-001`).
- *Unchecking `Mandatory acceptance gate`:* If unchecked, WP-2 won't be blocked!

**Checkpoint**
- [ ] `WP-GUIDE-RESTORE-002` shows **`Blocked`**, `Reservation Slot: Confirmed`, and `Prerequisites Completed: 0 of 1`.

---

## 21. Stage 12 — Field Engineer Executes Work

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Seeing the Field Engineer's task list (`WP-1` ready, `WP-2` blocked), starting work on `WP-GUIDE-CUT-001`, and marking field execution completed so evidence upload unlocks.

**Which account should I use?**  
**Field Engineer** *(specifically the assigned engineer on WP-1)*.

**Where should I go?**  
`Login → My Tasks (/) → WP-GUIDE-CUT-001`.

![Field Engineer My Tasks showing WP-1 Ready to start and WP-2 Blocked](./assets/12-my-tasks.png)

**What should I click?**
1. Sign out of Project Administrator and sign in as your **Field Engineer**.
2. Confirm you land on **`My Tasks`**. Notice the two packages:
   - **`WP-GUIDE-CUT-001`** (`Ready to start`) — has **`Start Work`**, **`Open`**, **`View zone`**.
   - **`WP-GUIDE-RESTORE-002`** (`Blocked`) — has **`View Blocker`**, **`View zone`** (no `Start Work` button!).
3. Click **`Start Work`** on `WP-GUIDE-CUT-001`.
4. Confirm its status changes to **`In progress`** (toast: `Task updated · Work started. Execution is now in progress.`).
5. Click **`Open`** on `WP-GUIDE-CUT-001` to enter its Work-Package Workspace.
6. Simulate completing the road-cutting work on site, then click **`Mark Work Completed`**.

**What values should I enter?**  
No form inputs — just state transition actions.

**What should I see after clicking?**
- Status changes to **`Evidence needed`** (`EVIDENCE_PENDING`).
- Banner: **`Work marked completed. Upload required completion photos under Evidence.`**

**What does this mean?**  
The physical work is marked finished by the engineer, **not** accepted by the project yet. Photo evidence must now be uploaded and inspected before acceptance can happen.

**What should I do next?**  
Stay signed in as **Field Engineer** and click the **`Evidence`** tab inside `WP-GUIDE-CUT-001` (Stage 13).

**Common mistakes**
- *Trying to start `WP-GUIDE-RESTORE-002` while blocked:* InfraPulse hides `Start Work` and blocks backend start calls until `WP-GUIDE-CUT-001` is `Accepted`.
- *Wrong Field Engineer logged in:* Only the **assigned** Field Engineer can start, complete, or upload evidence for that package.

**Checkpoint**
- [ ] `WP-GUIDE-CUT-001` status badge reads **`Evidence needed`**.

---

## 22. Stage 13 — Capture and Submit Evidence

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Uploading one valid photograph for each of the **3 mandatory checklist items** on `WP-GUIDE-CUT-001`, intentionally uploading a missing-protection photo on Item 2 so we can practice the **rework cycle** later, and clicking **`Submit for Inspection`**.

**Which account should I use?**  
**Field Engineer** *(assigned to WP-1)*.

**Where should I go?**  
`WP-GUIDE-CUT-001 → Evidence tab` (`/projects/<projectId>/work-packages/<wp1Id>?tab=evidence`).

![Evidence tab showing 3 of 3 uploaded photos, locked snapshot, and live AI Advisory badges](./assets/13-field-engineer-evidence.png)

**What should I click?**
1. For **Item 1 (`Pre-Cut Corridor Markout`)**:
   - Click **`Capture / Upload photo`**.
   - Select **`Upload Existing Photo`** *(mobile field teams can also use **`Take Photo`** for in-app rear camera capture)*.
   - Pick `06_trench_protected.png` using the file input (`Select JPEG or PNG photo for Pre-Cut Corridor Markout`).
   - Verify the preview and click **`Upload`**.
2. Repeat for **Item 2 (`Active Excavation & Shoring Safety`)**:
   - Upload **`07_trench_missing_protection.png`** *(deliberate synthetic defect photo for the rework demo!)*.
   - Click **`Upload`**.
3. Repeat for **Item 3 (`Completed Trench Depth & Geometry`)**:
   - Upload `06_trench_protected.png`.
   - Click **`Upload`**.
4. Confirm the progress card shows **`Mandatory Checklist Progress: 3/3 complete (100%)`** and **`Evidence requirements complete — 3 of 3 mandatory`**.
5. Click **`Submit for Inspection`**. *(Submits directly — no extra confirmation modal.)*
6. Wait ~8–12 seconds if AI screening is enabled to watch the advisory status badges update automatically!

**What values should I enter?**

| Checklist Item | Synthetic Demo Image | Why |
|---|---|---|
| `1. Pre-Cut Corridor Markout` | `06_trench_protected.png` | Synthetic clean markout/corridor image |
| `2. Active Excavation & Shoring Safety` | `07_trench_missing_protection.png` | Intentional missing-protection defect for Rework demo |
| `3. Completed Trench Depth & Geometry` | `06_trench_protected.png` | Synthetic excavation image |

*(If you run on a browser that asks for GPS permission, allowing it records location provenance for geofence checking; skipping/denying it still lets the upload succeed as `Location skipped`.)*

**What should I see after clicking?**
- After each upload: `Stored <filename> (1672×941 px, 3.05 MB) in private storage. Location: Location skipped (No device location recorded).`
- After `Submit for Inspection`:
  - Header status badge updates to **`Awaiting inspection`**.
  - Banner: **`Submission #1 locked. Work package is now UNDER_INSPECTION and awaiting Quality Inspector review. Advisory AI screening queued in background.`** *(when AI is enabled)*.
  - Progress card switches to **`LOCKED SUBMISSION SNAPSHOT`** (`Submission #1 · SUBMITTED`).
  - Read-only notice: **`Submitted for Quality Inspector review. Photos remain read-only during inspection; no automated QA approval has occurred.`**
- **Draft safety tip:** If you select a photo in the picker and try to switch tabs before clicking `Upload`, InfraPulse warns you so you don't accidentally lose your unsaved photo draft. If a network drop happens during upload, the draft stays in memory with a **`Retry upload`** action.

**What does this mean?**  
The photos are permanently stored in private SeaweedFS object storage with EXIF stripped and SHA-256 checksums recorded, locked to `Submission #1`. Nobody can swap or delete photos while the Quality Inspector is reviewing them.

**What should I do next?**  
Check the AI advisory badge on the Evidence tab (Stage 14), then click **`Sign out`** and sign in as **Quality Inspector** (Stage 15).

**Common mistakes**
- *Clicking `Submit for Inspection` while disabled:* Check the progress bar — it stays disabled until **all 3 mandatory items** have at least 1 uploaded photo (`3/3 complete`).
- *Uploading a photo larger than 10 MB or wrong format (PDF/HEIC/WebP):* Use JPEG or PNG under 10 MB.
- *Expecting `Submit for Inspection` to approve the work:* Submission only sends the locked proof to the Quality Inspector.

**Checkpoint**
- [ ] Header shows **`Awaiting inspection`**.
- [ ] Progress card shows **`LOCKED SUBMISSION SNAPSHOT`** (`Submission #1 · SUBMITTED`).

---

## 23. Stage 14 — AI Visual Screening

> **Status:** `BROWSER VERIFIED` *(Live Google Gemini Decision 2 screening executed against the synthetic `AI-01-9` excavation photos in this environment; note repository defaults keep `AI_INSPECTION_ENABLED=false` unless turned on in `.env`.)*

**What are we doing?**  
Understanding how InfraPulse runs optional, **strictly advisory** AI visual screening on submitted photographs, and how to read its findings without mistaking them for an approval or rejection.

**Which account should I use?**  
- **Field Engineer / Contractor Supervisor:** Read-only viewing of advisory badges and expanded findings.
- **Quality Inspector / Project Administrator:** View findings **and** can click **`Run AI Screening`** to explicitly re-screen a photograph.

**Where should I go?**  
Either the **`Evidence`** tab (click **`AI screening`** beside a photo) OR the **`Inspection`** tab inside `WP-GUIDE-CUT-001` (right-hand **`AI VISUAL SCREENING`** dashed Slate Indigo panel).

![Live Google Gemini Decision 2 advisory screening panel showing non-binding findings](./assets/14-ai-screening.png)

**What triggers AI screening?**
- **Automatic on submission:** Whenever `AI_INSPECTION_ENABLED=true`, clicking **`Submit for Inspection`** queues background screening for every uploaded photograph linked to visual criteria under policy `2026-12-v2`.
- **Manual re-screening:** Only `Quality Inspector` or `Project Administrator` can click **`Run AI Screening`** for an explicit re-run (previous runs stay preserved in history and marked `Superseded`).
- **When AI is disabled (`AI_INSPECTION_ENABLED=false`):** Screening does not run, badges do not claim "clean / no defects", and the Quality Inspector reviews the photos directly.

**Exact live results observed on `WP-GUIDE-CUT-001` Submission #1:**
- `1. Pre-Cut Corridor Markout` (`06_trench_protected.png`): **`AI Advisory: 1 issue flagged`**
- `2. Active Excavation & Shoring Safety` (`07_trench_missing_protection.png`): **`AI Advisory: 4 issues flagged`**:
  - `Visible Perimeter Barriers & Cones` — `VISIBLE_ISSUE` (`97.8%` non-calibrated choice probability)
  - `Visible Trench Wall Shoring or Benching` — `VISIBLE_ISSUE` (`95.5%`)
  - `Visible Excavated Spoil Edge Placement` — `VISIBLE_ISSUE` (`93.9%`)
  - `Visible Excavation Hazard Signage or Caution Tape` — `VISIBLE_ISSUE` (`95.0%`)
- `3. Completed Trench Depth & Geometry` (`06_trench_protected.png`): **`AI Advisory: 1 issue flagged`**

**How to read the AI panel correctly:**
- Look for the dashed border and badge: **`AI ADVISORY — NON-BINDING`**.
- Read the exact disclaimer inside the panel: **`AI-generated visual findings are advisory only. Final quality acceptance or rejection must be determined by an authorized human Quality Inspector.`**
- Understand the confidence note: **`Model confidence (non-calibrated): ... · Gemini selected-option choice probability — model-specific, not comparable to engineering accuracy or other model scales`**.
- **If AI fails or stays `PENDING`:** Screening failure **never** means "clean / no defect detected"! The inspector still reviews the original photo manually.

**What should I do next?**  
Keep reading the Quality Inspector review workflow in **Stage 15**!

**Common mistakes**
- *Telling evaluators "AI approved the trench" or "AI is 97.8% accurate":* **Never say that!** It is a non-calibrated single-choice model score on one visual check, and AI **cannot** approve or reject work.
- *Assuming every flagged issue is definitely a defect (or zero flags means safe):* Always verify directly against the photograph.

**Checkpoint**
- [ ] You can explain in one sentence why AI screening is **advisory only** and why the **Quality Inspector** owns the final decision.

---

## 24. Stage 15 — Quality Inspector Reviews Evidence

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Signing in as the independent **Quality Inspector**, opening the oldest pending submission from **`Pending Inspections`**, inspecting all 3 submitted photographs, checking geofence/technical details and advisory AI findings, and understanding the Human Inspection Decision panel.

**Which account should I use?**  
**Quality Inspector**.

**Where should I go?**  
`Login → Pending Inspections (/) → Review Inspection` (`/projects/<projectId>/work-packages/<wp1Id>?tab=inspection`).

**What should I click?**
1. Click **`Sign out`** and sign in as your **Quality Inspector**.
2. Confirm you land on **`Pending Inspections`**.
   - KPIs under `Inspection workload`: `Awaiting inspection: 1`, `Corrections required: 0`, `Accepted: 0`.
   - Queue tabs: `Awaiting inspection (1)`, `Corrections required (0)`, `Accepted (0)`, `All packages (2)`.
3. Click **`Review Inspection`** on `WP-GUIDE-CUT-001`.
4. Confirm you open on the **`Inspection`** tab.
5. Click through the photo slides using **`Next photo` / `Previous photo`** or the numbered buttons:
   - `1. Pre-Cut Corridor Markout · AI: 1 issue`
   - `2. Active Excavation & Shoring Safety · AI: 4 issues`
   - `3. Completed Trench Depth & Geometry · AI: 1 issue`
6. *(Optional)* Expand **`Technical details (Dimensions, SHA-256 & Uploader)`** to show evaluators the tamper-evident hash, dimensions, and uploader metadata.
7. Look at the **`HUMAN INSPECTION DECISION` (`Quality Inspector Authority`)** panel on the right:
   - Notice **neither radio option is preselected!** This prevents accidental rubber-stamping.
   - Option 1: **`Accept completed work`** — *Irreversible sign-off: marks contractor work accepted, locks the audit record, and unblocks downstream dependent packages.*
   - Option 2: **`Request corrections`** — *Returns package for field rework and requires fresh submission evidence.*
   - Notice **`Record inspection decision`** stays **disabled** until you intentionally choose an outcome.

**What values should I enter?**  
In this inspection, don't accept yet — move to **Stage 16** to demonstrate the complete **Rework and Resubmission** cycle!

**What does this mean?**  
The Quality Inspector has sole legal/operational authority over the project's final quality ledger. Even when AI raises 4 warnings (or 0 warnings), the inspector must intentionally choose the decision.

**What should I do next?**  
Stay signed in as **Quality Inspector** on `WP-GUIDE-CUT-001` **`Inspection`** tab and record **`Request corrections`** (Stage 16).

**Common mistakes**
- *Trying to click `Record inspection decision` before picking a radio button:* Disabled by design until you explicitly select `Accept completed work` or `Request corrections`.
- *Looking for decision buttons as Project Admin or Field Engineer:* Hidden and blocked with `403` on the backend for every role except `QUALITY_INSPECTOR`.

**Checkpoint**
- [ ] You inspected all 3 submitted photographs and located the **`HUMAN INSPECTION DECISION`** panel.

---

## 25. Stage 16 — Rework and Resubmission

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Running a complete, realistic **rework loop**:
1. Quality Inspector rejects `Submission #1` using **`Request corrections`** with a clear reason.
2. Field Engineer sees the reason on `My Tasks`, clicks **`Reopen for Rework`**, uploads fresh corrected photographs as **`Submission #2`**, and resubmits.
*(Notice how InfraPulse preserves `Submission #1` forever as `Superseded` — nothing is overwritten or erased!)*

### Part A — Quality Inspector Requests Corrections

**Which account should I use?** **Quality Inspector**.  
**Where should I go?** `WP-GUIDE-CUT-001 → Inspection tab`.

![Quality Inspector recording Request corrections decision and permanent rework ledger](./assets/15-human-inspection.png)

**What should I click?**
1. Select the **`Request corrections`** radio button.
2. Notice the required field **`Rework Reason / Defect Findings (Required)`** appears! Type the exact reason below.
3. Click **`Record inspection decision`**.
4. In the **`Confirm Quality Inspection Decision`** dialog, verify the summary and click **`Confirm Decision`**.

**What values should I enter?**

| Field | Example value | Explanation |
|---|---|---|
| Decision radio | `Request corrections` | Returns package for rework |
| `Rework Reason / Defect Findings (Required)` | `Barricades, cones, hazard signage, and trench edge shoring are visibly missing in the Active Excavation & Shoring Safety photograph. Install perimeter protection and resubmit fresh photographs.` | One clear corrective action per line; shown to Field Engineer |

**What should I see after clicking?**
- Header badge becomes **`Corrections required`**.
- Header banner displays your exact rework reason.
- Submission cycle pill reads: `Submission #1 · Submitted · Corrections required`.
- Decision ledger shows **`REJECTED · REWORK_REQUIRED`** with timestamp, inspector name, evidence count (`3`), and rework reasons.
- *Important note:* InfraPulse records rework reasons at the **package/submission level** (not attached to one single photo coordinate), so always mention which photo/item needs attention inside your text!

### Part B — Field Engineer Reopens, Uploads Fresh Photos & Resubmits (`Submission #2`)

**Which account should I use?** **Field Engineer**.  
**Where should I go?** `Sign out → Sign in as Field Engineer → My Tasks (/) → Review Corrections`.

![Evidence tab showing Submission #2 locked snapshot superseding Submission #1](./assets/16-rework-cycle.png)

**What should I click?**
1. Sign out of Quality Inspector and sign in as your **Field Engineer**.
2. On **`My Tasks`**, notice the KPI **`Corrections required: 1`** and the feedback line under `WP-GUIDE-CUT-001`: `Inspector correction (<inspector-name>): Barricades, cones, hazard signage...`.
3. Click **`Review Corrections`** (opens `WP-GUIDE-CUT-001` **`Evidence`** tab).
4. Click **`Reopen for Rework`**.
5. In the **`Confirm Reopen for Rework`** dialog:
   - Read that reopening marks `Submission #1` as `SUPERSEDED` while keeping its photos & decision in history.
   - Check the mandatory checkbox: **`I have reviewed the Quality Inspector's rework reasons and corrective defects.`**
   - *(Optional)* Add a note in **`Corrective Action Note (Optional)`**.
   - Click **`Confirm & Create New Submission`**.
6. Verify **`Submission #2 (resubmission replacing Submission #1) · DRAFT`** opens at **`0/3 complete (0%)`**.
7. Upload 3 fresh photographs:
   - `1. Pre-Cut Corridor Markout`: `06_trench_protected.png`
   - `2. Active Excavation & Shoring Safety`: **`08_trench_barricades.png`** *(corrected barricade protection!)*
   - `3. Completed Trench Depth & Geometry`: `06_trench_protected.png`
8. Click **`Submit for Inspection`**.
9. Wait ~8–12 seconds if AI screening is enabled.

**What should I see after clicking?**
- Reopen banner: `Reopened for rework. New Submission #2 created (ID: <uuid>), superseding Submission #1. Upload fresh photos below.`
- Submit banner: `Submission #2 locked. Work package is now UNDER_INSPECTION and awaiting Quality Inspector review. Advisory AI screening queued in background.`
- **Observed live AI result on `08_trench_barricades.png`:** `AI Advisory: 2 issues flagged` *(down from 4 issues on the missing-protection image — a great real-world demonstration showing AI can still flag residual concerns, which is exactly why a human Quality Inspector must judge the final photo directly!).*

**What does this mean?**
- **Original submission (`Submission #1`):** First locked proof submitted by the contractor.
- **Superseded submission:** Once reopened for rework, `Submission #1` is frozen permanently as `Superseded` — it can never be deleted or edited.
- **New submission (`Submission #2`):** A fresh evidence cycle requiring new photos and a new Quality Inspector decision.

**What should I do next?**  
Click **`Sign out`** and sign in as **Quality Inspector** for **Stage 17 — Final Human Acceptance**.

**Common mistakes**
- *Trying to edit old photos in Submission #1:* Impossible — old submissions stay permanently locked. Always click **`Reopen for Rework`**.
- *Trying to click `Confirm & Create New Submission` without checking the acknowledgment box:* Button stays disabled until checked.

**Checkpoint**
- [ ] `Submission #2` is locked and `WP-GUIDE-CUT-001` is back in **`Awaiting inspection`**.

---

## 26. Stage 17 — Final Human Acceptance

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Signing back in as **Quality Inspector**, comparing `Submission #1` (superseded) and `Submission #2` (fresh), and recording the final, irreversible **`Accept completed work`** decision on `WP-GUIDE-CUT-001`.

**Which account should I use?**  
**Quality Inspector**.

**Where should I go?**  
`Login → Pending Inspections (/) → Review Inspection` (`/projects/<projectId>/work-packages/<wp1Id>?tab=inspection`).

![Accepted WP-1 Inspection tab showing Submission History, SIGNED ledger, and downstream unlock banner](./assets/17-accepted-work.png)

**What should I click?**
1. Sign out of Field Engineer and sign in as your **Quality Inspector**.
2. On **`Pending Inspections`**, click **`Review Inspection`** on `WP-GUIDE-CUT-001`.
3. Look at **`SUBMISSION HISTORY:`** near the top:
   - `Submission #1 · Superseded · Corrections required` *(click briefly to show evaluators the original defective photo is still preserved!)*
   - `Submission #2 · Submitted` *(switch back here before accepting!)*
4. Inspect the corrected barricade photograph (`08_trench_barricades.png`) and review any AI advisory notes.
5. Select the **`Accept completed work`** radio button.
6. Enter a clear closing remark in **`Inspection Remarks (Optional)`**.
7. Click **`Record inspection decision`**.
8. In **`Confirm Quality Inspection Decision`**, click **`Confirm Decision`**.

**What values should I enter?**

| Field | Example value | Explanation |
|---|---|---|
| Decision radio | `Accept completed work` | Irreversible final acceptance |
| `Inspection Remarks (Optional)` | `Perimeter barricades and warning controls verified directly against Submission #2 photographs. Accepted to unlock downstream restoration.` | Permanent signed note on the ledger |

**What should I see after clicking?**
- Header badge flips to Approval Pine **`Accepted`** (and a **`View Completion & History`** button appears).
- Banner confirms **both** acceptance **and** automatic dependency unlock:
  - `Decision recorded: ACCEPTED (DECISION_RECORDED) at <timestamp IST>.`
  - **`Downstream readiness updated: <wp2-id> → READY_TO_START`**
- **`HUMAN INSPECTION DECISION`** shows **`SIGNED · ACCEPTED`** and **`Chronological Decision History (2)`**:
  - `#1 · REWORK_REQUIRED` (Submission #1)
  - `#2 · ACCEPTED` (Submission #2)

**What does this mean?**  
`WP-GUIDE-CUT-001` is now permanently signed off by an authorized human Quality Inspector. Its audit record is locked, and every downstream package waiting on it is automatically unlocked!

**What should I do next?**  
Verify the unlocked follow-on package (**Stage 18**) and inspect project completion & archival (**Stage 19**).

**Common mistakes**
- *Forgetting acceptance is irreversible:* You cannot undo an `ACCEPTED` human decision. Inspect carefully before clicking **`Confirm Decision`**.
- *Looking at `Submission #1` while narrating Submission #2:* Always click the `Submission #2 · Submitted` pill before evaluating the new photos.

**Checkpoint**
- [ ] `WP-GUIDE-CUT-001` shows **`Accepted`** and **`Chronological Decision History (2)`**.

---

## 27. Stage 18 — Dependency Unlock

> **Status:** `BROWSER VERIFIED`

**What are we doing?**  
Confirming that accepting `WP-GUIDE-CUT-001` **automatically unlocked** `WP-GUIDE-RESTORE-002` from **`Blocked`** back to **`Ready to start`** — without anyone manually editing dependencies!

**Which account should I use?**  
**Quality Inspector**, **Project Administrator**, or **Field Engineer** *(all can read planning readiness)*.

**Where should I go?**  
`Work & Schedule → WP-GUIDE-RESTORE-002 → Planning tab` (`/projects/<projectId>/work-packages/<wp2Id>?tab=planning`).

**What should I click?**
1. Open **`Work & Schedule`**.
2. Notice `WP-GUIDE-CUT-001` now shows **`Accepted`** and `WP-GUIDE-RESTORE-002` now shows **`Ready to start`**.
3. Click **`WP-GUIDE-RESTORE-002`** and select the **`Planning`** tab.

**What values should I enter?**  
None — this is a verification step.

**What should I see after clicking?**
- Top status badge: **`Ready to start`** (no longer `Blocked`!).
- `Prerequisites & Readiness`:
  - `Readiness Status`: **`Ready to start`**
  - `Reservation Slot`: **`Confirmed`**
  - `Start Eligibility`: **`Ready to start`**
  - `Prerequisites Completed`: **`1 of 1`**
- `Dependency Impact Graph` (`Ancestors: 1 · Descendants: 0`):
  - Upstream Ancestor: `WP-GUIDE-CUT-001` **`Accepted`**
  - Selected Work Package: `WP-GUIDE-RESTORE-002` **`Ready to start`**
  - Directed Link: `WP-GUIDE-CUT-001 → WP-GUIDE-RESTORE-002 (Mandatory gate)`

**What does this mean?**  
The Field Engineer can now repeat Stages 12–17 on `WP-GUIDE-RESTORE-002` using the `Road Restoration` synthetic photos (`02_road_potholes.png`, `01_road_complete.png`, `wide_angle_view.png`) to complete the entire corridor!

**What should I do next?**  
Sign out and sign in as **Project Administrator** to inspect Project Completion Progress and the Archive Guard (**Stage 19**).

**Common mistakes**
- *Manually deleting the dependency to unblock WP-2:* Never delete the mandatory dependency! Accept the predecessor properly so the audit record stays truthful.

**Checkpoint**
- [ ] `WP-GUIDE-RESTORE-002` shows **`Ready to start`** and **`Prerequisites Completed: 1 of 1`**.

---

## 28. Stage 19 — Project Completion and Archival

> **Status:** `BROWSER VERIFIED` *(Completion progress bar at `50%` and live `Archive Project?` blocker guard verified directly; actual archival transition to `Archived` was not triggered on `OMR Guide Demo` in the UI because `WP-GUIDE-RESTORE-002` remained intentionally open to demonstrate the guard.)*

**What are we doing?**  
Checking overall project acceptance progress on **`Project Overview`** and verifying how InfraPulse **protects open work from accidental archival**.

**Which account should I use?**  
**Project Administrator** *(or **Platform Administrator** from `/platform-admin`)*.

**Where should I go?**  
`Login → Project Overview` (`/projects/<projectId>`).

![Project Overview showing 1 of 2 (50%) Accepted work packages progress bar and Archive project control](./assets/18-project-completion.png)

**What should I click?**
1. Sign in as **Project Administrator** and open **`Overview`** on `OMR Guide Demo (<SUFFIX>)`.
2. Read the five KPI cards — especially **`Accepted work packages`**.
3. Under **`Project Administration`**, click **`Archive project`** to inspect the archival eligibility check.
4. Read the **`Archive Project?`** dialog carefully:
   - While `WP-GUIDE-RESTORE-002` is still open, InfraPulse displays **`Archival blockers currently active`**.
5. Click **`Cancel`** *(do **not** delete open work just to force archival!)*.

**How is Project Completion calculated?**
- Formula: `Accepted work packages ÷ Active work packages (excludes CANCELLED)`, rounded to the nearest whole percentage (`0%` if no active packages exist).
- In this walkthrough: `1 accepted ÷ 2 active` = **`50%`**, shown visually as **`1 / 2 (50%)`** with caption **`1 of 2 active accepted`**.

**What should I see inside `Archive Project?` while work remains open?**
- Heading: **`Archive Project?`**
- Body: *`Archiving OMR Guide Demo (<SUFFIX>) transitions the project to read-only status while preserving all historical memberships, contractor associations, work records, and audit events. Archiving succeeds only when no open work packages or confirmed reservations remain.`*
- Blocker box:
  - **`Archival blockers currently active`**
  - Lists open work packages (e.g., `WP-GUIDE-RESTORE-002` — `Ready to start`)
  - Lists active confirmed reservations (e.g., `Active confirmed reservations: 1 (Sector A — OMR Corridor · <Demo Day + 2> 09:00:00 IST)`)
- Buttons: **`Cancel`**, **`Confirm archive`** *(if clicked while blockers remain, the backend rejects with `409 PROJECT_HAS_ACTIVE_WORK` and displays the inline error)*.

**When IS a project eligible to archive?**
- **Every** non-cancelled work package has reached **`Accepted`** (so completion progress reads **`100%`**), **AND**
- **Zero** confirmed reservations remain on open work packages.
- At that point, clicking **`Archive project`** → **`Confirm archive`** transitions the project cleanly to **`Archived`** (read-only historical record).

**Clear distinction (say this to evaluators!):**
- **Work-package acceptance** = one job signed off by a Quality Inspector.
- **Project completion (`100%`)** = all active work packages accepted.
- **Project archival (`Archived`)** = locking the finished project as a read-only permanent record.

**What should I do next?**  
- To finish your demo corridor completely: complete & accept `WP-GUIDE-RESTORE-002` (Stages 12–17), verify **`2 / 2 (100%)`**, then archive if desired.
- You can also open the **`Audit`** tab (`/projects/<projectId>/audit`) as Project Admin or Quality Inspector to show the complete chronological trail!

**Common mistakes**
- *Assuming `100% Accepted` automatically archives the project:* It doesn't — archiving is always an explicit admin decision.
- *Trying to archive with open packages:* Backend refuses with `409` while open work or confirmed reservations exist.

**Checkpoint**
- [ ] You understand the `Accepted work packages` KPI (`1 / 2 (50%)`) and saw the live `Archive Project?` blocker dialog.

---

## 29. Troubleshooting Guide

| Problem | What it means | How to resolve |
|---|---|---|
| User cannot log in | Invalid password, deactivated account, or wrong email | Verify exact email and account `is_active` status. Self-service password reset is **not** implemented — ask a Project/Platform Admin to verify or provision a fresh account via CLI. |
| User cannot see the project | Missing active project membership (even for Platform Admin!) | Sign in as Project Administrator → `Team Members` → assign the user, OR as Platform Admin check `Also assign me as the initial Project Administrator` when creating the project. |
| Cannot assign Contractor Supervisor or Field Engineer | No active contractor linked to the project yet | Go to `Team & Standards` → `Contractors` and create/associate a contractor **before** assigning CS or FE. |
| Reservation conflict (`RESERVATION CONFLICT`) | Zone polygon intersects **AND** UTC time overlaps **AND** activity pair is `INCOMPATIBLE` | Click **`Reserve Slot`** on the existing `Requested` work package (do **not** recreate it!) and select a non-overlapping window or compatible zone. |
| Activity rule not configured (`ACTIVITY_RULE_UNCONFIGURED`) | Fail-closed safety: overlapping pair has no compatibility rule | Ask Project Administrator to open `Team & Standards` → `Activity Rules` and explicitly configure that pair (`Allowed` or `Not permitted`). |
| Work package is `Blocked` | One or more mandatory prerequisite packages are not yet `Accepted` | Open the package's **`Planning`** tab, click the blocking predecessor listed under `Direct Predecessors`, and complete + accept it first. |
| Cannot click `Start Work` | Package is `Blocked` / `Requested`, or wrong Field Engineer is signed in | Check the package status and confirm you are signed in as the **assigned** Field Engineer. |
| Cannot click `Submit for Inspection` | Fewer than 100% of mandatory checklist items have an uploaded photo | Open **`Evidence`** tab and upload at least 1 valid JPEG/PNG for every item showing `Required`. |
| Evidence upload fails | File type not JPEG/PNG, larger than 10 MB, invalid dimensions, or storage container down | Re-save as JPEG/PNG under 10 MB; verify `docker compose ps` shows `infrapulse-seaweedfs` healthy and run `init-storage`. If network dropped, use **`Retry upload`** (draft stays in memory). |
| AI screening stays `Screening in progress` (`PENDING`) | External provider request still running or interrupted by backend restart | Wait ~10–15 s (UI polls automatically while `PENDING`). If stuck after a container restart, a QI or PA can explicitly click **`Run AI Screening`** to retry. |
| AI reports `VISIBLE_ISSUE` / issues flagged | Advisory non-binding model alert only (not an automatic rejection) | Inspect the original photograph directly! AI cannot accept or reject work — the Quality Inspector makes the final call. |
| Rework required (`Corrections required`) | Quality Inspector recorded `REWORK_REQUIRED` with defect findings | Sign in as assigned Field Engineer → `My Tasks` → **`Review Corrections`** → **`Reopen for Rework`** → upload fresh photos → **`Submit for Inspection`**. |
| Cannot accept work / decision panel missing | Signed in as wrong role, or package is not `UNDER_INSPECTION` | Only **`QUALITY_INSPECTOR`** can record decisions, and only when the package status is **`Awaiting inspection`**. |
| Dependency remains `Blocked` after work completed | Field Engineer marked work completed or submitted, but QI has not **Accepted** yet | Completion/submission does **not** unlock dependencies — only **`ACCEPTED`** by a Quality Inspector unlocks downstream work. |
| Cannot archive project (`409 PROJECT_HAS_ACTIVE_WORK`) | Open (non-Accepted, non-Cancelled) work packages or confirmed reservations still exist | Read the exact blockers listed inside **`Archive Project?`**, resolve/accept those packages, then retry **`Archive project`**. |
| Cannot reach `localhost:5173` or `localhost:8000` | Docker containers stopped or backend still starting | Run `docker compose ps` and `docker compose up -d --build`. Verify `http://localhost:8000/api/v1/health`. |
| `403` when opening `/projects/<id>/audit` | Expected RBAC protection | Only **`Project Administrator`** and **`Quality Inspector`** can read the project Audit Trail. CS and FE are intentionally blocked. |

---

## 30. Status Glossary

| UI Badge Label | Backend Enum | Plain-English Meaning |
|---|---|---|
| `Draft` | `DRAFT` | Saved zone boundary or reopened evidence submission not finalized yet. |
| `Requested` | `REQUESTED` | Work package created, **no confirmed reservation slot yet** (e.g., blocked by conflict). |
| `Scheduled` | `RESERVED` | Zone + time slot reserved, not yet cleared as ready. |
| `Ready to start` | `READY_TO_START` | Valid reservation **and** all mandatory prerequisites are `Accepted`. Assigned FE can start. |
| `Blocked` | `BLOCKED` | Has a reservation (or awaiting one), but a **mandatory prerequisite is not `Accepted` yet**. |
| `In progress` | `IN_PROGRESS` | Assigned Field Engineer has started work on site. |
| `Evidence needed` | `EVIDENCE_PENDING` | Field Engineer marked work completed; mandatory photos must be uploaded before submitting. |
| `Awaiting inspection` | `UNDER_INSPECTION` | Locked evidence snapshot submitted; waiting for Quality Inspector decision. |
| `Corrections required` | `REWORK_REQUIRED` | Quality Inspector requested changes; Field Engineer must reopen & upload fresh photos. |
| `Accepted` | `ACCEPTED` | **Final, irreversible** human approval by a Quality Inspector. Unlocks dependent packages. |
| `Cancelled` | `CANCELLED` | Voided work package (excluded from the completion percentage denominator). |
| `Superseded` | `SUPERSEDED` | Earlier evidence submission replaced by a newer rework resubmission (preserved forever). |
| `Confirmed` *(Reservation)* | `CONFIRMED` | Active space/time booking on a work zone. |
| `Active` / `Archived` *(Project)* | `ACTIVE` / `ARCHIVED` | `Active` allows normal work; `Archived` is locked read-only history. |

### Five Crucial Distinctions (Easy to Mix Up!)

1. **`Requested` vs. `Reserved` (`Scheduled`):** `Requested` means "we asked for this job, but no road slot is booked yet." `Reserved` means the zone and time window are officially locked for this package.
2. **`Reserved` vs. `Ready to start`:** A package can be **Reserved** on the calendar for tomorrow and still be **`Blocked`** if its mandatory predecessor hasn't been accepted yet. **`Ready to start`** means *both* slot and dependencies are clear.
3. **Completed by Field Engineer vs. Accepted by Quality Inspector:** Clicking `Mark Work Completed` only moves a job to **`Evidence needed`**. It is **not** accepted until the **Quality Inspector** reviews proof and signs off **`Accepted`**.
4. **AI Screening Result vs. Human Inspection Decision:** AI findings (`VISIBLE_ISSUE`, `VISIBLY_SATISFIED`, `INCONCLUSIVE`) are **non-binding advisory hints** stored in `ai_findings`. Only the Quality Inspector's choice stored in `human_decisions` changes official status.
5. **Work-Package Acceptance vs. Project Archival:** Acceptance finishes **one job** (and updates the completion `%`). Archival locks the **entire finished project** as read-only once zero open jobs or confirmed reservations remain.

---

## 31. Role-Handoff Cheat Sheet

| Step | Current Role | Key Action | Resulting State | Next Role |
|---|---|---|---|---|
| 1 | **Platform Administrator** | `+ Create Project` + assign initial PA | Project `Active` | Project Administrator |
| 2 | **Project Administrator** | Contractors → Members → Activity Rules → Checklists → Activate Zone | Project ready to schedule | Contractor Supervisor |
| 3 | **Contractor Supervisor** | `+ Request Work` → `Check availability` → `Create work package` *(or `Reserve Slot` recovery)* | `Ready to start` / `Requested` | Project Admin / Field Engineer |
| 4 | **Project Administrator** *(optional)* | `Planning` → `Add prerequisite` (mandatory) | Successor becomes `Blocked` | Field Engineer (starts predecessor) |
| 5 | **Field Engineer** | `Start Work` → `Mark Work Completed` → upload 3 photos → `Submit for Inspection` | `Awaiting inspection` (Snapshot locked) | Quality Inspector |
| 6 | **Quality Inspector** *(rework path)* | Review photos + AI advisory → `Request corrections` + reason | `Corrections required` | Field Engineer |
| 7 | **Field Engineer** *(rework path)* | `Review Corrections` → `Reopen for Rework` → fresh photos → `Submit for Inspection` | `Submission #2` · `Awaiting inspection` | Quality Inspector |
| 8 | **Quality Inspector** *(final)* | Review Submission #2 → `Accept completed work` | `Accepted` · Dependent unlocks automatically | Field Engineer (next WP) / Project Admin |
| 9 | **Project Administrator** | Check `Accepted work packages` `%` → `Archive project` (only when 0 blockers) | `Archived` (read-only) | Done |

### Project Data Relationship Cheat Sheet

```text
Project
 ├── Contractors (companies) ──► Users (CS / FE linked to a contractor; PA / QI project-wide)
 ├── Activity Types (built-in) ──► Compatibility Rules (6 symmetric pairs)
 │                             └──► Evidence Checklists (global standards + project overrides)
 ├── Work Zones (Dynamic or Static, SRID 4326 MultiPolygon)
 └── Work Packages
      ├── Reservation (zone + UTC interval + conflict check)
      ├── Dependencies (mandatory acceptance gates)
      ├── Evidence Submissions (#1 Superseded → #2 Active) ──► Photos (private SeaweedFS + SHA-256)
      ├── AI Findings (advisory only, non-binding)
      ├── Human Decisions (QUALITY_INSPECTOR only)
      └── Audit Events (append-only UTC history)
```

---

## 32. Before Every Demonstration — Preparation Checklist

- [ ] `docker compose ps` shows `infrapulse-db`, `infrapulse-seaweedfs`, `infrapulse-backend`, `infrapulse-frontend` all `Up` (db/storage/backend `healthy`).
- [ ] `http://localhost:8000/api/v1/health` returns `{"status": "ok"}`.
- [ ] `alembic current` matches the latest head revision.
- [ ] `init-storage` confirms private bucket `infrapulse-evidence` exists.
- [ ] Five demo accounts are **active** and have correct roles (re-provision via `seed-demo` or `create-user` if cleaned up earlier!).
- [ ] Decide **before presenting** whether AI screening is intentionally **ON** (`AI_INSPECTION_ENABLED=true`, valid backend key configured) or **OFF** (`false`), and tell evaluators honestly which mode you are showing.
- [ ] Know your fresh `<SUFFIX>` and today's `Demo Day + 1` / `Demo Day + 2` IST dates so you never book a stale past date.
- [ ] Synthetic test images from `AI-01-9-Synthetic-Evaluation-Dataset/` are easy to reach in a single folder.
- [ ] Browser viewport is clean (`1440×900` or maximized desktop, zoom `100%`), notifications won't interrupt.
- [ ] You are **not** presenting an old archived QA project.
- [ ] Backup screenshots in `docs/guides/assets/` are ready in case Wi-Fi drops or an external AI provider rate-limits during the live pitch.

---

## 33. Complete Demo Narration

Short, accurate spoken lines you can say during a live Virtusa presentation:

- **Platform Admin & Project Creation (Stage 1):** *"InfraPulse separates installation governance from daily project work. The Platform Administrator creates the corridor project and explicitly assigns its initial Project Administrator — creating a project never silently grants operations access."*
- **Setup & Rules (Stages 3–6):** *"Before any contractor can book the street, the Project Administrator registers contractors, assigns role-separated team members, and configures symmetric activity compatibility rules. Any unconfigured pair fails closed so unsafe overlaps can't slip through."*
- **Work Zones (Stage 7):** *"Work zones are stored as validated PostGIS polygons in SRID 4326. Once activated, a zone's boundary is frozen so historical bookings and inspections stay reliable. InfraPulse also supports predefined Static Zones like city wards."*
- **Reservation & Conflict Recovery (Stages 9–10):** *"When a contractor requests work, InfraPulse checks three things together: map intersection, time overlap, and activity compatibility. Here, Road Restoration conflicts with Road Cutting in the same window — so InfraPulse rejects the booking, keeps the request saved in Requested state, and lets us recover on the exact same work package with Reserve Slot without creating a duplicate."*
- **Dependencies (Stage 11):** *"A confirmed reservation is not the same as permission to start. We put a mandatory dependency gate from Road Cutting to Road Restoration — so even though Restoration has a valid slot tomorrow, it stays Blocked until Road Cutting is accepted by a Quality Inspector."*
- **Execution & Private Evidence (Stages 12–13):** *"The assigned Field Engineer starts work, marks it completed, and uploads photos for every mandatory checklist item. Raw images go straight to private SeaweedFS object storage with EXIF metadata stripped and SHA-256 hashes saved — and submission stays locked until all mandatory items are complete."*
- **AI Advisory Screening (Stage 14):** *"When enabled, InfraPulse automatically runs advisory visual screening against submitted photos — here highlighting perimeter-protection concerns on our synthetic test image. Crucially, AI is strictly non-binding: its scores are uncalibrated model probabilities, and it can never approve or reject work."*
- **Rework & Final Human Acceptance (Stages 15–17):** *"Only the independent Quality Inspector can decide. First, they record Request Corrections with a clear reason. The Field Engineer reopens for rework — creating Submission #2 while keeping Submission #1 permanently as Superseded. After reviewing the fresh barricade photos, the inspector records Accepted."*
- **Dependency Unlock & Completion (Stages 18–19):** *"The moment Road Cutting is Accepted, Road Restoration automatically unlocks to Ready to start, our project progress climbs to 50%, and InfraPulse blocks accidental project archival until every open job and confirmed reservation is resolved."*

---

## 34. Quick Demo Reference & Time Plans

Keep [`INFRAPULSE-QUICK-DEMO-CHECKLIST.md`](./INFRAPULSE-QUICK-DEMO-CHECKLIST.md) open during your actual presentation!

| Plan | Duration | What to Show |
|---|---|---|
| **Express Pitch** | **10 minutes** | Use pre-configured project (`seed-demo` or prepared Stages 1–7). Show: (1) Work-Zone map + 1 conflict recovery (`Reserve Slot`), (2) Mandatory dependency `Blocked`, (3) FE evidence upload & lock, (4) Advisory AI panel disclaimer, (5) QI Accept → automatic dependency unlock + `50%` KPI. |
| **Expanded Evaluator Demo** | **15–20 minutes** | Start at Stage 1 (`+ Create Project` role separation), briefly tour configured Contractors/Members/Rules/Checklists/Dynamic Zone, then run full **Conflict Recovery (Stage 10) → Dependency Block (Stage 11) → FE Submit (Stages 12–13) → AI Advisory (Stage 14) → Rework Request & Resubmit (Stage 16) → Accept & Unlock (Stages 17–18) → Archive Guard (Stage 19)**. |
| **Complete Self-Learning Rehearsal** | **35–45 minutes** | Follow Stages 1 through 19 slowly from a blank `<SUFFIX>` project, switching roles manually and completing `WP-GUIDE-RESTORE-002` afterward to reach `100%` and archive cleanly. |

---

## 35. Verified Limitations, Important Notes & Known Operational Friction

### Verified Limitations (Honest Scope)
- **Stage 8 (Static Zones)** is marked **`CODE VERIFIED`** (not executed inside this walkthrough's project so the demo corridor remained cleanly in `Dynamic` mode).
- **Stage 0 (`/login` screenshot)** was withheld automatically by the browser tool's sensitive-page security policy; all labels were verified directly in the browser.
- **Stage 19 (final `Archived` click)** was verified up through the **`Archive Project?`** blocker dialog (`WP-GUIDE-RESTORE-002` left intentionally open to demonstrate the guard). Full archive transition occurs once zero active packages/reservations remain.
- **No self-service password reset:** Users who forget passwords must contact a Project/Platform Admin; no external support email/phone is configured.
- **Invitations cover Project Administrators only:** `/invitations/accept` is designed for single-use Project Administrator onboarding. CS, FE, and QI accounts must be provisioned first (via CLI or `seed-demo`) before assignment in `Team Members`.
- **Legacy local ONNX detector (`VISION_ENABLED=false`):** Separate from cloud AI screening (`AI_INSPECTION_ENABLED`).
- **AI background jobs are in-process:** If the backend container restarts mid-screening, a `PENDING` run can stay stuck until a QI or PA explicitly clicks **`Run AI Screening`**.
- **AI external data-retention warning:** Never send real worker faces, license plates, or private site photos to external free-tier AI endpoints. Use the synthetic dataset in `AI-01-9-Synthetic-Evaluation-Dataset/`.
- **AI accuracy disclaimer:** Model probabilities (like `97.8%`) are non-calibrated single-choice provider outputs, **not** validated real-world engineering accuracy.

### Known Operational Friction
These minor usability rough edges were genuinely observed during the live walkthrough (no code was changed in this documentation task):

1. **Some status banners still show raw backend codes:**
   - Submit banner: `Submission #1 locked. Work package is now UNDER_INSPECTION and awaiting Quality Inspector review...`
   - Reopen banner: includes raw `Submission #2` UUID (`ID: <uuid>`).
   - Decision ledger footer / cards: show `REWORK_REQUIRED` and `ACCEPTED` uppercase tokens alongside humanized badges.
   - Dependency unlock banner after acceptance prints the successor's raw UUID (`Downstream readiness updated: <uuid> → READY_TO_START`) rather than its short title (`WP-GUIDE-RESTORE-002`).
2. **Project Creation has no direct "Open Project" link for Platform Admin (by design):** Unless the Platform Admin checks `Also assign me as the initial Project Administrator`, they must sign out and sign in as the assigned Project Admin to configure the project.
3. **Global Evidence Checklists mark Step 4 "Complete" immediately on new projects:** On `My Workspace`, the `Project Setup Guide` displays `1 of 5 complete` right away because inherited global standards satisfy Step 4 automatically — new users sometimes wonder why Step 4 is already green before they visited it.
4. **Rework reasons are package/submission-level:** There is no per-photo pin/annotation field inside `Request corrections`, so inspectors should explicitly write which photo item needs attention (e.g., *"in the Active Excavation & Shoring Safety photograph"*).
5. **Mobile multi-cycle rework fold caveat:** Previously noted in P1/P2 reports — on narrow phones (`390×844`), long multi-cycle rework histories require extra vertical scrolling before reaching the `Reopen for Rework` or upload section.
6. **Upload limit fallback discrepancy between `.env.example` and `docker-compose.yml`:** `.env.example` defines `MAX_IMAGE_WIDTH=12000`, `MAX_IMAGE_HEIGHT=12000`, `MAX_IMAGE_PIXELS=40000000`, while `docker-compose.yml` fallbacks if unset are `4096 / 4096 / 16777216`.

---

*Prepared from verified source inspection and live browser execution (`http://localhost:5173`, `1440×900`) on branch `v4.0`. All temporary walkthrough accounts (`c9d0c5`) were deactivated and the temporary project archived immediately after screenshot capture.*
