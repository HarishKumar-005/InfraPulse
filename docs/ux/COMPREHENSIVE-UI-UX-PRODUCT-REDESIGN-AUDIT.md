# InfraPulse — Comprehensive UI/UX & Commercial Product Redesign Audit

**Audit Type:** Discovery & Evaluation (Read-Only — Zero Application Code Modified)  
**Audit Date:** 2026-12-24  
**Repository Branch / HEAD:** `main` (`ed6e89b` — *Documented code*; existing uncommitted working-tree changes present and left untouched)  
**Database Schema Head (per README):** `2d9ef637df79` (PostgreSQL 17.5 + PostGIS 3.5, 25 tables, 4 GiST indexes)  
**Design System Baseline:** `DESIGN.md` v3.0 (*Infrastructure Atlas*)  
**Primary Audience:** Principal Product Design, Design Systems, and Senior Frontend Engineering teams executing the commercial redesign

> **Scope & Truthfulness Notice:** This audit is grounded directly in live repository source inspection (96 frontend source files / 37,727 lines, 1,743 lines of `index.css`, backend RBAC/API reference docs, and `DESIGN.md` v3.0), verified frontend gate/build outputs (`tsc`, `eslint`, `vite build`), and a live read-only browser audit of unauthenticated routes (`/`, `/login`, `/invitations/accept`) on `http://localhost:5173`. Authenticated live browser walkthroughs were **not** performed because demo credentials live in `.env` (which agent rules prohibit reading) and no active authenticated session was supplied. Archived screenshots in `docs/reports/` are cited strictly as historical design context, never as current live screenshots. No application code, CSS, configuration, or database records were modified.

---

## 1. Executive Summary

InfraPulse is an unusually strong, domain-correct proof-of-concept for multi-contractor infrastructure work-zone coordination, 3D conflict prevention, evidence integrity, advisory AI visual screening, and human-signed quality assurance. Its core engineering invariants are genuinely enforced on the backend: PostgreSQL-backed RBAC across all five roles, SRID 4326 `MultiPolygon` GiST validation, transactional `pg_advisory_xact_lock` conflict checks, immutable Static vs. editable Dynamic zones, private SeaweedFS S3 evidence storage with SHA-256 verification, separate `ai_findings` / `human_decisions` tables, and a trigger-hardened append-only `audit_events` log.

However, **the UI/UX layer has outgrown its original POC shell through iterative feature accretion**. While recent P0–P3 remediation passes improved role-aware homepages, breadcrumbs, and mobile basics, a full product-wide redesign is justified by five structural issues:

1. **Semantic Color & Trust-Boundary Erosion (P0):** Hardcoded approval-like green (`#2E6F4E` / `#EDF6F0` / `#22543B`) with checkmark icons is rendered inside `AIScreeningPanel.tsx` for AI outcomes (`VISIBLY_SATISFIED`, `COMPLETED` explanation run, and `SUCCESS` attempts) and inside `HumanInspectionPanel.tsx` for geofence `WITHIN_ZONE`—contradicting `DESIGN.md` v3.0's foundational rule that green belongs *exclusively* to persisted human `ACCEPTED` decisions. `PlatformAdminPage.tsx` and `AuditTrailPage.tsx` also reuse `approval-pine` green for *invitation* acceptance (`PROJECT_ADMIN_INVITATION_ACCEPTED`). The exact same geofence status (`WITHIN_ZONE`) renders **green** in `HumanInspectionPanel.tsx` and **Survey Blue** in `EvidenceLocationSummary.tsx`.
2. **Severe Component Monoliths & Duplicated Mental Models (P1):** 11 non-test frontend files exceed 950 lines (led by `PlatformAdminPage.tsx` at 1,926 lines, `HumanInspectionPanel.tsx` at 1,708, `EvidenceChecklistPanel.tsx` at 1,488, and `WorkZonesPage.tsx` at 1,390). Operational summaries, acceptance progress, setup guides, and "Needs Attention" panels are duplicated with diverging layouts between `ProjectAdministratorWorkspace.tsx` and `ProjectDetailPage.tsx`.
3. **Typography, Token & Layout Drift from `DESIGN.md` v3.0 (P1):** Automated scan found **203 occurrences of font sizes below 12px** across 26 source files (down to `8px` in `index.css` and inline map pin badges) and **98 hardcoded hex literals** in `.ts`/`.tsx` files (including 11 non-token map overlay hues and raw amber `#9A6300`/`#FFF6E5`/`#7A4F00` in AI/inspection panels). `MapControlsPanels.tsx` renders an overlay legend *inside* the map canvas, contradicting `DESIGN.md`'s outside-canvas legend contract.
4. **Navigation, Context & Cross-Page State Fragmentation (P1):** There is no global project switcher inside `AppShell`, mobile navigation wraps into a 2×2 grid dropping `.nav-destination` to `40px` height (below 44px touch target), `Asia/Kolkata` / `Chennai` labels are hardcoded in global chrome, and **4 distinct React Query keys** fetch the same `GET /projects` endpoint. Worse, `ActivityCompatibilityPage` and `ChecklistsPage` invalidate `['audit-events', projectId]`, whereas `AuditTrailPage` queries `['project-audit-events', projectId, ...]`, causing stale audit caches after rule/checklist edits.
5. **Field & Inspector Workflow Friction (P1–P2):** `HumanInspectionPanel.tsx` duplicates location/geofence state and re-evaluation buttons across both left and right columns; `Re-screen photo` is buried inside collapsed `<details>` ("Technical details"); `/invitations/accept` cramps its token input and submit button on one horizontal row at `390px` (truncating the placeholder and omitting a visible `<label>`); `EvidenceCaptureComposer.tsx` lacks byte-level upload progress feedback for up to 10 MB photos; and raw UUID inputs/enum tokens still leak into `AuditTrailPage`, `StaticZoneFormPanel`, and `<option>` labels.

### Headline Metrics (Verified)

| Metric | Observed Value | Source |
|---|---|---|
| Frontend source files (excl. tests) | **96** files (**37,727** lines) | PowerShell inventory of `frontend/src` |
| Frontend CSS (`index.css`) | **1,743** lines | `frontend/src/index.css` |
| Frontend test files | **43** files | `frontend/src/**/*.test.{ts,tsx}` |
| React Router declarations | **19** `<Route>` entries (17 views + 2 wrappers) | `frontend/src/app/App.tsx` |
| Backend REST API surface | **16** router modules, **76** paths / **92** ops | `docs/api/API-REFERENCE.md` |
| Frontend `typecheck` / `lint` / `build` | **PASS** (0 / 0 / 0; built in 991 ms) | Executed `npm run typecheck && lint && build` |
| Initial JS entry chunk (`index-*.js`) | **489.33 kB** (gzip **137.40 kB**) | `vite build` output |
| Heaviest lazy chunk (`WorkZoneMap-*.js`) | **313.93 kB** (gzip **82.13 kB**) | `vite build` output |
| Font declarations `< 12px` (excl. tests) | **203** occurrences across **26** files | Static regex audit of `frontend/src` |
| Hardcoded hex literals in `.ts`/`.tsx` | **98** occurrences | Static regex audit of `frontend/src` |
| Files exceeding 950 lines | **11** components/pages | Line-count audit of `frontend/src` |

---

## 2. Product and Business Understanding

### 2.1 Domain & Value Proposition

InfraPulse coordinates multi-contractor civil-infrastructure projects operating along shared urban road corridors (`ROAD_CUTTING` → `UNDERGROUND_CABLE_INSTALLATION` → `ROAD_RESTORATION`). Its commercial promise rests on preventing four expensive real-world failure modes:

1. **Spatial-temporal collisions:** Two contractors cutting or excavating the same stretch simultaneously during incompatible activities.
2. **Out-of-sequence execution:** Successor trades mobilizing before mandatory predecessor work is inspected and accepted.
3. **Weak evidence provenance:** Photos sent over messaging apps lacking checklist linkage, SHA-256 integrity, or upload-location provenance.
4. **Unaccountable sign-off:** Blurred boundaries between automated visual hints and legally accountable human inspection decisions.

### 2.2 Non-Negotiable Product Invariants (Must Survive Redesign)

| Invariant | Backend Enforcement | UI Responsibility |
|---|---|---|
| **Server-side RBAC (5 exact roles)** | PostgreSQL-backed checks on every route | UI adapts workflows per role; never implies client gating is security |
| **SRID 4326 `MultiPolygon` geometry** | PostGIS validation + 4 GiST indexes | Validated drawing/editing + GeoJSON alternative; no client fabrication |
| **3D conflict predicate** | `ST_Intersects` ∧ UTC half-open overlap ∧ `INCOMPATIBLE` (missing rule fails closed) | Present all 3 dimensions distinctly; never imply a blocked preview is saved |
| **Transactional locking** | `pg_advisory_xact_lock` (ns `2001`–`2003`) | Distinguish advisory preview from committed reservation |
| **Dependency gating** | Predecessors must be `ACCEPTED` before `READY_TO_START` / `IN_PROGRESS` | Distinguish `RESERVED` vs `BLOCKED` vs `READY_TO_START` clearly |
| **Private SeaweedFS storage** | RBAC-gated streaming + SHA-256 verification | Never expose public bucket URLs; render `object-fit: contain` |
| **AI / Human separation** | Separate `ai_findings` and `human_decisions` tables | Separate visual regions, no green/checkmarks on AI, `QUALITY_INSPECTOR` only controls |
| **Inference failure ≠ clean** | `FAILED`/`PENDING`/disabled never writes `human_decisions` | Explicit failure/unavailable language; never imply "no defect" |
| **Append-only UTC audit trail** | Insert-only triggers + `occurred_at` UTC | Read-only chronological log with Asia/Kolkata display helpers |

### 2.3 Exact Five Roles (Zero Invented Labels)

1. **Platform Administrator** (`PLATFORM_ADMINISTRATOR`) — Installation-wide (`user_platform_roles`).
2. **Project Administrator** (`PROJECT_ADMINISTRATOR`) — Project-scoped (`user_project_roles`).
3. **Contractor Supervisor** (`CONTRACTOR_SUPERVISOR`) — Project + contractor-scoped.
4. **Field Engineer** (`FIELD_ENGINEER`) — Project + contractor + assigned work-package scoped.
5. **Quality Inspector** (`QUALITY_INSPECTOR`) — Project-scoped, exclusive holder of `inspection:decide`.

---

## 3. Actual Implementation Inventory

### 3.1 Verified Technology Stack

| Layer | Implemented Stack | Notable Realities vs. Early Docs |
|---|---|---|
| **Frontend** (`frontend/`) | React `19.3.1`, TypeScript `~6.0.3`, Vite `8.4.0` (`8.4.1` resolved at build), Tailwind CSS `4.3.5`, React Router DOM `7.18.7`, TanStack Query `5.108.4`, Leaflet `1.9.4`, React Leaflet `5.0.0`, `@geoman-io/leaflet-geoman-free` `2.20.8`, Vitest `5.1.2`, `axe-core` `4.14.1` | No icon library (custom SVG `Icon.tsx`), no form library (manual React state), no chart library, no E2E runner (Playwright/Cypress absent in `package.json`). |
| **Backend** (`backend/`) | Python `3.13`, FastAPI `0.165.1`, Pydantic `2.14.4`, SQLAlchemy `2.1.9`, GeoAlchemy2 `0.21.0`, Psycopg `3.3.9`, Alembic `1.20.1`, Boto3 `1.44.18`, Pillow `12.3.0`, PyJWT `2.15.1`, Argon2id (`pwdlib` + `argon2-cffi`), `google-genai` `3.11.0` | **25 tables**, **19 Alembic revisions**, **16 routers** (76 paths / 92 ops). Local ONNX `VISION_ENABLED` is disabled (`onnxruntime` and `opencv-python` are *not* installed). |
| **AI Pipeline** | Optional Chain A (`@cf/cloudflare/clef-flash` / `gemini-decision-2`) + Chain B (`gemini-3.8-flash` → `gemini-3.5-flash-lite` → `gemini-3.1-flash-lite`) | Both `AI_INSPECTION_ENABLED` and `AI_EXPLANATIONS_ENABLED` default to `false`. `gemini-3.1-flash-lite` faces shutdown on **May 7, 2027**. |
| **Infrastructure** | PostgreSQL `17.5` + PostGIS `3.5`, SeaweedFS `4.56` (private S3 bucket `infrapulse-evidence`), Docker Compose | Single-node POC topology (no Redis/Celery/TLS termination/HA). Vite dev server runs in container. |

### 3.2 Key Frontend Architectural Patterns & Gaps

- **Routing & Guards:** `frontend/src/app/App.tsx` wraps 15 protected routes in `<ProtectedRoute />` → `<DraftNavigationGuardProvider>` → `<AppShell>` → `<RouteErrorBoundary>` → `<Suspense>`. Lazy loading is applied to 13 pages, while `LoginPage`, `AcceptInvitationPage`, `ProfilePage`, `MyWorkspacePage`, and `NotFoundPage` are eagerly bundled.
- **API Client & Auth:** `apiClient.ts` resolves relative `/api/v1` (guarding against stale `localhost:8000` on Dev Tunnels), keeps short-lived JWT access tokens in React memory (`AuthContext.tsx`), uses rotating `HttpOnly` refresh cookies (`credentials: 'include'`), and deduplicates concurrent refresh calls via `sharedRefreshFlight`.
- **Shared UI Primitives (`frontend/src/components/ui/`):** `Primitives.tsx` (124 lines: `Button`, `Input`, `Select`, `FormattedEmail`, `Textarea`, `Dialog`, `Card`, `Badge`, `Alert`, `Table`), `Icon.tsx` (31 custom inline SVG paths), `Breadcrumbs.tsx`, `SearchField.tsx`, `Skeleton.tsx`, `TechnicalDetails.tsx`, `ToastProvider.tsx`, `RouteErrorBoundary.tsx`, and **`ScreeningAdvisory.tsx`** (21 lines — legacy static "Screening unavailable" component; verify whether still needed alongside `AIScreeningPanel.tsx`).
- **Component Bloat:** **19 files exceed 700 lines**, mixing API orchestration, state machines, dialogs, validation, tables, and visual layout in single files (full breakdown in Section 11).

### 3.3 Backend Contract Friction Affecting UX

| Backend Behavior / Contract | Observed UX Consequence |
|---|---|
| `GET /api/v1/health` returns `vision_enabled` (legacy ONNX flag) rather than cloud `AI_INSPECTION_ENABLED` | Health probe cannot accurately surface cloud AI screening availability to ops UI. |
| `POST /invitations/preview` takes token in body; `AcceptInvitationPage` extracts `#token=` from URL hash and clears hash | Good security posture, but missing/malformed link UX on mobile is cramped. |
| `POST /work-packages/{id}/evidence` accepts single multipart file per request without server-chunked upload | UI cannot easily report per-byte progress via `fetch`; large mobile uploads show only a generic uploading state. |
| `AI_INSPECTION_ENABLED` / `AI_EXPLANATIONS_ENABLED` default to `false`, and `routing_metadata` is deeply nested | `AIScreeningPanel.tsx` must synthesize many distinct states (`disabled`, `catalog_unsupported`, `no_visual_checks`, `PENDING`, `FAILED`, `PARTIAL`, `COMPLETED`, `UNAVAILABLE`), producing a 1,220-line component with crowded technical metadata. |
| `audit_events` requires raw `submission_id` UUID for exact filtering and exposes raw uppercase action/status enums | `AuditTrailPage` leaks a raw UUID text input and `(UNDER_INSPECTION)` enum tags inside the Work Package filter `<option>`. |
| `project.my_permissions` does not expose granular `activity_compatibility:manage` or `checklist:manage` | `ProjectSubNav` unconditionally shows `Activity Rules` and `Evidence Checklists` links to *all* roles who enter Team & Standards (though non-PAs see read-only views). |
| `GET /projects/{id}/work-packages` returns `listAll` (client-side pagination/filtering in dashboards and registers) | Works cleanly for POC volume, but will degrade sharply on large commercial corridors (>500 packages). |

---

## 4. Complete Route and Screen Inventory

*(All 17 page routes registered in `frontend/src/app/App.tsx` plus major in-route workspace tabs and modal flows. Note: `/projects/:projectId/work-packages/:workPackageId` hosts 5 tabbed sub-views.)*

### A. Authentication, Onboarding & Account

| # | Screen & Route | Roles | Purpose & Main Task | Key Actions & Data | API Dependencies | Components | States (L/E/Er/S) | Responsive | Key UX Problems | Recommended Change |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **Sign In** `/login` | Public | Authenticate provisioned operator | Enter email/password, show/hide pw, role explainer disclosure, link to accept invitation | `POST /auth/login`, `POST /auth/refresh` (init) | `LoginPage`, `Brand`, `Alert`, `Button`, `Input` | Init spinner (via `ProtectedRoute`), inline errors, `sessionNotice` | Clean 0 overflow across all 5 widths; minor 768px footer wrap & 360px 844px height scroll | Asterisk in `"Fields marked with * are required."` is `aria-hidden="true"` (reads `"with are required"`); no forgot-password guidance beyond contact-admin text | Add `<span className="sr-only">asterisk</span>`; refine 768px split breakpoint; add calm inline support note |
| 2 | **Accept Invitation** `/invitations/accept` | Public / Signed-in | Accept single-use `PROJECT_ADMINISTRATOR` onboarding link | Verify `#token=...` or manual paste; register new account or sign in & accept; mismatch guard | `POST /invitations/preview`, `register-and-accept`, `accept` | `AcceptInvitationPage`, `Brand`, `Card`, `Alert`, `Tabs` | Loading skeleton, invalid/expired token error, email mismatch, success links | **390px defect:** input (`173.9px`) + button (`126.9px`) cramped in one row, truncating placeholder | No visible `<label>` on manual token input; raw `<code>#token=...</code>` jargon; register/sign-in forms lack inline per-field validation | Stack input + button vertically `<640px`; add explicit `<label>`; use human-friendly link wording; mirror `LoginPage` per-field validation |
| 3 | **Operator Profile** `/profile` | All 5 roles | Manage display name & password | Edit display name; change password (12–128 chars, logs out session); collapsed technical details | `PATCH /auth/me`, `POST /auth/change-password` | `ProfilePage`, `Breadcrumbs`, `Card`, `Input` | Status banner, inline error, toast feedback | 2-col `lg:grid-cols-2` stacks cleanly | Password change immediately forces logout without explicit confirmation modal; no timezone preference clarity (read-only IST); missing role-membership summary across projects | Add "Assigned Projects & Roles" read-only card; add explicit pre-submit notice/confirm for forced sign-out; clarify org-managed timezone |
| 4 | **Not Found (404)** `*` | All authenticated | Recover from invalid URL | Navigate to `My Workspace` or `Projects` | None | `NotFoundPage`, `Card` | Static 404 | Centered card | Doesn't adapt CTA for Platform-only admin (sends to `/` which redirects) | Keep `My Workspace` / `Platform Admin` role-aware CTA |

### B. Role-Aware Homepages (`/` — `MyWorkspacePage`)

| # | Screen & Route | Roles | Purpose & Main Task | Key Actions & Data | API Dependencies | Components | States (L/E/Er/S) | Responsive | Key UX Problems | Recommended Change |
|---|---|---|---|---|---|---|---|---|---|---|
| 5 | **My Workspace Router / No Projects** `/` | All 5 (PA-only redirects to `/platform-admin`) | Resolve role-specific landing page & project context | Project context selector (incl. `All <role> projects` where supported), refresh freshness bar | `GET /projects` (`listAll`) | `MyWorkspacePage`, `WorkspaceHeader` | Loading spinner/skeleton, error retry, no-project onboarding empty state | Header wraps on mobile; context `<select>` full width `<640px` | Distinct role-switching UX only appears for multi-role users; header hides project mode clarity when `ALL_SAME_ROLE` is active | Unify shell-level project context switcher; show explicit compact role badge in header |
| 6 | **PA Workspace** `/` (as `PROJECT_ADMINISTRATOR`) | PA | Project health, guided setup & exception triage | 4 summary KPI tiles, acceptance progress bar, 5-step Setup Guide, Needs Attention list, shortcuts | `projectApi.get`, `listAllWorkPackages`, `workZoneApi.list`, `listActivities`, `listCompatibilityRules`, `getActivityChecklistConfig` (per activity!) | `ProjectAdministratorWorkspace`, `WorkspaceShell` | Skeleton, retry alert, zero-exception empty state | 2×2 KPI grid mobile; stacked shortcut buttons | **N+1 checklist config queries**; `activeMembers > 1` setup heuristic doesn't check required roles (CS/FE/QI); duplicates `ProjectDetailPage` metrics with different layout; uses `approval-pine` green on `0%` progress text | Consolidate summary contract with `ProjectDetailPage`; check distinct role presence; replace green on `0%` with neutral/blue until 100% human-accepted |
| 7 | **CS Workspace** `/` (as `CONTRACTOR_SUPERVISOR`) | CS | Contractor packages, slot requests & reservations | 4 KPI tiles, Needs Attention (top 5), Packages/Reservations tabs, status pills, search, Request Work dialog | `projectApi.get`, `listAllWorkPackages`, `listAllReservations`, lazy `workZoneApi`, `activityApi`, `assignableEngineers` | `ContractorSupervisorWorkspace` (846 lines), `WorkRequestFormPanel`, `ConflictResultCard` | Skeleton, error retry, empty filter/zero-package states | Good `min-h-12` mobile primary button; tabs wrap nicely | Attention panel silently truncates at `.slice(0, 5)` with no indicator of remaining items; `Request Work` modal duplicates `CoordinationPage` dialog; no direct inline slot recovery CTA on `REQUESTED` rows | Show "Showing top 5 of N" + "View all"; extract shared `WorkRequestDialog`; add inline "Reserve Slot" button matching workspace |
| 8 | **FE Workspace** `/` (as `FIELD_ENGINEER`) | FE | Field task execution queue | 4 KPI tiles, filter chips (`Needs action`, `Today`, `Overdue`, etc.), Start Work / Mark Completed inline, View Zone modal | `listAllWorkPackages`, `getInspectionDecisions` (per rework wp!), `startWorkPackage`, `submitWorkPackageForEvidence`, `workZoneApi.get` | `FieldEngineerWorkspace` (727 lines), `WorkZonePreviewDialog` | Skeleton, partial-error alert, toast + banner notices | `min-h-12` full-width mobile buttons | **No offline/intermittent connectivity indicator or queue**; **N+1 `getInspectionDecisions` calls** for every rework task; inline `Start Work` / `Mark Work Completed` fires immediately without undo/confirmation in gloved field use; dual toast + alert banner repeats message | Add subtle confirm/undo sheet for `Mark Work Completed`; show offline banner via `navigator.onLine`; batch rework summaries or show compact indicator; avoid duplicate toast+banner |
| 9 | **QI Workspace** `/` (as `QUALITY_INSPECTOR`) | QI | FIFO inspection queue | 3–4 KPI tiles, indigo AI advisory reminder strip, status filter pills, Review Inspection / View Zone | `listAllWorkPackages`, `workZoneApi.get` | `QualityInspectorWorkspace`, `WorkZonePreviewDialog` | Skeleton, partial-error alert, queue-clear empty state | Good mobile button sizing | **No evidence count or geofence/AI summary preview in queue rows**—inspectors must open each package blind; `View zone` triggers dialog rather than side-by-side preview | Add lightweight status metadata (`elapsed wait`, optional summary badges when available from backend); preserve FIFO sort indicator visibly |

### C. Platform & Project Governance

| # | Screen & Route | Roles | Purpose & Main Task | Key Actions & Data | API Dependencies | Components | States (L/E/Er/S) | Responsive | Key UX Problems | Recommended Change |
|---|---|---|---|---|---|---|---|---|---|---|
| 10 | **Platform Administration** `/platform-admin` | Platform Admin | Provision projects, onboard PAs, manage platform admins, inspect system audit | 3 tabs (`Projects & Onboarding`, `Platform Administrators`, `Audit`), Create Project modal, invite/direct assign, revoke, archive, fallback copy-link banner | All 12 `/platform-admin/*` endpoints | **`PlatformAdminPage` (1,926 lines!)**, `AttentionSummaryStrip`, `Dialog`, `Table` | Tab skeletons, access-denied 403 card, delivery fallback banners, confirm dialogs | Dense split directory/detail panes; table uses 540px container query | **Largest monolith in repo (1,926 lines)**; uses `approval-pine` green for *invitation* `ACCEPTED` status; `?tab=&setup=&q=&projectId=` URL sync can loop with filter changes; no user creation UI (still requires CLI — clarify honestly!) | Split into 4 modules (`PlatformProjectsTab`, `PlatformAdminsTab`, `PlatformAuditTab`, `CreateProjectDialog`); fix invitation badge to `survey-blue`; add clear CLI-provisioning help note |
| 11 | **Projects Directory** `/projects` | All 5 (hidden for platform-only admin) | Browse authorised projects | Search by name/role, status filter (`ACTIVE`/`ARCHIVED`), pagination, Open project | `GET /projects` | `ProjectsListPage` (268 lines), `Table`, `SearchField` | `TableSkeleton`, empty state, error retry | Responsive table cards `<540px` | Raw uppercase `ACTIVE`/`ARCHIVED` in status `<select>` options; separate `['projects', ...]` query key duplicates `AppShell`; doesn't show zone mode or open work counts | Humanize `<option>` labels (`Active`, `Archived`); add `Zone Mode` column; share query key factory |
| 12 | **Project Overview & Settings** `/projects/:projectId` | Project members (mutations PA only) | View metadata, metrics, switch zone mode, edit/archive project | 5 summary cards + progress bar, Needs Attention, `ProjectZoneModeControl`, `EditProjectForm`, Archive dialog w/ blockers | `projectApi.get/update/archive`, `listAllWorkPackages`, `listAllReservations`, `activities`, `compatibility` | `ProjectDetailPage` (887 lines), `ProjectSubNav`, `ProjectZoneModeControl`, `TechnicalDetails` | Skeleton, 403/404/invalid UUID cards, archived read-only card, blocking archive detail alert | 2-col KPI mobile, 5-col `lg:grid-cols-5` | **Duplicates `ProjectAdministratorWorkspace` with inconsistent layout (5 cards vs 4 + bar)**; uses `approval-pine` on `0` accepted count; uses separate query key `['work-packages', projectId, 'overview']` | Unify shared `ProjectMetricsSummary` component; standardize progress color; align query keys |
| 13 | **Project Contractors** `/projects/:projectId/contractors` | Members (mutations PA only) | Attach existing or create-and-associate contractors | Search, include inactive toggle, attach dropdown, create form (name/contact), deactivate/reactivate confirm dialog | All `/contractors` endpoints | `ProjectContractorsPage` (835 lines), `ProjectSubNav`, `Table`, `Dialog` | `TableSkeleton`, empty, error, toast + inline banner | Table cards `<540px`; stacked forms | **835-line single file**; attach form + create form compete vertically with roster; no contractor profile edit UI exposed despite backend `PATCH .../profile` endpoint (verify!) | Split roster & onboarding drawer/modal; expose profile edit for exclusive contractors if needed or document deferral |
| 14 | **Project Team Members** `/projects/:projectId/members` | PA (`membership:read`) | Assign roles, contractor associations, deactivate/reactivate | Filter by role/inactive, search, assign form, edit role/contractor modal, deactivate confirm dialog | All `/memberships` endpoints | `MembershipsPage` (955 lines), `ProjectSubNav`, `Breadcrumbs`, `Table`, `Dialog` | Skeleton, error, toast + banner | Table cards `<540px` | **Request waterfall:** `projectApi.get` waits for `membershipsQuery.isSuccess`; renders *both* `ProjectSubNav` (which already contains Breadcrumbs) and imports `Breadcrumbs`; no role-coverage summary (missing CS/FE/QI warning) | Fetch `project` in parallel; remove duplicate breadcrumb import; add compact role-coverage checklist |
| 15 | **Activity Compatibility Rules** `/projects/:projectId/activities` | Members (mutations PA only) | Manage symmetric `COMPATIBLE` / `INCOMPATIBLE` pairs | Filter (`All`, `Unconfigured`, `Incompatible`, `Compatible`), create/edit modal with live impact query, revert-to-unconfigured confirm dialog | All `/activities` & `/activity-compatibility` endpoints | `ActivityCompatibilityPage` (1,077 lines), `ProjectSubNav`, `Table`, `Dialog` | Skeleton, warnings for impacted reservations, fail-closed explanation | Table wraps to cards | **1,077-line monolith**; flat pair list gets hard to scan as activity count grows (no matrix view toggle!); invalidates wrong audit cache key (`['audit-events']` instead of `['project-audit-events']`) | Offer compact N×N **matrix view** alongside accessible list view; fix audit cache invalidation key |
| 16 | **Evidence Checklists** `/projects/:projectId/checklists` | Members (mutations PA only) | View global baselines, create overrides & project requirements | Activity selector, filter (`All`/`Inherited`/`Project`), include inactive, add/override/edit modal, deactivate confirm dialog | `/evidence-requirements` admin endpoints | `ChecklistsPage` (1,127 lines), `ProjectSubNav`, `Table`, `Dialog` | Skeleton, frozen-snapshot warning, inline errors | Table wraps to cards | **1,127-line monolith**; invalidates wrong audit cache key (`['audit-events']`); `CODE` regex (`^[A-Z][A-Z0-9_]{1,63}$`) forces manual uppercase identifier entry instead of auto-slugifying from label | Auto-suggest `code` from label with override toggle; fix cache key; split modal component |

### D. Geospatial & Spatial Analysis

| # | Screen & Route | Roles | Purpose & Main Task | Key Actions & Data | API Dependencies | Components | States (L/E/Er/S) | Responsive | Key UX Problems | Recommended Change |
|---|---|---|---|---|---|---|---|---|---|---|
| 17 | **Global Work-Zone Map** `/work-zone-map` | All project-assigned roles | Cross-project read-only zone viewer | Project selector, Fit all zones, zone selection bar, links to Work Zones / Spatial Analysis / Coordination | `projectApi.list`, `workZoneApi.list` | `MapOverviewPage` (230 lines), `WorkZoneMap` | Error retry banner, selected-zone bar, empty map | Header holds badge + select + 4 links/buttons (crowds tablet/mobile) | `key={activeProjectId}` destroys & recreates Leaflet map on switch; hardcoded `Chennai` label; raw `(ACTIVE)`/`(ARCHIVED)` enum in `<option>`; no zone search/list jump on mobile | Replace raw enum text; condense header actions into split button / compact toolbar; add collapsible zone list drawer |
| 18 | **Project Work Zones** `/projects/:projectId/work-zones` | Members w/ `work_zone:read` (mutations PA) | Create/edit Dynamic `DRAFT` zones; register/toggle immutable Static Zones; transition lifecycle | Dual mode switch (`ProjectZoneModeControl` + `Zone mode view` toggle), draw/edit Geoman polygons, GeoJSON textarea fallback, search, lifecycle confirm dialog | `/work-zones`, `/static-zones`, `/zone-mode` | **`WorkZonesPage` (1,390 lines)**, `WorkZoneMap`, `ProjectZoneModeControl`, `StaticZoneFormPanel` | Skeleton, archived/inactive banners, unsaved-changes confirm modal, transition dialog | Side-by-side `lg:flex-row` inspector stacks below map `<1024px` | **1,390-line monolith**; **confusing dual mode toggles** in header (`ACTIVE MODE: DYNAMIC` switch vs `Zone mode view` inspector toggle); `StaticZoneFormPanel` lacks per-field `aria-invalid`/`aria-describedby`; GeoJSON fallback requires raw JSON paste with minimal guidance | Separate "Active Project Mode" setting from "Inspect Library" tabs clearly; split Dynamic & Static inspector components; add GeoJSON validation hints + accessible field error wiring |
| 19 | **Spatial Analysis Workspace** `/projects/:projectId/spatial-analysis` | Members w/ `work_zone:read` | Run PostGIS intersection, proximity, distance & buffer analysis | 3-panel workspace (`Tools`, `Map`, `Results`), project/zone selectors, mobile pane toggle (`Tools`/`Map`/`Results`), Fit/Clear | `spatial-analysis`, `proximity-analysis`, `workZoneApi.list` | **`SpatialAnalysisPage` (1,264 lines)**, `SpatialAnalysisResultsPanel` (589), `WorkZoneMap` | Loading, abort-on-switch, 403/404, empty results | Good mobile segmented `Tools`/`Map`/`Results` switcher! | **1,264-line monolith**; mobile pane toggle uses `min-h-[40px]` (below 44px touch target); `mapStyles.ts` uses 11 hardcoded non-token colors (teal/orange/purple/amber) with no clear palette link to `DESIGN.md`; `Results` badge labels are raw uppercase (`PARTIAL_OVERLAP`, `WITHIN_DISTANCE`) | Bump mobile pane toggle to `min-h-11`; standardize spatial-analysis palette as documented CSS tokens; humanize relationship labels; split per-tool parameter forms |

### E. Coordination, Work Packages, Evidence & QA

| # | Screen & Route | Roles | Purpose & Main Task | Key Actions & Data | API Dependencies | Components | States (L/E/Er/S) | Responsive | Key UX Problems | Recommended Change |
|---|---|---|---|---|---|---|---|---|---|---|
| 20 | **Work & Schedule (Coordination Hub)** `/projects/:projectId/coordination` | Members w/ `work_package:read` or `reservation:read` | Map + register hub for work packages & reservations | Expand/collapse/fit map, filter tabs (`Packages`/`Reservations`), zone/status/due/search filters (URL-synced!), Request Work modal (CS), Reserve Slot recovery | `work-zones`, `work-packages` (up to 2 queries), `reservations` (up to 2 queries), `activities`, `assignableEngineers` | `CoordinationPage` (686 lines), **`WorkPackagesAndReservationsPanel` (1,296)**, `WorkRequestFormPanel` (706), `ConflictResultCard` (423), `ReserveExistingSlotDialog` (466) | Skeleton, 403/404, advisory preview vs blocked submission, recovery dialog | Stacks cleanly; table transforms to cards `<540px` | **1,296-line register panel**; URL sync `useEffect` triggers extra replace transitions; `WorkRequestFormPanel` requires `datetime-local` in IST without showing quick-slot or busy-window visual timeline; raw `[READY]`, `[HELD]`, `[SIGNED]` bracket prefixes appear inside `ConflictResultCard` and inconsistency with humanized `WorkPackageStatusBadge` | Extract table/row subcomponents; add visual zone occupancy strip next to `datetime-local`; standardize badge format (remove bracket prefixes like `[HELD]` unless explicitly required) |
| 21 | **Work-Package Workspace** `/projects/:projectId/work-packages/:workPackageId` | Authorised project members (scoped for CS/FE) | Unified 5-tab workspace (`Overview`, `Planning`, `Evidence`, `Inspection`, `History`) | Role-aware default tab, context-sensitive primary header CTA, Start/Complete (FE), Reserve Slot (CS), Assign Engineer (PA/CS), rework alert banner, draft-navigation guard | `project`, `work-package`, `readiness`, `decisions`, `checklist`, `allWorkPackages`, `confirmedReservations`, `assignableEngineers` | `WorkPackageWorkspacePage` (963), `DependencyReadinessPanel` (795), `EvidenceChecklistPanel` (1,488), `EvidenceCaptureComposer` (919), `HumanInspectionPanel` (1,708), `AIScreeningPanel` (1,220) | Skeleton, 403/404, blocked/rework alert banners, unsaved draft guard | Tabs wrap cleanly (`basis-[calc(33.333%-0.25rem)]`); hides secondary metadata on mobile Evidence tab | **Highest combined complexity cluster (7,093 lines across 6 files!)**; header button stack can show 2–3 competing CTAs on mobile; `Overview` tab is sparse compared to sibling tabs while repeating readiness text | Consolidate Overview into a crisp lifecycle stepper + key blockers/evidence summary; decompose all 5 tab panels cleanly |
| — | *Tab: Planning* (`?tab=planning`) | Members (edges PA only; impact graph hidden for FE) | Manage prerequisite dependencies & readiness | Add/remove predecessor edges, confirm delete, inspect upstream/downstream impact graph | `dependencies`, `readiness`, `impact-graph` | `DependencyReadinessPanel` (795) | Loading, inconsistent-status alert, cycle error | Vertical stacking | Text-heavy impact graph lists rather than compact visual DAG/sequence chain; raw status strings (`Readiness: BLOCKED`) in status notice | Add restrained SVG/CSS horizontal prerequisite flow diagram; humanize toast/notice status text |
| — | *Tab: Evidence* (`?tab=evidence`) | Members (uploads/submit/reopen FE only) | Complete mandatory photo checklist, capture/upload, submit, reopen rework | In-app rear camera or file pick, fresh GPS acquisition, draft retention + `beforeunload` + nav guard, SHA-256 original viewer, Reopen for Rework modal | `/evidence/checklist`, `POST /evidence`, `content`, `submit-for-inspection`, `reopen-for-rework`, `history`, `ai-screening` | `EvidenceChecklistPanel` (1,488), `EvidenceCaptureComposer` (919), `EvidenceLocationSummary` (332) | Uploading spinner per draft, camera permission failure fallback, draft-loss warning, rework feedback banner | Mobile defaults to `camera` tab (`<1024px` or coarse pointer) — good! | **No upload progress bar (% / bytes)**; camera failure fallback doesn't persist user's tab choice; GPS `timestamp_delta_ms` and raw codes leak in expanded summary; **field checklist is verbose** on small outdoor screens | Add XHR/progress indicator for uploads; streamline outdoor mobile checklist card layout; raise micro-font metadata to ≥12px; keep provenance badges crisp |
| — | *Tab: Inspection* (`?tab=inspection`) | Members (decisions QI only) | Inspect original evidence + map, review advisory AI, record human decision | Cycle switcher, Photo/Map toggle, full-size original modal, AI trigger, Re-evaluate geofence, Accept / Request Corrections radio + reason + confirm modal | `checklist`, `decisions`, `history`, `ai-screening`, `content` blob, `workZone`, `inspection-decision`, `geofence/re-evaluate` | `HumanInspectionPanel` (1,708), `AIScreeningPanel` (1,220), `EvidenceLocationMap` (870) | Cycle selector, SHA-256 fetch status, AI `PENDING` polling (2.5s), `FAILED`/disabled, next-pending-inspection CTA | Sticky right column `container >= 680px`; stacks on mobile | **Hardcoded green `#2E6F4E` + checkmark** on AI `VISIBLY_SATISFIED` & `COMPLETED` & geofence `WITHIN_ZONE`; **duplicate location/geofence card** (`EvidenceLocationSummary compact` + right-col `4b` card); **`Re-screen photo` buried in `<details>`**; raw amber hexes | Fix ALL green/amber tokens immediately; remove duplicate left-col geofence card or unify cleanly; promote `Re-screen photo` for QI/PA out of `<details>`; add side-by-side prior-cycle photo compare for rework |
| — | *Tab: History* (`?tab=history`) | Members | Read-only chronological inspection timeline | Read events, expand technical IDs, link to Project Audit (PA/QI) | `inspection-timeline` | `InspectionTimelinePanel` | Loading, empty, error | Single column | Event metadata repeats raw IDs in `<details>`; no visual timeline connector (unlike `AuditTrailPage`) | Align vertical timeline styling with `AuditTrailPage` |

### F. Audit History

| # | Screen & Route | Roles | Purpose & Main Task | Key Actions & Data | API Dependencies | Components | States (L/E/Er/S) | Responsive | Key UX Problems | Recommended Change |
|---|---|---|---|---|---|---|---|---|---|---|
| 22 | **Audit Log / History** `/projects/:projectId/audit` | PA, QI (`403` for CS/FE) | Filter and inspect append-only event history | Filters (WP, Action, Actor, Submission UUID, Start/End Date IST), Reset, Top+Bottom Pagination, expandable technical payload | `auditApi.listProjectEvents`, `workPackages`, `memberships` (PA only) | `AuditTrailPage` (637 lines), `ProjectSubNav`, `TechnicalDetails` | Skeleton, 403 card, filter validation error, empty state | 1/2/3-col responsive filter grid; vertical ledger | Heading says `Audit Log` (vs `DESIGN.md` **`AUDIT HISTORY — APPEND ONLY`**); `approval-pine` green matches `PROJECT_ADMIN_INVITATION_ACCEPTED`; raw `submission UUID` text input; raw `(UNDER_INSPECTION)` in `<option>`; **cache invalidation mismatch** from Activities/Checklists pages | Restore `AUDIT HISTORY — APPEND ONLY` heading; restrict `approval-pine` strictly to `HUMAN_INSPECTION_ACCEPTED`; turn Submission filter into dropdown of actual submissions; fix cache keys |

---

## 5. Five-Role Permission and UX Matrix

*(Strict five actual InfraPulse roles only. Derived directly from `backend/app/core/permissions.py` and frontend route/component guards.)*

| Route / Capability | Platform Administrator | Project Administrator | Contractor Supervisor | Field Engineer | Quality Inspector |
|---|---|---|---|---|---|
| `/login`, `/invitations/accept` | Public / Own invite | Public / Own invite | Public / Own invite | Public / Own invite | Public / Own invite |
| `/profile` | Full (own account) | Full (own account) | Full (own account) | Full (own account) | Full (own account) |
| `/` (`My Workspace`) | Redirects to `/platform-admin` if no project role; else shows project workspace + banner | Project health, setup guide, exceptions | Contractor queue, Request Work modal | Assigned field tasks, Start/Complete | FIFO pending inspection queue |
| `/platform-admin` | **Full** (projects, PA onboarding, platform admins, system audit) | Denied (403 card) | Denied (403 card) | Denied (403 card) | Denied (403 card) |
| `/projects` | Hidden if platform-only; else active memberships | Active memberships | Active memberships | Active memberships | Active memberships |
| `/projects/:id` | Only if also project member | Full + Edit/Mode/Archive | Read-only overview | Read-only overview | Read-only overview |
| `/projects/:id/contractors` | Only if member | Full (attach/create/toggle) | Read-only | Read-only | Read-only |
| `/projects/:id/members` | Only if member | **Full** (`membership:manage`) | Denied (hidden in nav) | Denied (hidden in nav) | Denied (hidden in nav) |
| `/projects/:id/activities` | Only if member | Full (`PUT`/`DELETE` rules) | Read-only | Read-only | Read-only |
| `/projects/:id/checklists` | Only if member | Full (overrides/CRUD) | Read-only | Read-only | Read-only |
| `/work-zone-map` | Hidden if platform-only | Read-only cross-project | Read-only cross-project | Read-only cross-project | Read-only cross-project |
| `/projects/:id/work-zones` | Only if member | Full (Dynamic draw/edit/status, Static register/toggle, mode switch) | Read-only | Read-only | Read-only |
| `/projects/:id/spatial-analysis` | Only if member | Read + run analysis | Read + run analysis | Read + run analysis | Read + run analysis |
| `/projects/:id/coordination` | Only if member | Full oversee, cancel, assign | Contractor-scoped **Request Work**, preview, reserve, cancel, assign | Assigned-package read-only + execution links | Project-wide read-only |
| `.../work-packages/:wpId` — Overview/History | Only if member | Read-only + link to Audit | Own contractor | Assigned only | Project-wide + link to Audit |
| `.../work-packages/:wpId` — Planning | Only if member | **Add/remove dependencies**, impact graph | Reserve slot (`REQUESTED`), view impact graph | Read-only readiness (no impact graph) | Read-only + impact graph |
| `.../work-packages/:wpId` — Evidence | Only if member | Read-only (+ geofence re-eval) | Read-only | **Upload, Submit, Reopen Rework** | Read-only (+ geofence re-eval) |
| `.../work-packages/:wpId` — Inspection | Only if member | Trigger AI + re-eval geofence (**no decision!**) | Read-only | Read-only | **Trigger AI + re-eval geofence + Record `ACCEPTED`/`REWORK_REQUIRED`** |
| `/projects/:id/audit` | System audit tab in `/platform-admin` | Full project audit | **403 Forbidden** | **403 Forbidden** | Full project audit |

**UX Observation:** *All 4 project-scoped roles* see `Activity Rules` and `Evidence Checklists` sub-nav links under `Team & Standards` (`ProjectSubNav.tsx` lines 259–278) even when they have zero write authority—this can distract `Field Engineer` and `Contractor Supervisor` users on mobile with admin configuration tabs. Consider collapsing read-only standards under a secondary "Project Standards" menu for non-PAs.

---

## 6. Complete User Journey Analysis

### Lifecycle Trace: `Project Creation → Acceptance → Project Progress`

| Stage | Start → End State | Primary Role | Key Action | Visible Feedback | Friction / Failure Gap | Recommended UX Improvement |
|---|---|---|---|---|---|---|
| **1. Project Creation** | None → `ACTIVE` project | Platform Admin | Create Project modal (`direct` / `invite` / `self`) | Feedback banner + optional one-time invite URL fallback | No user-creation workflow in UI if PA doesn't exist yet (requires CLI); fallback URL banner disappears on tab reload | Add inline "Copy link now — shown once" emphasis + CLI user-provisioning info card |
| **2. Project Configuration** | `ACTIVE` (unconfigured) | Project Admin | Contractors → Members → Activities → Checklists → Zones | 5-step Setup Guide in PA Workspace | Setup Guide disappears as soon as 1 work package exists (even if incomplete!); `activeMembers > 1` ignores missing QI/FE/CS roles | Show persistent collapsible setup checklist until all 5 criteria + 3 operational roles pass |
| **3. Zone Setup** | None → `DRAFT` → `ACTIVE` (Dynamic) / Immutable (Static) | Project Admin | Draw Geoman polygon or paste GeoJSON; activate | Toast + status notice + map style shift | Dual mode toggle confusion in `WorkZonesPage` header; no polygon area readout (m²/km²) while drawing | Separate project mode setting (admin card) from map inspection tabs; show live geodesic area badge |
| **4. Contractor & Team** | Unstaffed → Linked | Project Admin | Attach/create contractor, assign CS/FE/QI | Toast + inline banner | No inline warning if a contractor is linked *without* a Supervisor or Field Engineer | Add contractor readiness indicator (`1 CS · 2 FE` or `Needs FE`) |
| **5. Work Request** | None → `REQUESTED` / `RESERVED` / `BLOCKED` | Contractor Supervisor | Open Request Work dialog, pick zone/activity/IST window | Preview (`ADVISORY`) or Submit (`BLOCKED`/`CLEAR`) | `datetime-local` input forces blind time picking; existing bookings list shows only 5 unvisualized rows | Add a compact 24h/7-day zone timeline strip highlighting confirmed bookings directly above time pickers |
| **6. Reservation & Conflict** | `REQUESTED` → `RESERVED` / `BLOCKED` | Contractor Supervisor | `Check availability` → `Submit` or `Reserve alternative slot` | `ConflictResultCard` (3 numbered dimensions) | `ConflictResultCard` mixes `[HELD]`/`[READY]` bracket codes with plain badges; blocked submission still requires re-opening dialog to adjust slot cleanly | Keep `ConflictResultCard` beside editable form (already 2-col on desktop) and add "Adjust time & re-check" jump button |
| **7. Dependency Readiness** | `RESERVED` / `BLOCKED` → `READY_TO_START` | Project Admin / System | Add prerequisite edge; wait for predecessor `ACCEPTED` | Banner + `DependencyReadinessPanel` | FE cannot see *impact graph* (fine), but blocker message in header only lists comma-separated titles without clickable jump links | Make each blocking predecessor title a link to its workspace (when authorised) |
| **8. Field Execution** | `READY_TO_START` → `IN_PROGRESS` → `EVIDENCE_PENDING` | Field Engineer | `Start Work` → `Mark Work Completed` | Banner + toast | `Mark Work Completed` fires on single tap with no confirmation—risky on wet/gloved mobile screens; no offline queue state | Add lightweight confirmation sheet ("Confirm physical work is complete and ready for photos") |
| **9. Evidence Submission** | `EVIDENCE_PENDING` → `UNDER_INSPECTION` | Field Engineer | Capture camera / pick file, attach GPS, upload, Submit | Progress bar, locked submission notice | No upload byte-progress bar; camera vs gallery choice resets; GPS warning is text-heavy outdoors | Add real upload progress bar, sticky bottom `Submit for Inspection (X/Y)` bar on mobile, and concise high-contrast status pills |
| **10. AI Screening (Advisory)** | Unscreened → `PENDING` → `COMPLETED` / `FAILED` | QI / PA (if enabled) | Run AI Screening on selected photo | Polling (2.5s), criterion findings, non-visual specs | **Hardcoded green + checkmark** blurs AI advice vs human approval; `Re-screen photo` buried in `<details>`; disabled state vs failed state wording could be crisper | Switch AI `VISIBLY_SATISFIED` to **indigo/neutral** (no green checkmark!); promote `Re-screen` button |
| **11. Human Inspection** | `UNDER_INSPECTION` → `ACCEPTED` or `REWORK_REQUIRED` | Quality Inspector | Review original photo, map, AI, non-visual specs; choose radio + confirm modal | Decision alert + downstream readiness count + Next Pending button | Duplicate geofence card across both columns; no side-by-side comparison of prior rework submission photo vs new resubmission | Consolidate geofence to one authoritative card; add cycle comparison drawer/toggle |
| **12. Rework & Resubmission** | `REWORK_REQUIRED` → `EVIDENCE_PENDING` → `UNDER_INSPECTION` | Field Engineer | Read inspector feedback → `Reopen for rework` → upload fresh cycle → resubmit | Rework feedback banner + prior-cycle reference | Feedback summary in `FieldEngineerWorkspace` fires N+1 API calls; reopening cycle requires scrolling past history to find CTA on small screens | Surface sticky `Reopen & Upload New Photos` CTA on mobile; add explicit "Cycle #N supersedes Cycle #(N-1)" banner |
| **13. Acceptance & Progress** | `ACCEPTED` (terminal) | System / PA / QI | Dependent successors auto-recompute; PA overview updates | Progress bar updates; audit event recorded | Progress text uses `approval-pine` green even at `0%`! | Only apply Approval Pine to verified `ACCEPTED` states/100% completion |

### Critical Lifecycle Distinction Audit

| Distinction Pair | Clearly Separated Today? | Exact Evidence / Gap |
|---|---|---|
| **Reservation Confirmation vs. Dependency Readiness** | **Mostly Yes** | `ConflictResultCard` and `WorkPackageWorkspacePage` Overview show `Confirmed zone reservation: Yes/No` separately from `Mandatory prerequisites accepted: X of Y`. *Minor gap:* `WorkRequestFormPanel` preview clears without visually emphasizing that predecessor dependencies are evaluated separately. |
| **Physical Work Completion vs. Evidence Submission** | **Yes** | Two explicit transitions (`Mark Work Completed` → `EVIDENCE_PENDING`, then `Submit for Inspection` → `UNDER_INSPECTION`). |
| **Evidence Submission vs. AI Classification** | **Yes** | Separate tabs (`Evidence` vs `Inspection`), AI explicitly labeled `AI ADVISORY — NON-BINDING`. |
| **AI Classification vs. Human Acceptance** | **COMPROMISED (P0)** | Although layout regions are separate and database tables are distinct, `AIScreeningPanel.tsx` uses **green `#2E6F4E` / `#EDF6F0` / `#22543B` + `checkCircle` icon** for `VISIBLY_SATISFIED` and `COMPLETED` explanation badges — visually mirroring human `ACCEPTED`! |

---

## 7. Dashboard and Navigation Audit

1. **No Global Project Switcher in `AppShell.tsx`:** Once inside `/projects/:projectId/*`, switching projects requires going back to `/projects` (except on `SpatialAnalysisPage` and `MapOverviewPage`, which each invent their own local `<select>`). A compact project switcher in the top header would cut navigation friction dramatically for multi-project PAs, QIs, and CSs.
2. **Hardcoded Regional Copy in Global Shell:** `AppShell.tsx` hardcodes `Chennai · {APP_TIMEZONE_LABEL}` in the sidebar footer and `Asia/Kolkata · {APP_TIMEZONE_LABEL}` in the header, even though `.env` controls `VITE_APP_TIMEZONE` and projects could serve other corridors.
3. **Mobile Navigation Density (`<600px`):** `index.css` turns `.primary-nav` into a 2×2 wrapped grid (`flex: 1 1 calc(50% - 4px)`) inside the dark top bar, consuming ~150px of vertical height above the fold *before* the header and page title! Moreover, `.nav-destination` shrinks to `min-height: 40px` below `599px` (violating the `44px` touch-target minimum). On mobile, a compact top app bar + bottom tab bar (or collapsible menu) with 44px targets would reclaim ~90px for field tasks and maps.
4. **Inconsistent Header Context & Breadcrumbs:** `MembershipsPage` imports both `ProjectSubNav` (which renders breadcrumbs) and standalone `Breadcrumbs`. On `<600px`, `.header-context` is hidden completely, leaving the user with only page title + operator chip.
5. **Project Sub-Nav Depth (`ProjectSubNav.tsx`):** Three stacked tiers appear on `Zones & Analysis` and `Team & Standards` routes (Breadcrumb bar → 5 section tabs → sub-view pill bar). Combined with `AppShell` navigation + page header, that consumes **~300–350px** before actual map/table content on `1440×900` and even more on `1280×800`!
6. **Duplicated Dashboard Logic:** `ProjectAdministratorWorkspace.tsx` and `ProjectDetailPage.tsx` present nearly identical project KPIs, acceptance bars, setup guides, and Needs Attention lists using different visual structures (4 KPI tiles + horizontal bar vs. 5 KPI tiles with embedded bar) and different React Query keys.

---

## 8. Map and Geospatial UX Audit

### What Works Well
- Real Leaflet + Geoman stack with SRID 4326 GeoJSON persistence, `pmIgnore` protections on casings/overlays, safe DOM text-node tooltips, `ResizeObserver` invalidation without viewport resets, immediate non-animated `fitBounds` to prevent teardown races, and metric scale bar.
- Explicit **CARTO Positron** raster z18 `maxNativeZoom` with z22 overzoom, linked OSM/CARTO attribution, and graceful neutral-canvas failure notice with manual retry.
- Distinct SVG stroke dashes + diagonal hatches for `DRAFT`, `ACTIVE`, `SUSPENDED`, `ARCHIVED`, `CONFLICT_DETECTED`, `BLOCKED`, and `NOT_ANALYSED` stipple — never relying on color alone.
- Dedicated `SpatialAnalysisPage` mobile segmented switcher (`Tools` / `Map` / `Results`) keeps the map usable on phones.

### Key Problems Discovered
1. **Legend Placement Contradicts `DESIGN.md` v3.0 (P1):** `MapControlsPanels.tsx` renders `.map-legend-overlay` *floating inside* the map canvas (bottom-right), whereas `DESIGN.md` Section 9 specifies the legend sits **outside the canvas**. On small maps or zoomed-in urban intersections, the legend toggle/body obscures polygon edges and attribution.
2. **Hardcoded Non-Token Spatial Palette (P2):** `mapStyles.ts` and `MapControlsPanels.tsx` hardcode 11 non-token colors (`#0F766E`, `#0D9488`, `#C2410C`, `#EA580C`, `#FDBA74`, `#6D28D9`, `#7C3AED`, `#B45309`, `#FEF3C7`, `#7C2D12`, `#FFEDD5`) — disconnected from `index.css` `@theme`. Note also that buffer purple (`#6D28D9`/`#7C3AED`) sits visually close to `advisory-indigo` (`#56538A`), risking confusion between spatial buffer geometry and AI advisory elements.
3. **Micro-Typography in Map Chrome (P1):** `MapControlsPanels.tsx` contains 13 `<12px` font rules (e.g., `11px` group titles, `11.5px` legend text), and `EvidenceLocationMap.tsx` contains 24 `<12px` rules including an `8px` stale badge dot inside Leaflet `DivIcon` pins!
4. **Dual Mode Controls on `WorkZonesPage` (P1):** First-time Project Administrators face *both* `ProjectZoneModeControl` (`ACTIVE MODE: DYNAMIC` + `Dynamic Zones` / `Static Zones` switch) and a second `Zone mode view:` toggle (`Active (Dynamic)` vs `Static Zones (Pre-configure)`) side-by-side in the header. Without a clear distinction between *changing project execution rules* vs *previewing the other zone catalog*, admins risk accidentally initiating a live project mode switch.
5. **Non-GIS Usability Gaps (P2):**
   - `StaticZoneFormPanel` requires GeoJSON coordinates via a raw `<textarea>` with placeholder JSON; non-GIS users rely on the small `Draw boundary on map` button inside a card inside the sidebar.
   - Drawing mode provides no live polygon **area** (`m²`/`ha`), vertex count, or undo-last-vertex hint in the drafting bar.
   - `MapOverviewPage` destroys and remounts the entire Leaflet instance on project switch via `key={activeProjectId}` instead of updating layers cleanly.
   - Map-to-register sync on `CoordinationPage` is good (zone click filters/selects), but `WorkZonesPage` has no polygon hover highlight synced from the right-hand zone list.
6. **Evidence Location Map Details (P2):** `EvidenceLocationMap.tsx` handles overlapping pins with pixel fan-out offsets (great!), but uses inline HTML strings inside `L.divIcon` with hardcoded colors and `font-size: 8px`/`11px`.

---

## 9. Evidence and Inspection UX Audit

### Verification of the Six Mandatory Concepts

| Concept | Distinctly Represented? | Current UI Surface | Audit Assessment |
|---|---|---|---|
| **1. Visual condition** | Partial (color bug) | `AIScreeningPanel` criterion cards | Plain-language labels exist, **but green `#2E6F4E` + checkmark on `VISIBLY_SATISFIED` mimics human approval.** |
| **2. Location provenance** | Yes (verbose) | `EvidenceLocationSummary` | Clearly labels `CAPTURE_TIME_DEVICE_FIX` vs `SUBMISSION_TIME_DEVICE_FIX` vs `NONE` and self-reported browser disclaimer. Needs tighter outdoor mobile scanning. |
| **3. Geofence verification** | **Inconsistent (P1)** | *Both* `EvidenceLocationSummary` AND `HumanInspectionPanel` card `4b` | Rendered twice with **conflicting colors** for `WITHIN_ZONE` (Survey Blue in `EvidenceLocationSummary`, green `#2E6F4E` in `HumanInspectionPanel`)! |
| **4. Engineering measurement verification** | Yes | `AIScreeningPanel` "Additional Verification Required" | Excellent separation of `INSTRUMENT_OR_DOCUMENT` / `DETERMINISTIC` items as `"Not checked"`. |
| **5. AI advisory result** | Partial (color bug) | `AIScreeningPanel` (`AI ADVISORY — NON-BINDING`) | Dashed indigo wrapper and honest disclaimer are strong, **but internal green/amber hardcoded badges contradict the indigo advisory boundary.** |
| **6. Human inspection decision** | Yes | `HumanInspectionPanel` `HUMAN INSPECTION DECISION` | Physically separate solid-bordered ledger, radio selection, confirm modal, `QUALITY_INSPECTOR` only. |

### Additional Evidence & Inspection Gaps
- **No Upload Progress Indicator:** `EvidenceCaptureComposer.tsx` uploads via `fetch` with no XHR/stream percentage indicator — painful on slow 3G/4G field sites with up to 10 MB images.
- **No Rework Photo Diff / Side-by-Side Comparison:** Quality Inspectors reviewing Submission #2 must click back and forth between `Submission #1` and `Submission #2` tabs, losing visual memory of the defect they flagged.
- **Buried `Re-screen photo` Action:** Placed inside collapsed `<details>` ("Technical details") in `AIScreeningPanel.tsx` (lines 1141–1163), hindering inspectors when a screening result is stale or after an explanation failover.
- **Draft-Loss Protection:** Strong (`DraftNavigationGuardProvider` + `beforeunload` listener + `URL.revokeObjectURL` cleanup). Keep intact!

---

## 10. Visual Design Audit

1. **Visual Hierarchy:** Solid overall *Infrastructure Atlas* character (warm paper `#F4F5F3`, crisp white `#FFFFFF` cards, architectural `1px` borders, ink-blue `#172F3D` sidebar). Weakened on dense pages (`WorkZonesPage`, `CoordinationPage`, `ProjectSubNav`) where 3 stacked headers/bars fight for attention above the fold.
2. **Typography:** `IBM Plex Sans` and `IBM Plex Mono` load cleanly via Google Fonts (verified `HTTP 200` woff2 in live browser audit). Major violation: **203 font declarations below the `12px` minimum** (`DESIGN.md` Section 4), including `8px` (`brand-caption` at 1024–1199px, Leaflet stale pin badge), `9px` (`brand-caption`), `10px` (footer overline, evidence map attribution), `11px`, and `11.5px`.
3. **Color & Visual Identity:** Core palette is restrained, credible, and construction-appropriate — no neon gradients or glassmorphism. Main regressions:
   - **98 hardcoded hex literals** in `.ts`/`.tsx` bypass `@theme` CSS tokens.
   - **Semantic green leakage** (`#2E6F4E`/`#22543B` in AI/geofence; `approval-pine` on invitations and `0%` progress).
   - **Raw amber hues** (`#9A6300`, `#FFF6E5`, `#7A4F00`, `#B45309`, `#FEF3C7`) instead of a single tokenized warning scale (or `fault-rust`).
4. **Component Consistency:**
   - Status badges vary across screens: `WorkPackageStatusBadge` renders icon + humanized label (`Scheduled`, `Awaiting inspection`); `ConflictResultCard` renders bracket prefixes (`[READY]`, `[HELD]`, `[SIGNED]`); `SpatialAnalysisResultsPanel` renders raw uppercase (`PARTIAL_OVERLAP`, `WITHIN_DISTANCE`); `<select>` options in `ProjectsListPage`, `MapOverviewPage`, and `AuditTrailPage` leak raw enums (`(ACTIVE)`, `(UNDER_INSPECTION)`).
   - `ToastProvider` + inline `<Alert>` banners often fire simultaneously on mutations (redundant noise).
   - Button sizing/variants are mostly consistent via `Primitives.tsx`, but raw `<button>` tags still appear in filter pills, mobile pane toggles, and tab strips with diverging heights (`min-h-9`, `min-h-[40px]`, `min-h-11`, `min-h-12`).
5. **Information Density:** Good restraint on `My Workspace` dashboards; *over-dense* on `PlatformAdminPage`, `WorkZonesPage`, and `HumanInspectionPanel` (duplicate geofence card + verbose metadata); *under-informative* on `WorkPackageWorkspacePage`'s `Overview` tab and `QualityInspectorWorkspace` queue rows (missing evidence/readiness quick facts).

---

## 11. Design Consistency and Component Audit

### Component Monolith Inventory (>700 Lines — Primary Refactor Targets in Redesign)

| Lines | File | Excessive Responsibilities Mixed Together |
|---|---|---|
| 1,926 | `features/platform-admin/PlatformAdminPage.tsx` | 3 full tabs, KPI summary, create-project modal, invite/delivery banner, archive/revoke confirm dialogs, system audit table |
| 1,708 | `features/coordination/HumanInspectionPanel.tsx` | Timeline panel, cycle selector, photo viewer + full-view modal, map toggle, duplicate geofence card, AI integration, human decision form + confirm dialog |
| 1,488 | `features/coordination/EvidenceChecklistPanel.tsx` | Checklist progress, requirement rows, rework decision lookup, history, photo viewer modal, reopen-rework modal, upload mutations, draft guard |
| 1,390 | `features/work-zones/WorkZonesPage.tsx` | Dynamic + Static dual-mode map host, directory search, Geoman create/edit forms, GeoJSON parser, transition & unsaved-changes dialogs |
| 1,296 | `features/coordination/WorkPackagesAndReservationsPanel.tsx` | Both registers, search/status/zone/due filters, cancel/assign/reserve dialogs, execution transitions |
| 1,264 | `features/spatial-analysis/SpatialAnalysisPage.tsx` | 4 separate tool parameter forms, abort/staleness manager, overlay builder, mobile pane switcher |
| 1,220 | `features/coordination/AIScreeningPanel.tsx` | History polling, trigger mutation, provider formatting, outcome cards, non-visual specs, fallback routing attempts, raw criterion JSON |
| 1,127 | `features/checklists/ChecklistsPage.tsx` | Activity selector, filterable baseline/override table, create/edit/override modal, deactivate dialog |
| 1,077 | `features/activities/ActivityCompatibilityPage.tsx` | Pair generator, filterable table, impact query, create/edit modal, revert confirm dialog |
| 1,039 | `components/maps/WorkZoneMap.tsx` | Leaflet init, Geoman drawing/editing, SVG hatch/stipple defs, overlays, filter/layer controller |
| 963 | `features/coordination/WorkPackageWorkspacePage.tsx` | Header CTAs, rework/blocked banners, 5-tab router, overview card, dialogs |
| 955 | `features/memberships/MembershipsPage.tsx` | Directory, assign form, edit modal, confirm dialog, duplicate breadcrumbs |
| 919 | `features/coordination/EvidenceCaptureComposer.tsx` | Rear camera stream lifecycle, canvas frame capture, GPS acquisition, file picker, draft list |
| 887 | `features/projects/ProjectDetailPage.tsx` | Duplicated PA KPIs, setup banner, attention list, metadata card, zone-mode panel, edit form, archive modal |
| 870 | `components/maps/EvidenceLocationMap.tsx` | Overlap fan-out geometry, inline HTML divIcon builder, accuracy circles, legend, filter controls |
| 846 | `features/dashboard/ContractorSupervisorWorkspace.tsx` | KPIs, attention list, tabs, filters, Request Work dialog host |
| 835 | `features/contractors/ProjectContractorsPage.tsx` | Roster, attach form, create form, toggle confirm dialog |
| 795 | `features/coordination/DependencyReadinessPanel.tsx` | Readiness card, impact graph lists, add form, remove confirm dialog |
| 789 | `features/dashboard/ProjectAdministratorWorkspace.tsx` | N+1 checklist queries, setup guide, duplicated KPIs, exceptions |

**Standardization Needed:** Extract shared `FilterPillGroup`, `StatusBadge` (single canonical API replacing 6 helper variants + bracket prefixes), `ConfirmDialog` (replacing 10+ duplicated `useEffect` `showModal`/`close` wrappers), `EmptyState`, `PageHeader`, `SectionTabs` (WAI-ARIA roving tabindex), and `MetricCard` primitives.

---

## 12. Mobile and Responsive Audit

### Reference Viewports Evaluated

| Viewport | Live Browser (Unauthenticated) | Code / CSS Breakpoint Audit (Authenticated Surfaces) |
|---|---|---|
| **1440×900** (Desktop) | `/login` & `/invitations/accept`: **0 overflow**, crisp 50/50 split | Full 216px rail + 3-tier `ProjectSubNav` squeezes vertical map height on `WorkZonesPage` / `SpatialAnalysisPage`; `coordination-layout` row split only activates at `min-width: 1400px`! |
| **1280×800** (Laptop) | `/login`: **0 overflow**, balanced above-the-fold fit | **Critical vertical squeeze:** 64px header + 3-tier `ProjectSubNav` + `workspace-heading` leaves <500px for map canvas on 800px height! `workbench` drops below `coordination-layout` (only splits ≥1400px). |
| **768×1024** (Tablet) | `/login`: **0 overflow**; minor orphan `"QA"` wrap in footer | Horizontal nav activates `<1024px`, 44px controls apply to `.ui-button`/`.ui-field`, 16px inputs prevent iOS zoom. Map legend overlay can crowd bottom-right controls; `zone-inspector` stacks below map. |
| **390×844** (Mobile) | `/login`: **0 overflow**, roles disclosure clean. **`/invitations/accept`: cramped horizontal input+button row truncating placeholder.** | **Nav chrome eats ~150px** (`2×2` grid); `.nav-destination` drops to **`min-height: 40px`** (`index.css:1310`); `.header-context` hidden; tables convert cleanly via `@container (width < 540px)`. Field Engineer CTAs properly bumped to `min-h-12`. |
| **360×800** (Compact Mobile) | `/login`: **0 overflow**; `844.4px` height triggers slight vertical scroll | `nav-destination` uses `min-width: 84px; font-size: 11.5px` (`index.css:1357`) — tight for `"Work-Zone Map"` and `"Operator Profile"` labels. |

*Note:* During dev-server runs, the floating Vite+ devtools badge sits at bottom-left (`@vitejs/devtools` enabled in `vite.config.ts`), which is dev-only and absent in production builds.

---

## 13. Accessibility Audit

> **Disclaimer:** This is **not** a WCAG 2.2 AA conformance certification. Full assistive-technology (NVDA/VoiceOver), live authenticated keyboard walkthroughs, and automated `axe` checks on authenticated views were not run in this read-only audit.

### WCAG 2.2 AA Gaps Identified
- **SC 1.4.3 Contrast / Readability & Token Discipline:** 203 font declarations `< 12px` (down to `8px` in brand caption and Leaflet stale badge) hurt readability under outdoor glare and low-vision zoom.
- **SC 1.4.1 Use of Color (Borderline):** Hardcoded green `#2E6F4E` + checkmark on AI `VISIBLY_SATISFIED` blurs semantic differentiation with human `ACCEPTED`. Map layers *do* properly pair dash/hatch patterns with color (strength!).
- **SC 2.5.8 Target Size (24×24 CSS px AA; `DESIGN.md` targets 44×44 `<1024px`):**
  - `.nav-destination` drops to **`min-height: 40px`** at `max-width: 599px` (`index.css:1310`).
  - `SpatialAnalysisPage` mobile pane toggle uses **`min-h-[40px]`**.
  - `.map-legend-toggle` uses `36px` desktop (`44px` `<1024px`).
  - `ToastProvider` dismiss button is `h-8 w-8` (`32px`).
- **SC 3.3.2 Labels or Instructions:** `/invitations/accept` missing-token input has no visible `<label>` (only `aria-label` + truncated placeholder on 390px). `/login` hides `*` with `aria-hidden="true"` inside `"Fields marked with * are required."`.
- **SC 4.1.2 Name, Role, Value / Focus Management:**
  - `StaticZoneFormPanel` omits `aria-invalid` and `aria-describedby` on individual inputs.
  - Multiple dialogs rely on duplicated `useEffect` `showModal()`/`close()` guards with inconsistent focus-return verification (centralize in shared `Dialog` controller!).
- **Strengths Observed:** Skip link visible on focus, `3px` focus outline with `3px` offset, WAI-ARIA `role="tablist"` with roving tabindex on `PlatformAdminPage`, `SpatialAnalysisPage`, and `WorkPackageWorkspacePage`, `aria-live="polite"` toast region, `role="alert"` / `role="status"` announcements, and `prefers-reduced-motion: reduce` override in `index.css`.

### Jakob Nielsen's 10 Usability Heuristics Summary

| Heuristic | Rating | Grounded Assessment |
|---|---|---|
| 1. Visibility of system status | **Strong / Partial** | Freshness bar, status badges, and polling are good; missing upload progress %, offline field banner, and audit cache invalidation bug hurt trust. |
| 2. Match between system & real world | **Partial** | Recent humanization helped, but `[HELD]`/`[SIGNED]`, `PARTIAL_OVERLAP`, `Submission UUID`, `#token=...`, and GeoJSON textarea leak developer vocabulary. |
| 3. User control & freedom | **Strong** | Unsaved-draft nav guard, `beforeunload`, polygon discard confirm, and modal cancel work well; `Mark Work Completed` needs a safety confirm. |
| 4. Consistency & standards | **Weak** | Dual `WITHIN_ZONE` colors, green on AI & invitations, 3 badge formats, 2 dashboard layouts, 4 `GET /projects` query keys. |
| 5. Error prevention | **Strong** | Fail-closed rules, server-side transitions, archive blockers, email-locked invites, destructive confirm dialogs. |
| 6. Recognition rather than recall | **Partial** | Setup guide and photo guides are great; QI queue lacks summary cues, rework lacks side-by-side compare, `AuditTrailPage` asks for raw UUID. |
| 7. Flexibility & efficiency of use | **Partial** | URL-synced filters and `Next pending inspection` shine; no global project switcher, no keyboard shortcut hint, no matrix view for compatibility rules. |
| 8. Aesthetic & minimalist design | **Partial** | Clean *Infrastructure Atlas* base palette, undermined by 3-tier nav chrome, duplicate geofence card, and verbose technical text before disclosure. |
| 9. Help users recognize & recover from errors | **Strong** | `ConflictResultCard` explains all 3 reasons + suggests recovery; `RouteErrorBoundary` catches dynamic chunk errors. |
| 10. Help & documentation | **Partial** | `/login` role explainer and inline photo guides are helpful; no contextual in-app help popover for zone modes, fail-closed compatibility, or geofence accuracy limits. |

---

## 14. Motion and Animation Audit

- **Current Implementation:** Restrained `120ms` color/border transitions (`index.css`), immediate non-animated Leaflet `fitBounds` (`animate: false`), no tile fade/marker bounce, `animate-spin` only on session/workspace initialization spinners, plus global `@media (prefers-reduced-motion: reduce)` clamping durations to `0.01ms`. One exception: `ProjectAdministratorWorkspace.tsx` and `ProjectDetailPage.tsx` use `transition-all` on progress bars, and `PlatformAdminPage.tsx` / `ProjectDetailPage.tsx` use `scrollIntoView({ behavior: 'smooth' })`.
- **Where Purposeful Motion Would Help Redesign:**
  - Drawer/sheet slide & fade (`160–200ms`, `cubic-bezier(0.2, 0, 0, 1)`) for mobile Request Work / Inspector sheets so spatial context isn't jarring.
  - Subtle opacity/transform transition (`140ms`) on tab panel content switches and toast enter/exit.
  - Smooth upload progress bar width (`transform: scaleX(...)` — GPU-composited) without `transition-all`.
  - Keep **zero** map zoom/pan/tile animations (per `DESIGN.md` to avoid teardown race conditions and motion sickness on field tablets).
  - Keep **zero** animated counters, glowing live dots, or parallax.

---

## 15. Performance and Perceived-Speed Audit

### Verified Production Bundle Output (`vite build` — 991 ms)

| Chunk | Raw Size | Gzip Size | Observation |
|---|---:|---:|---|
| `index-DYF9UOm_.js` | **489.33 kB** | **137.40 kB** | Heavy eager entry (approaching Vite's 500 kB warning threshold!) — eagerly loads `MyWorkspacePage` + all 4 role workspaces + `ProfilePage` + `LoginPage` + `AcceptInvitationPage`. |
| `WorkZoneMap-DJS-N5VX.js` | **313.93 kB** | **82.13 kB** | Leaflet + Geoman bundled together; read-only map views (`MapOverviewPage`, `SpatialAnalysisPage`, `WorkZonePreviewDialog`) download polygon-drawing Geoman code they never use! |
| `WorkPackageWorkspacePage-BIvpN4Cr.js` | **190.37 kB** | **42.27 kB** | Pulls in all 5 tab panels (`Evidence`, `Inspection`, `AIScreening`, `Dependency`, `History`) in a single chunk regardless of active tab. |
| `MapFurniture-Dsv15uF3.js` | **156.96 kB** | **46.42 kB** | Shared Leaflet core. |
| `index-D6nNWjKo.css` | **71.81 kB** | **14.06 kB** | Largest stylesheet; audit duplicate utility/component rules. |
| `WorkZoneMap-Dy_futJD.css` + `MapFurniture-*.css` | **40.32 kB** | **12.85 kB** | Leaflet + Geoman CSS. |

*(Core Web Vitals such as LCP/INP/CLS were **not** instrumented or fabricated.)*

### Runtime & Fetching Bottlenecks Identified in Code
1. **React Query Key Fragmentation (`GET /projects`):** `['projects', 'my-workspace']`, `['projects', 'map-overview']`, `['projects', 'spatial-analysis-switcher']`, and `['projects', statusFilter, offset]` prevent cache reuse across routes.
2. **Audit Cache Invalidation Bug:** `ActivityCompatibilityPage` & `ChecklistsPage` invalidate `['audit-events', projectId]`, missing `AuditTrailPage`'s `['project-audit-events', projectId, ...]`.
3. **Request Waterfall (`MembershipsPage.tsx`):** `projectApi.get` waits for `membershipsQuery.isSuccess`.
4. **N+1 Queries on Dashboards:**
   - `ProjectAdministratorWorkspace.tsx` fires `GET /activities/{id}/evidence-requirements` once **per active activity**.
   - `FieldEngineerWorkspace.tsx` fires `GET .../inspection-decisions` once **per `REWORK_REQUIRED` work package**.
5. **Unbounded Evidence Image Blobs:** `HumanInspectionPanel.tsx` fetches full-resolution originals (up to 10 MB / 12,000px!) via `downloadEvidenceContent` even for inline preview panes (no thumbnail endpoint currently exists — *new backend capability* if desired later).
6. **Map Remount on Switch:** `MapOverviewPage` uses `key={activeProjectId}`, destroying and recreating the Leaflet instance unnecessarily.

---

## 16. Commercial Product Experience Audit

| Area | Current State | Redesign Improvement (No New Backend) | New Product Feature (Requires Backend) |
|---|---|---|---|
| **First-Time Onboarding** | Good `/login` role explainer + PA 5-step guide | Extend guided empty states to CS/FE/QI; persist PA guide until fully staffed | Interactive walkthrough / sample read-only sandbox project |
| **Global Search & Command Jump** | Per-page search fields only | Add URL-backed jump/filter consistency + recent projects in header switcher | Cross-project full-text search endpoint |
| **Notifications & Alerts** | Ephemeral toasts + dashboard triage | Add persistent top-bar "Attention Count" badge summarizing open role tasks (reusing loaded queries) | Server-persisted notification inbox + email/push digests |
| **Trust & Transparency** | Strong append-only & SHA-256 ethos | Fix semantic green leaks, unify geofence visuals, show explicit "Read-only" & "Archived" mode bars | Cryptographic signing / C2PA camera provenance |
| **Account & Help Access** | Minimal `/profile`; contact-admin text on `/login` | Add role/project membership summary card in `/profile`; contextual `?` help popovers on zone mode, 3D conflicts, and geofence limits | Self-service password reset, SSO/OIDC, admin user-creation UI |
| **Multi-Region Readiness** | Hardcoded `Chennai` / `Asia/Kolkata` strings | Read timezone label strictly from config; remove hardcoded city name from global shell | Per-project timezone & default map center stored in `projects` table |

---

## 17. Detailed Findings Register

| ID | Sev | Screen / Route | Role | Exact Problem & Supporting Evidence | User / Business Impact | Recommended Change | Complexity | Deps / Risk | Validation |
|---|---|---|---|---|---|---|---|---|---|
| **F-01** | **P0** | `AIScreeningPanel.tsx:42,76,1029`; `HumanInspectionPanel.tsx` (`WITHIN_ZONE`) | QI, PA, FE, CS | Hardcoded green `#2E6F4E`/`#EDF6F0`/`#22543B` + `checkCircle` icon used for AI `VISIBLY_SATISFIED`, `COMPLETED` explanation run, `SUCCESS` attempts, and geofence `WITHIN_ZONE` (while `EvidenceLocationSummary.tsx` renders `WITHIN_ZONE` in **Survey Blue**). | Directly violates `DESIGN.md` v3.0 & domain invariant #7: blurs advisory AI/geofence checks with legally binding human `ACCEPTED` sign-off; creates conflicting meaning for `WITHIN_ZONE`. | Replace AI green/checkmarks with `advisory-indigo` / neutral `graphite` + non-approval icons (`activity`/`eye`/`info`). Standardize `WITHIN_ZONE` to `survey-blue` across *all* components. | S | None / Low (update tests asserting classes) | Component test + visual diff confirming zero green hex outside `approval-pine` human `ACCEPTED` |
| **F-02** | **P1** | `PlatformAdminPage.tsx:66`; `AuditTrailPage.tsx:29-30`; `ProjectAdministratorWorkspace.tsx:595`; `ProjectDetailPage.tsx:470` | Platform Admin, PA, QI | `approval-pine` green misused on invitation `ACCEPTED` status, `PROJECT_ADMIN_INVITATION_ACCEPTED` audit events, and **`0%` / `0` accepted** progress text. | Dilutes Approval Pine's exclusivity for persisted human QA acceptance; visually falsely signals "good/green" at 0% completion. | Use `survey-blue` for invitation acceptance; match strictly `action === 'HUMAN_INSPECTION_ACCEPTED'`; use `graphite-900` for `<100%` progress text. | S | None / Low | Static grep for `approval-pine` + unit tests |
| **F-03** | **P1** | 26 files (`index.css`, `EvidenceLocationSummary`, `EvidenceLocationMap`, `AuditTrailPage`, `AIScreeningPanel`, `MapControlsPanels`, etc.) | All 5 roles (worst: FE outdoors) | **203 occurrences of font sizes `< 12px`** (down to `8px` in `.brand-caption` and `DivIcon` stale badge), violating `DESIGN.md` v3.0 12px floor. | Reduces legibility on outdoor mobile devices, tablets, and zoomed displays. | Establish minimum `12px` typography token (`--text-xs: 0.75rem`) and migrate all 203 occurrences. | M | Layout wrap checks on tight tables/pins | Regex scan = 0 `<12px` + 360/390/768/1440 visual check |
| **F-04** | **P1** | `MapControlsPanels.tsx`, `index.css:980-1035` | All roles | Map legend renders inside canvas (`.map-legend-overlay`), obscuring polygon edges/attribution and violating `DESIGN.md` v3.0 outside-canvas requirement. | Users cannot read full corridor boundaries cleanly without collapsing the legend; violates design contract. | Move legend strip cleanly below the canvas container in `WorkZoneMap`, keeping compact toggle on `<768px`. | M | Map height math | Visual check at 1440, 1280, 768, 390 |
| **F-05** | **P1** | `HumanInspectionPanel.tsx` (left `EvidenceLocationSummary compact` + right card `4b`) | QI, PA | Location provenance & geofence status + `Re-evaluate` button are rendered **twice** in the same inspection view with conflicting badge styling. | Wastes sticky column space, creates visual clutter, and confuses inspectors with diverging labels/colors. | Keep photo metadata concise under the image; make card `4b` the single authoritative Location & Geofence Verification panel. | S | Keep `data-geofence-status` test hooks | `P0`/`P1`/inspection tests + visual walkthrough |
| **F-06** | **P1** | `ActivityCompatibilityPage.tsx`, `ChecklistsPage.tsx` vs `AuditTrailPage.tsx` | PA, QI | Compatibility/Checklist mutations invalidate `['audit-events', projectId]`, whereas `AuditTrailPage` queries `['project-audit-events', projectId, ...]`. | Navigating to Audit Trail immediately after rule/checklist edits shows stale events until manual refresh. | Centralize React Query key factories (`src/services/queryKeys.ts`) and fix invalidation key. | S | None / Low | Vitest integration test + live edit→audit check |
| **F-07** | **P1** | `WorkZonesPage.tsx` header (`ProjectZoneModeControl` + `Zone mode view` toggle) | PA | Two adjacent mode-switching toggle groups (`ACTIVE MODE: DYNAMIC` mutates live project config; `Zone mode view` switches read-only preview). | High risk of accidental live project mode switch by first-time administrators. | Separate "Project Zone Mode" setting into an explicit Project Settings drawer/card (with badge indicator on map) and label map toggle `"View Catalog: Dynamic | Static"`. | M | Preserve mode validation modal | Usability check + `WorkZonesPage.test.tsx` |
| **F-08** | **P1** | `AppShell.tsx` + `index.css:1300-1365` | All 5 roles (worst: FE mobile) | No global project switcher; mobile `<600px` wraps 4 nav items into a tall 2×2 grid (~150px) and drops `.nav-destination` to `min-height: 40px` (`<44px`). | Loses prime vertical space on 390×844 field phones; breaks 44px touch target requirement; forces trips back to `/projects`. | Add slim header project switcher on desktop/tablet; use compact mobile top bar + bottom nav / menu drawer with strict `44px` targets. | M | Route nav tests | 360/390/768/1440 visual + touch-target check |
| **F-09** | **P1** | `PlatformAdminPage` (1,926 lines) + 10 other >950-line files | Engineering / Redesign speed | 11 monolithic files mix state, API calls, modals, tables, and layouts; `index-*.js` entry is `489.33 kB` and `WorkZoneMap-*.js` bundles Geoman for read-only views. | High regression risk, slow redesign velocity, unnecessary mobile payload (Geoman on view-only maps). | Decompose into feature subcomponents, centralize `ConfirmDialog` & `StatusBadge`, lazy-load role workspaces & split Geoman editor from read-only map viewer. | L | High touch area — slice carefully | `typecheck`, `lint`, full Vitest, bundle size report |
| **F-10** | **P1** | `AIScreeningPanel.tsx:1141-1163` | QI, PA | `Re-screen photo` action is buried inside collapsed `<details>` ("Technical details"). | Inspectors cannot easily discover re-run screening after failover or updated policy. | Place quiet secondary `Re-screen photo` button in the panel header action row when `isCompletedLatest` and user has `ai_screening:run`. | S | Preserve dedup semantics | `AIScreeningPanel.test.tsx` + manual test |
| **F-11** | **P2** | `AcceptInvitationPage.tsx` (verified live at `390×844`) | Invited PA | Missing-token form keeps `<input>` (`173.9px`) and `Verify Invitation` (`126.9px`) side-by-side at `390px`, truncating placeholder `"Paste invitation toke"`; no visible `<label>`. | Broken mobile onboarding polish; poor accessibility without visible label. | Stack vertically below `640px`, add explicit `<label htmlFor=...>`, clarify copy without `#token=` jargon. | S | None / Low | Live browser check at `360×800` & `390×844` |
| **F-12** | **P2** | `ProjectAdministratorWorkspace.tsx` vs `ProjectDetailPage.tsx` | PA | Duplicated KPIs, progress bars, setup guides, and Needs Attention blocks with inconsistent layouts (4 vs 5 cards) and mismatched query keys (`''` vs `'overview'`). | Visual inconsistency and duplicate API calls. | Extract shared `ProjectOperationalSummary` component and unified query key. | M | Test selector preservation | `RoleAwareWorkspaces` & `ProjectsPages` tests |
| **F-13** | **P2** | `AuditTrailPage.tsx`, `ConflictResultCard.tsx`, `SpatialAnalysisResultsPanel.tsx`, `<select>` options | All roles | Mixed vocabulary: `Audit Log` (vs `AUDIT HISTORY — APPEND ONLY`), `[HELD]`/`[SIGNED]` bracket prefixes, raw uppercase `PARTIAL_OVERLAP`, `(UNDER_INSPECTION)` in dropdowns, raw `Submission UUID` text input. | Unpolished POC feel; increases cognitive load for non-technical construction operators. | Standardize human-friendly labels via single `statusLabels.ts` registry; replace UUID text input with submission dropdown. | M | Check tests asserting exact text | Grep raw enums in JSX + Vitest updates |
| **F-14** | **P2** | `EvidenceCaptureComposer.tsx` | FE | No byte-level upload progress indicator for multipart uploads up to 10 MB; no offline/reconnection banner. | Field engineers on slow cellular links cannot tell if a 6 MB photo is uploading or stalled. | Use `XMLHttpRequest` upload progress event (`onprogress`) + `navigator.onLine` subtle banner. | M | Multipart auth headers / refresh | Throttled network test in browser |
| **F-15** | **P2** | `HumanInspectionPanel.tsx` (rework cycles) | QI | Multi-cycle rework shows one cycle at a time with no side-by-side comparison. | Forces inspectors to toggle back and forth to verify whether requested corrections were fixed. | Add optional "Compare with previous cycle" split view modal/toggle. | M | Read-only blob fetch caching | Manual multi-cycle walkthrough |
| **F-16** | **P2** | `mapStyles.ts`, `MapControlsPanels.tsx`, `AIScreeningPanel.tsx` | All roles | 98 hardcoded hex literals bypass CSS tokens, including 11 non-token spatial-analysis colors (purple buffer clashes with indigo AI advisory) and amber `#9A6300`/`#FFF6E5`/`#7A4F00`. | Theme drift; risk of semantic color collisions. | Add dedicated `--color-map-*` and `--color-warning-*` tokens in `@theme` and reference via `mapColor()`. | S | Keep contrast AA ≥ 4.5:1 | Static hex audit + contrast check |
| **F-17** | **P2** | `ProjectAdministratorWorkspace.tsx`, `FieldEngineerWorkspace.tsx`, `MembershipsPage.tsx` | PA, FE | N+1 checklist config queries (PA), N+1 rework decision queries (FE), and sequential `project` waterfall after `memberships` (`MembershipsPage`). | Slower perceived page loads on larger projects/queues. | Parallelize `MembershipsPage` queries; *(future backend enhancement: batch checklist/rework summaries into list endpoints).* | S (FE) / M (BE) | Keep existing endpoints working | Network tab waterfall audit |
| **F-18** | **P2** | `WorkRequestFormPanel.tsx`, `ActivityCompatibilityPage.tsx`, `StaticZoneFormPanel.tsx` | CS, PA | `datetime-local` offers no visual busy-slot timeline; compatibility rules lack N×N matrix view; static zone form exposes raw JSON without per-field `aria-invalid`. | Slower scheduling/setup for first-time admins and supervisors. | Add zone-occupancy strip above time pickers; add matrix view toggle for rules; add `aria-invalid`/`aria-describedby` in `StaticZoneFormPanel`. | M | Preserve form validation & payloads | Unit + live keyboard check |
| **F-19** | **P2** | `ProjectSubNav.tsx`, `SpatialAnalysisPage.tsx`, `ToastProvider.tsx` | All roles | 3-tier vertical chrome squeezes 1280×800 maps; `SpatialAnalysisPage` mobile pane toggle (`40px`) and toast dismiss (`32px`) fall below `44px`; `MembershipsPage` renders duplicate breadcrumbs. | Wasted viewport height on laptops; sub-44px mobile controls; redundant breadcrumbs. | Merge breadcrumb + project context into compact 1-row bar; bump mobile pane/dismiss targets to `44px`; remove duplicate `<Breadcrumbs />` in `MembershipsPage`. | S–M | Nav test updates | `1280×800` & `390×844` measurement |
| **F-20** | **P2** | `AppShell.tsx`, `MapOverviewPage.tsx`, `WorkZonesPage.tsx` | All roles | Hardcoded `Chennai` / `Asia/Kolkata` labels in global shell; `MapOverviewPage` remounts Leaflet via `key={activeProjectId}`. | Looks tied to one demo city rather than a commercial multi-city SaaS; flicker when switching projects. | Read timezone/center labels strictly from config; update GeoJSON layers in-place without remounting Leaflet. | S | Preserve initial fit behavior | Switch-project flicker check |
| **F-21** | **P3** | `LoginPage.tsx` (live verified) | Public | `"Fields marked with <span aria-hidden='true'>*</span> are required."` reads awkwardly in screen readers; 768px footer wraps orphan `"QA"`; `360×800` height `844.4px` triggers slight scroll. | Minor accessibility announcement & polish flaw. | Add `<span className="sr-only">asterisk</span>`; tweak 768px breakpoint / footer copy. | S | None | Screen-reader + live check |
| **F-22** | **P3** | `FieldEngineerWorkspace.tsx`, `ProfilePage.tsx`, `ContractorSupervisorWorkspace.tsx` | FE, CS, All | `Mark Work Completed` fires without confirm sheet; `ProfilePage` forces logout on password change without explicit confirmation; CS attention list silently caps at `.slice(0, 5)`. | Accidental taps on gloved mobile; surprise session loss; hidden extra exceptions. | Add concise confirm step for terminal/forced-logout actions; add `"Showing 5 of N — View all"` link. | S | Update workspace tests | Component tests + mobile tap check |
| **F-23** | **P3** | `ScreeningAdvisory.tsx` (legacy unused?) | Dev/DS | Verify dead/legacy components (`ScreeningAdvisory.tsx`) alongside active `AIScreeningPanel.tsx`; `ProjectSubNav` shows admin tabs to read-only roles. | Maintenance confusion & unnecessary nav noise for FE/CS. | Audit usage, archive/remove dead components during refactor; group read-only standards subtly for non-PAs. | S | Run full Vitest after cleanup | Dead-export check + role nav test |

---

## 18. Prioritized Redesign Requirements

1. **Wave 1 — Trust, Tokens & Correctness (P0/P1 Quick Wins):** Fix F-01 (AI/geofence green removal), F-02 (`approval-pine` scoping), F-03 (`≥12px` typography floor), F-05 (remove duplicate geofence card), F-06 (query key factory + audit cache invalidation), F-10 (surface `Re-screen photo`), F-11 (mobile `/invitations/accept`), F-16 (tokenize map & warning colors).
2. **Wave 2 — Shell, Navigation & Responsive Re-Architecture (P1):** Fix F-04 (legend outside map canvas), F-08 (global project switcher + compact 44px mobile nav), F-19 (collapse 3-tier `ProjectSubNav` to gain vertical height on `1280×800`), F-20 (remove hardcoded `Chennai` copy + stop Leaflet remounting).
3. **Wave 3 — Design System & Monolith Decomposition (P1/P2):** Fix F-09 (split the 11 >950-line files; build shared `StatusBadge`, `ConfirmDialog`, `PageHeader`, `MetricCard`, `EmptyState`, `FilterPillGroup`), F-12 (unify PA workspace & project detail summary), F-13 (single humanized label registry).
4. **Wave 4 — High-Craft Workflows & Field Polish (P2/P3):** Fix F-07 (clarify Dynamic/Static mode UX), F-14 (upload byte progress + offline banner), F-15 (rework cycle side-by-side compare), F-18 (zone-occupancy timeline strip + compatibility matrix view + accessible Static Zone form), F-21–F-23 (confirmations, copy polish, lazy-splitting Geoman).

---

## 19. Proposed Information Architecture

Keep **all existing URLs unchanged** (zero breaking bookmarks/links), while streamlining mental navigation into **one persistent shell**:

- **Global Sidebar (Desktop 216px / Laptop 184px) & Compact Mobile Bar + Bottom Nav (<1024px):**
  - Brand Header
  - **Compact Global Project Switcher** *(for users with ≥1 project membership; jumps directly to active section in target project)*
  - Primary Destinations: `My Workspace` · `Work-Zone Map` · `Projects` · `Platform Admin` *(Platform Admin only)*
  - Footer: `Operator Profile` · Active Timezone (config-driven, no hardcoded city) · `Sign out`
- **Project Workspace Header (1 compact row instead of 3 stacked tiers!):**
  - Breadcrumb (`Projects / [Project Name]`) + compact Status/Mode/Role badges + primary contextual action
  - Single horizontal underline tab bar: `Overview` · `Work & Schedule` · `Zones` *(with clean segmented toggle `Registry & Map | Spatial Analysis`)* · `Configuration` *(Contractors, Team, Activity Rules, Checklists — collapsed/read-only label for CS/FE)* · `Audit` *(PA/QI only)*
- **Work-Package Detail Workspace (`.../work-packages/:wpId`):**
  - Sticky slim header (Title + Status + 1 primary role CTA + Back link) + 5 clean tabs (`Overview` · `Planning` · `Evidence` · `Inspection` · `History`)
  - `Overview`: Horizontal lifecycle stepper (`Requested → Reserved → Ready → Work → Evidence → Inspection → Accepted`) + concise Blocker / Evidence / Last Decision cards.

---

## 20. Functional Preservation Requirements (Feature-Preservation Matrix)

| Existing Capability | Must Preserve? | Non-Negotiable Constraints |
|---|---|---|
| Invitation-only auth + refresh cookie + Origin CSRF | **YES** | Never add open self-registration or store JWTs in `localStorage`. |
| Platform Admin project provisioning & PA onboarding | **YES** | Preserve `direct`, `invite`, `self`, SMTP fallback one-time URL, last-admin revoke protection. |
| Dual-mode zones (`DYNAMIC` ↔ `STATIC`) | **YES** | Preserve pre-configuration, boundary immutability on Static, cross-mode allocation warnings. |
| Leaflet + Geoman drawing/editing + GeoJSON fallback | **YES** | Preserve SRID 4326 validation, `leafletGlobal` import order, z18 `maxNativeZoom`, no zoom/tile animations. |
| Spatial Analysis (Intersection, Proximity, Distance, Buffer) | **YES** | Preserve abort-on-switch staleness guards and temporary non-persisted overlays. |
| 3D Conflict Check & Advisory Preview | **YES** | Preserve spatial/temporal/compatibility separation, fail-closed unconfigured rule, `pg_advisory_xact_lock`. |
| Task Dependencies & Readiness Gating | **YES** | Preserve cycle check, mandatory predecessor `ACCEPTED` gate, impact graph (hidden for FE). |
| Evidence Checklist, Camera Capture, GPS & SeaweedFS | **YES** | Preserve JPEG/PNG limits, SHA-256 verification, draft-loss guards, capture vs submission-time provenance. |
| Advisory PostGIS Geofencing | **YES** | Preserve advisory disclaimer, staleness detection, manual `Re-evaluate` for PA/QI. |
| Dual-Chain Advisory AI Screening (optional) | **YES** | Default `false`, `is_advisory: true`, honest disabled/`FAILED`/`PENDING` states, Chain B tentative framing. |
| Human QA Inspection & Rework Cycles | **YES** | Exclusive `QUALITY_INSPECTOR` authority, immutable prior cycles, mandatory rework reasons. |
| Append-Only Audit Trail | **YES** | Insert-only, UTC serialization + Asia/Kolkata display helpers, no edit/delete controls. |

---

## 21. Technical Risks and Dependencies

- **Existing Uncommitted Working Tree:** `git status` shows modified AI-03 & inspection files (`AIScreeningPanel.tsx`, `HumanInspectionPanel.tsx`, etc.). Redesign implementation must coordinate cleanly with owner changes rather than overwriting them.
- **Test Selector Coupling:** 43 frontend test files assert specific `aria-label`s, headings (e.g. `HUMAN INSPECTION DECISION`, `AI ADVISORY — NON-BINDING`), and `data-geofence-status` hooks. Redesign must keep semantic hooks intact and never weaken tests.
- **Leaflet + Geoman Lifecycle:** Changing map container mounting or CSS flex constraints (`min-w-0 min-h-0`) risks zero-height maps or stale event listeners — verify across all 3 map views (`MapOverview`, `WorkZones`, `SpatialAnalysis`) + `EvidenceLocationMap`.
- **`gemini-3.1-flash-lite` Shutdown (May 7, 2027):** Operational AI dependency unrelated to visual UI, tracked in `docs/KNOWN-LIMITATIONS.md`.
- **No Automated E2E Runner:** Redesign verification currently relies on Vitest + `axe-core` + manual `/browser` walkthroughs. Adding Playwright for the 5-role golden path would significantly lower regression risk during a major redesign.

---

## 22. Suggested New Design-System Requirements

1. **Token Architecture (`frontend/src/index.css` `@theme`):**
   - Retain *Infrastructure Atlas* core tokens (`paper-100`, `drafting-0`, `survey-50`, `graphite-*`, `line-*`, `navigation`, `survey-blue-*`, `hazard-crimson-*`, `approval-pine-*`, `advisory-indigo-*`, `fault-rust-*`).
   - **Add explicit tokens** for: `--color-warning-700`/`100` (eliminating raw amber `#9A6300`/`#FFF6E5`/`#7A4F00`), `--color-map-comparison`, `--color-map-nearby`, `--color-map-overlap`, `--color-map-buffer` (non-clashing with `advisory-indigo`!), and `--text-xs: 0.75rem` (**strict 12px minimum**).
   - **Enforcement rule:** ESLint/style check banning raw `#hex` outside `@theme` / `mapTheme.ts` fallbacks and banning `approval-pine` outside `human_decision === 'ACCEPTED'` and `HUMAN_INSPECTION_ACCEPTED`.
2. **Core Primitive Library (`components/ui/`):**
   - `StatusBadge` (unified enum → `{label, tone, icon}`, zero bracket prefixes, WCAG AA contrast)
   - `ConfirmDialog` (owns `showModal`/`close`, backdrop, Escape, focus return, loading lock)
   - `PageHeader` & `SectionTabs` (WAI-ARIA roving tabindex, uniform `44px` `<1024px`)
   - `MetricCard` (unified across `My Workspace` & `Project Overview`)
   - `FilterBar` & `EmptyState` & `InlineNotice` (single feedback pattern reducing toast+banner duplication)
   - `ProgressBar` (GPU `scaleX`, never `approval-pine` below 100% human acceptance)
3. **Motion Tokens:** `--duration-fast: 120ms` (color/hover), `--duration-panel: 180ms` (sheets/drawers), `--ease-standard: cubic-bezier(0.2, 0, 0, 1)`, zero map/counter animations, global `prefers-reduced-motion` guard.
4. **Touch & Density Rules:** `40px` desktop min control height, **`44px` `<1024px` everywhere** (no exceptions for compact buttons, legend toggles, toast close, or mobile tabs), `16px` mobile inputs.

---

## 23. Production-Readiness UX Checklist

- [ ] Zero green (`approval-pine` or hardcoded green) on AI outcomes, geofence checks, invitations, or `<100%` metrics.
- [ ] Zero hardcoded hex literals outside `@theme` / `mapTheme.ts` fallbacks.
- [ ] Zero font sizes `< 12px` across all CSS/TSX/Leaflet `DivIcon` templates.
- [ ] Map legend sits outside map canvas across `WorkZones`, `MapOverview`, `SpatialAnalysis`, `Coordination`.
- [ ] Single authoritative Location & Geofence card on `HumanInspectionPanel`.
- [ ] Single React Query key factory (`queryKeys.ts`) with verified cache invalidations across Audit/Rules/Checklists.
- [ ] All interactive targets `>= 44×44 CSS px` at `768px`, `390px`, and `360px`.
- [ ] Upload byte-progress indicator and offline/retry feedback on field evidence uploads.
- [ ] All 5 roles verified via live authenticated browser walkthrough at `1440×900`, `1280×800`, `768×1024`, `390×844`, `360×800`.
- [ ] Bundle split: initial entry `< 250 kB` raw; Geoman excluded from read-only map routes.
- [ ] `npm run typecheck`, `npm run lint`, `npm test -- --run`, and `npm run build` all pass with zero weakened assertions.

---

## 24. Final Redesign Recommendations & Matrix

### Design Redesign Requirement Matrix

| Current Implementation | Identified Problem | Required Redesign | Functional Risk | Verification |
|---|---|---|---|---|
| `AIScreeningPanel.tsx` green `#2E6F4E` + `checkCircle`; `HumanInspectionPanel.tsx` `WITHIN_ZONE` green | Blurs advisory AI/geofence with binding human `ACCEPTED` (**F-01**) | Switch AI outcomes to `advisory-indigo` / neutral; standardize `WITHIN_ZONE` to `survey-blue` everywhere | Low (class/icon update) | Unit test + visual audit of AI/inspection states |
| `approval-pine` in `PlatformAdminPage`, `AuditTrailPage`, PA KPIs | Dilutes human acceptance color semantics (**F-02**) | Restrict `approval-pine` strictly to human `ACCEPTED` decisions & 100% accepted completion | Low | Static grep + role dashboard screenshot check |
| 203 font rules `< 12px` across 26 files | Below `DESIGN.md` minimum, hurts outdoor readability (**F-03**) | Enforce `12px` floor token across CSS, JSX, and Leaflet pins | Low (check minor table wrapping) | Regex audit = 0 + 360px/390px screenshots |
| `.map-legend-overlay` inside canvas | Obscures map edges & attribution (**F-04**) | Render outside-canvas legend strip below map frame | Low–Medium (flex height) | Map bounds check at 1440/1280/768/390 |
| Duplicate geofence card in `HumanInspectionPanel` | Conflicting colors + cluttered sticky column (**F-05**) | Remove compact duplicate; keep single authoritative card `4b` | Low | Inspection test suite + visual diff |
| Mismatched query keys (`['audit-events']` vs `['project-audit-events']`; 4× `GET /projects`) | Stale audit trail + duplicate fetches (**F-06**) | Add centralized `queryKeys.ts` and align invalidations | Low | TanStack Query unit test + edit→audit live check |
| Dual mode switches in `WorkZonesPage` header | Risk of accidental live project mode switch (**F-07**) | Move project mode switch to Settings card; label preview `"View Catalog"` | Medium (admin workflow) | `WorkZonesPage.test.tsx` + PA usability check |
| No global switcher; 2×2 mobile nav (`40px`) + 3-tier `ProjectSubNav` | Eats vertical height, sub-44px targets (**F-08, F-19**) | Compact header project switcher + 1-row project tab bar + 44px mobile bar/bottom nav | Medium (shell layout) | Live check across all 5 viewports |
| 11 files `>950` lines; `489 kB` eager entry; Geoman in read-only maps | High maintenance cost, slow redesign, heavy initial load (**F-09**) | Split monoliths, extract shared primitives, lazy-load role workspaces & Geoman editor | Medium–High (refactor) | Full Vitest + `vite build` chunk check |
| Buried `Re-screen photo` in `<details>` | Poor inspector discoverability (**F-10**) | Promote quiet action button to AI panel header | Low | `AIScreeningPanel.test.tsx` |
| Cramped `/invitations/accept` form on `390px`; hidden `*` in `/login` | Truncated placeholder, missing visible label (**F-11, F-21**) | Stack vertically `<640px`, add `<label>`, add `sr-only` asterisk text | Low | Live mobile browser audit |
| Duplicated PA KPIs (`ProjectAdministratorWorkspace` vs `ProjectDetailPage`) | Inconsistent layout & double fetching (**F-12**) | Shared `ProjectOperationalSummary` component | Low | Snapshot/role workspace tests |
| Mixed badge prefixes/raw enums/UUID input | POC feel & high cognitive load (**F-13**) | Single `statusLabels.ts`, submission dropdown in Audit, `AUDIT HISTORY — APPEND ONLY` | Low (update text assertions) | Grep enums + full test run |
| No upload progress bar or rework comparison | Slow/uncertain field & inspector flows (**F-14, F-15**) | XHR byte progress + offline banner + optional previous-cycle side-by-side compare | Medium | Throttled upload test + multi-cycle test |
| Hardcoded `Chennai` & `mapStyles.ts` raw hexes; Leaflet remount | Single-city POC appearance & flicker (**F-16, F-20**) | Tokenize spatial palette, config-driven timezone, stable map key | Low | Project-switch check + static hex scan |

### Next Recommended Step
Before starting UI implementation, review and approve this audit's Wave 1 scope (F-01, F-02, F-03, F-05, F-06, F-10, F-11, F-16) and optionally authorize **installing the Stitch CLI** (`@google/stitch`) and **confirming which screens to upload** if you want interactive Stitch mockups / design critique generated from live captures.

---

## Appendix

### A. All Reviewed Routes (17 Page Routes + 2 Wrappers)
`/login`, `/invitations/accept`, `/` (`MyWorkspacePage` → 4 role workspaces + no-projects view), `/work-zone-map`, `/platform-admin`, `/profile`, `/projects`, `/projects/:projectId`, `/projects/:projectId/contractors`, `/projects/:projectId/members`, `/projects/:projectId/work-zones`, `/projects/:projectId/spatial-analysis`, `/projects/:projectId/coordination`, `/projects/:projectId/work-packages/:workPackageId` (5 tabs: `overview`, `planning`, `evidence`, `inspection`, `history`), `/projects/:projectId/activities`, `/projects/:projectId/checklists`, `/projects/:projectId/audit`, `*` (`NotFoundPage`).

### B. Key Reviewed Components & Source Files
- **Shell & Config:** `app/App.tsx`, `index.css`, `index.html`, `vite.config.ts`, `routes/ProtectedRoute.tsx`, `components/layout/{AppShell,ProjectSubNav}.tsx`, `config/{mapConfig,timezoneConfig}.ts`, `utils/dateTime.ts`, `services/apiClient.ts`.
- **Shared UI:** `components/ui/{Primitives,Icon,Breadcrumbs,RouteErrorBoundary,ScreeningAdvisory,ToastProvider}.tsx`.
- **Maps & Zones:** `components/maps/{WorkZoneMap,MapControlsPanels,MapFurniture,EvidenceLocationMap,mapStyles}.tsx/.ts`, `components/zones/{ProjectZoneModeControl,StaticZoneFormPanel}.tsx`.
- **Features:** All 22 page/workspace files listed in Section 4 plus `AuthContext.tsx`, `ConflictResultCard.tsx`, `WorkRequestFormPanel.tsx`, `WorkPackagesAndReservationsPanel.tsx`, `DependencyReadinessPanel.tsx`, `EvidenceChecklistPanel.tsx`, `EvidenceCaptureComposer.tsx`, `EvidenceLocationSummary.tsx`, `AIScreeningPanel.tsx`, `HumanInspectionPanel.tsx`, `AssignEngineerDialog.tsx`, `ReserveExistingSlotDialog.tsx`, `SpatialAnalysisResultsPanel.tsx`, `statusHelpers.ts`.
- **Backend Reference:** `backend/app/main.py`, `backend/app/core/permissions.py`, `docs/api/API-REFERENCE.md`, `docs/KNOWN-LIMITATIONS.md`, `docs/development/LOCAL-SETUP.md`, `docker-compose.yml`, `.env.example`.

### C. Screenshots & Evidence References
- **Live Browser Walkthrough (Unauthenticated — verified host origin `http://localhost:5173`):**
  - Visited `/`, `/login`, `/invitations/accept` at `1440×900`, `1280×800`, `768×1024`, `390×844`, `360×800`.
  - Host facts verified `visited_origins: http://localhost:5173`, `blocked_origins: none`. Note: final screenshot attachment was withheld by the browser host because `/login` is classified as a sensitive page; no unverified screenshot image is claimed or embedded.
  - Fonts verified `HTTP 200`: `IBM Plex Sans` & `IBM Plex Mono` (`woff2`).
  - Expected `POST /api/v1/auth/refresh` → `401` on signed-out load; **0** console errors.
- **Archived Historical Screenshots Inspected (Context Only — Not Current Live State):**
  - `docs/reports/ui-redesign/after-{coordination,work-zones,audit}-desktop.jpg`
  - `docs/reports/ui-redesign/after-inspector-evidence-{tablet,mobile}.jpg`
  - `docs/reports/map-ux/screenshots/after-overview-1440.jpg`

### D. Automated Checks Executed (Read-Only)
| Check | Command | Result |
|---|---|---|
| Docker service health | `docker compose ps` + `/api/v1/health` + `:5173` | **PASS** — `db`, `seaweedfs`, `backend` healthy; frontend `HTTP 200` |
| Frontend TypeScript | `npm run typecheck` | **PASS** (`exit 0`) |
| Frontend ESLint | `npm run lint` | **PASS** (`exit 0`) |
| Frontend production build | `npm run build` | **PASS** (`exit 0`, 991 ms, Vite `8.4.1`) |
| Static design/code audit | PowerShell line/hex/micro-font/pine scan | **Completed** (96 files, 37,727 lines, 203 `<12px`, 98 hex) |
| Stitch CLI readiness | `stitch --version` | **Not installed** (`stitch` executable not on `PATH`) |

### E. Inspections Not Completed & Unverified Assumptions
- **Authenticated live browser walkthrough (all 5 roles):** **NOT RUN** — demo passwords live in `.env` (prohibited to read) and no authenticated browser session was provided. Authenticated screens were audited via source inspection, backend API contracts, and archived historical screenshots.
- **Core Web Vitals (LCP / INP / CLS) & network throttling:** **NOT RUN** — only production build chunk sizes were measured.
- **Full `axe-core` / screen-reader AT walkthrough (NVDA / VoiceOver):** **NOT RUN** — accessibility gaps were identified via static code review and live DOM inspection on `/login` and `/invitations/accept`.
- **Full backend Pytest / frontend Vitest suites:** **NOT RUN** — no code was modified during discovery.
- **Stitch `/code-to-design` & `/design-critique`:** **NOT RUN** — `stitch` CLI is not installed on `PATH`, and per skill consent rules, no local app screens were uploaded to external Stitch without explicit user confirmation.
