# InfraPulse — Complete End-to-End User Journey, Browser-Based UX Audit & Usability Evaluation

**Application Evaluated:** InfraPulse (`http://localhost:5173` / API `http://localhost:8000`)  
**Repository Baseline:** Branch `v4.0`, Base Commit `693e2786d713fef5d4ce6bc65c77c2020b37be68` (plus uncommitted AI-02 and P0 Platform Admin changes active in running containers)  
**Evaluation Method:** Live built-in Chromium browser walkthrough, end-to-end multi-role execution, multi-viewport inspection (`1440×900`, `1280×800`, `768×1024`, `390×844`), and adversarial interaction testing  
**Scope Constraint:** Evaluation-only audit; zero source-code edits or business-rule bypasses performed.

---

## 1. Executive Summary

### Overall UX & User Journey Assessment
InfraPulse enforces strong, trustworthy engineering and governance invariants underneath the interface: Role-Based Access Control (RBAC), 3D spatial/time/activity conflict detection, fail-closed unconfigured activity rules, mandatory prerequisite gating, SHA-256 evidence integrity, clear separation of advisory Gemini Decision 2 screening (`AI ADVISORY — NON-BINDING`) from human `QUALITY_INSPECTOR` authority, immutable rework cycles, and append-only chronological audit history all function reliably end to end.

However, from the perspective of a **first-time user with no prior training**, InfraPulse's **learnability, workflow continuity, error recovery, and layout ergonomics suffer from critical usability gaps**. Eleven of twelve operational stages were completed end to end across all five user roles (`UX Audit Lifecycle Corridor`), while Stage 12 (`Archive project`) was intentionally blocked by remaining open packages (`HTTP 409`) as designed. Across this journey, three **P0 critical usability failures** and multiple **P1 high-friction issues** repeatedly break user confidence and task flow:

1. **In-memory session loss on page refresh or direct URL load (P0):** Refreshing any page (`F5` / `reload`) or pasting a deep link into the browser bar drops the user's authentication state and redirects to `/login`, forcing re-authentication mid-workflow.
2. **Dead-end post-conflict work packages (P0):** When a slot reservation fails due to an `INCOMPATIBLE` or `ACTIVITY_RULE_UNCONFIGURED` conflict during `+ Request Work`, InfraPulse persists the work package in `REQUESTED` state (`reservation: null`), yet provides **zero UI action anywhere** once the modal closes to reschedule or reserve a slot on that existing package—forcing the user to create duplicate packages (`WP-2b`, `WP-3b`).
3. **Destructive polygon-draw cancellation & mobile evidence fold pushdown (P0/P1):** Drawing a new work zone near an existing polygon cancels and closes the unsaved draft form if a vertex lands inside an existing zone; on mobile (`390×844`), the `Work package sections` tablist clips horizontally (`History` / `Inspection` clipped) and `Take Photo` / `Upload Existing Photo` sit completely below the `844px` fold (`y=1118px`).

### Top Improvement Priorities
1. Restore resilient session persistence across browser reloads / deep links (or explicit session-continuity handling without sacrificing token safety).
2. Add an explicit **"Reserve / Reschedule Slot"** workflow directly inside `REQUESTED` Work-Package `Overview`/`Planning` tabs and Coordination Hub registers.
3. Prevent Geoman polygon-click handlers on existing zones from cancelling active draft zone creation, and fix the `390×844` Evidence tab header/tablist compression so the primary camera/upload action lands above the fold.
4. Provide an empty-project guided setup checklist on Project Overview (`Contractors → Team Members → Activities → Zones → Work & Schedule`) and hide non-permitted CTAs (e.g., `Configure compatibility rules` for Contractor Supervisors; `Run AI Screening` hints for Field Engineers).
5. Replace raw backend enum strings (`TRENCH_MARKOUT`, `REWORK_REQUIRED`, `READY_TO_START`, `ACTIVITY_RULE_UNCONFIGURED`, `(SKIPPED, NONE)`, internal `"Clef"` comparison note) with plain infrastructure terminology and reposition toast notifications so they never occlude action buttons (`Create & associate contractor`, `Save project details`, `Pan East`).

---

## 2. Evaluation Methodology

- **Browser & Stack:** Built-in Chromium browser operating against live Docker Compose services (`infrapulse-frontend` on `http://localhost:5173`, `infrapulse-backend` on `http://localhost:8000`, `infrapulse-db` PostGIS `17-3.7`, `infrapulse-seaweedfs` `4.56`), with `AI_INSPECTION_ENABLED=True`, `AI_PROVIDER=gemini` (`gemini-decision-2`), and `VISION_ENABLED=False`.
- **Isolated Audit Accounts (All Deactivated Post-Audit, Zero Secrets Exposed):**
  - `uxaudit.plat@example.com` (`PLATFORM_ADMINISTRATOR`, initially 0 project memberships)
  - `uxaudit.pa@example.com` (`PROJECT_ADMINISTRATOR` on `UX Audit Lifecycle Corridor`)
  - `uxaudit.cs@example.com` (`CONTRACTOR_SUPERVISOR` bound to `Apex Trenching Ltd`)
  - `uxaudit.fe@example.com` (`FIELD_ENGINEER` bound to `Apex Trenching Ltd`)
  - `uxaudit.qi@example.com` (`QUALITY_INSPECTOR` on `UX Audit Lifecycle Corridor`)
- **Isolated Test Fixtures:**
  - `UX Audit Delegated Corridor` (`bc4e57b1-c3b8-4b81-aaab-affc5865321a`) — email onboarding invitation test
  - `UX Audit Lifecycle Corridor` (`53081f8f-fbac-4d5d-b75c-a63b1861c0f6`) — full lifecycle evaluation
  - Synthetic non-PII images from `AI-01-9-Synthetic-Evaluation-Dataset` (`06_trench_protected.png`, `07_trench_missing_protection.png`, `01_road_complete.png`) + synthetic invalid upload (`unsupported.txt`).
- **Viewports Tested:** `1440×900` (desktop), `1280×800` (laptop), `768×1024` (tablet), `390×844` (mobile).
- **Methodological Limitations:**
  - This is an expert browser inspection combined with real multi-role execution; **no human end-user interviews or timed multi-participant usability studies** were conducted.
  - Automated WCAG `axe-core` and manual screen-reader (NVDA/JAWS/VoiceOver) traversal were not executed inside this live browser walkthrough (pointer sizes, labels, keyboard focus/overflow, and visual contrast were inspected in the DOM/browser).
  - Full project archival (`ARCHIVED`) was intentionally **not bypassed** by deleting open test packages; `Archive project` was verified up to its `HTTP 409` active-work guard (Stage 12 & Phase G #15).

---

## 3. End-to-End User Journey Results (Stages 1–12)

### Stage 1 — Platform Administration & Project Creation
- **Persona:** Platform Administrator (`uxaudit.plat@example.com`, 0 initial project memberships).
- **Starting Condition:** Unauthenticated on `http://localhost:5173/login` (`1440×900`).
- **Actions Performed:** Inspected `/login`; tested empty and invalid sign-in (`1` click each); signed in (`2` fills + `1` click); inspected all 3 tabs of `/platform-admin`; tested empty & duplicate project submission (`Metro Corridor Phase 1`); created `UX Audit Delegated Corridor` via email invitation (`5` interactions); created `UX Audit Lifecycle Corridor` with `"Also assign me as the initial Project Administrator"` checked (`5` interactions); clicked `Open Project Workspace` (`1` click).
- **Observed Result:**
  - After login, `/` briefly showed 3 skeleton cards (`GET /api/v1/projects?limit=200`) before redirecting to `/platform-admin`.
  - Duplicate project returned `HTTP 409` (`"A project named 'Metro Corridor Phase 1' already exists."`) while keeping entered fields intact.
  - Invitation flow returned `HTTP 201` with clear confirmation banner + `"One-Time Fallback Invitation Link"` notice and copyable `#token=...` URL.
  - Checking `"Also assign me as the initial Project Administrator"` disabled both radio options and the `<select>`, and submission returned `HTTP 201` with `"Project created successfully. You are now its Project Administrator."`, dynamically adding `Work-Zone Map` and `Projects` to the sidebar, and opening `/projects/53081f8f-fbac-4d5d-b75c-a63b1861c0f6` cleanly via `Open Project Workspace`.
- **Usability Assessment & Issues:**
  - Login page does not introduce the 5 user roles or provide password reset / support contact guidance.
  - On `/platform-admin`, the left projects directory wraps column data tightly into stacked fragments with an internal scrollbar; system audit filter shows raw `SCREAMING_SNAKE_CASE` enums (`USER_CREATED_CLI`); expanding the blue self-assignment banner inside `+ Create Project` pushes `Cancel` / `Create Project` slightly past the modal bottom fold; stacking banner + fallback notice after invitation pushes the directory below the fold.
- **Evidence:** Host-verified screenshot `final_step_28.png` (Project Overview right after `Open Project Workspace`); HTTP `200`/`201`/`401`/`409` responses.

### Stage 2 — Project Administration & Initial Configuration
- **Persona:** Platform/Project Administrator (`uxaudit.plat@example.com`, then switched to `uxaudit.pa@example.com`).
- **Starting Condition:** Fresh empty `UX Audit Lifecycle Corridor` Overview (`Work packages: 0`, `Active contractors: 0`).
- **Actions Performed:** Explored Overview CTA (`Open Work & Schedule`), navigated to `Team & Standards` (`/members`), attempted assigning `uxaudit.cs@example.com` as `CONTRACTOR_SUPERVISOR` before adding contractors, then navigated through Contractors, Members, Activity Compatibility Rules, and Checklists.
- **Observed Result:** Assigning a Contractor Supervisor before registering a contractor displayed an empty `0`-option dropdown with no inline hint or link to Contractors, failing on submit (`"Contractor association is required for contractor-scoped roles."`).
- **Usability Assessment & Issues:**
  - **Missing onboarding guidance:** Empty project Overview promotes `Open Work & Schedule` instead of guiding a first-time Project Administrator through setup order (`Contractors → Team Members → Activity Rules → Checklists → Work Zones`).
  - **Reversed sub-tab default:** `Team & Standards` opens `Team Members` (`/members`) ahead of `Contractors` (`/contractors`), contradicting the data dependency.
  - **Mismatched labels & Attention count:** Tab `Team Members` leads to heading `Project Memberships`; Overview Project Attention reported `"2 activity compatibility pairs need configuration"` whereas `Activity Compatibility Rules` showed `5` unconfigured pairs (`0 Allowed, 1 Not permitted, 5 Not configured`).

### Stage 3 — Zone Management & Map Usability
- **Persona:** Project Administrator (`uxaudit.pa@example.com`).
- **Starting Condition:** Empty `Zones & Analysis` (`/work-zones`) in `DYNAMIC` mode.
- **Actions Performed:** Drew and activated Dynamic Zone A (`North Corridor Trench`, `53360df0-e2f6-462f-91db-b903fe6f4c6a`, tested page reload after draft save); drew intersecting Dynamic Zone B (`Overlapping Utility Zone`) and activated both; tested pan/zoom/reset/legend/filters; tested **Spatial Analysis** (`Intersection & Overlap`); tested **Static Zone** validation, registration (`Static Junction Box Zone`, `JBOX-01`), and mode switching `DYNAMIC → STATIC → DYNAMIC`.
- **Observed Result:**
  - Full `page.reload()` dropped authentication to `/login`; after signing back in, Draft Zone A was confirmed persisted in PostGIS (`MultiPolygon · EPSG:4326`).
  - Spatial Analysis detected **`PARTIAL OVERLAP` (`78.72%` / `82.68%`)** and rendered the overlap geometry with a clear advisory disclaimer.
  - Switching to `STATIC` before creating a static zone was safely blocked (`"Project has no active predefined Static Zones..."`), and after registering `JBOX-01`, switching `DYNAMIC → STATIC → DYNAMIC` preserved both dynamic zones (`HTTP 200`).
- **Usability Assessment & Issues:**
  - **Polygon hitbox breaks drawing:** Placing a vertex inside `North Corridor Trench` while drawing `Overlapping Utility Zone` selected the existing zone and closed/cancelled the unsaved `Create Draft Work Zone` form.
  - **Inspector pushed offscreen (`1440×900`):** Map + left layer/filter rail fill the desktop row, pushing `Work-zone inspector and controls` (`y=1067`) completely below the fold.
  - **Spatial Analysis shows mobile tabs on `1440×900` Desktop:** Renders `"Mobile spatial workspace view"` (`Tools` / `Map` / `Results` tabs) on desktop instead of a side-by-side layout.
  - **Draft vs Selected style collision & Legend overlap:** Thick solid selection border overrides Draft's dashed stroke; expanded Legend box overlaps the polygon corner with an internal scrollbar; Static zone label says `"Browse registry (view only):"` next to active `+ Register static zone`; switching `STATIC → DYNAMIC` stays zoomed to `100 m` static bounds instead of fitting dynamic zones.
- **Evidence:** Host-verified screenshot `final_step_114.png` showing both active overlapping zones, pan/reset bar outside clipped canvas, `Selected work zone` bar, and Legend overlap.

### Stage 4 — Contractor & Vendor Management
- **Persona:** Project Administrator (`uxaudit.pa@example.com`).
- **Starting Condition:** `0` contractors under `/contractors`.
- **Actions Performed:** Created `Apex Trenching Ltd` and `Vertex Cable Corp`; tested duplicate `Apex Trenching Ltd` (`HTTP 409`); tested blank form submit; assigned 4 team members (`PA`, `CS`, `FE`, `QI`).
- **Observed Result:** Duplicate check clearly explained why and directed user to `Attach Existing Contractor`; all 4 memberships succeeded (`HTTP 201`).
- **Usability Assessment & Issues:**
  - Blank contractor form submit showed **zero validation message** (silent no-op).
  - Bottom-right toast (`Contractor created`) covered `Create & associate contractor` button for ~5s (`ELEMENT_OCCLUDED`).
  - Table columns cramped and wrapped mid-word (`Contr / actor`, `uxaudit.cs / @example.c / om`, `rajesh@apextrenching.ex / ample.com`) alongside a nested table scrollbar.

### Stage 5 — Zone Reservations & Conflict Management
- **Persona:** Contractor Supervisor (`uxaudit.cs@example.com`) + Project Administrator (`uxaudit.pa@example.com`).
- **Starting Condition:** `2` active overlapping dynamic zones; `ROAD_CUTTING ↔ UNDERGROUND_CABLE_INSTALLATION` set `INCOMPATIBLE`; `ROAD_CUTTING ↔ ROAD_RESTORATION` unconfigured.
- **Actions Performed:**
  - Created `WP-1` (`ROAD_CUTTING`, `09:00–12:00 IST` on `North Corridor Trench`) -> `CONFIRMED` / `READY_TO_START`.
  - Attempted conflicting `WP-2` (`UNDERGROUND_CABLE_INSTALLATION`, `10:00–13:00 IST` on `Overlapping Utility Zone`) -> blocked with `ACTIVITY_INCOMPATIBILITY`; clicked `Focus Work Zone on Map`.
  - Created non-conflicting `WP-2b` (`13:00–16:00 IST`, previewed via `Check availability` first -> `ADVISORY PREVIEW · CLEAR`).
  - Attempted unconfigured-rule conflict `WP-3` (`ROAD_RESTORATION`, `09:00–12:00 IST` on `North Corridor Trench`) -> blocked with `ACTIVITY_RULE_UNCONFIGURED`, then created non-overlapping `WP-3b` (`17:00–20:00 IST`).
- **Usability Assessment & Issues:**
  - **Conflict card explanation is strong:** Clearly enumerates all 3 dimensions (`Spatial Intersection`, `Time-Window Overlap`, `Activity Compatibility`) in IST.
  - **P0 Post-Conflict Dead-End:** Both `WP-2` and `WP-3` persisted as `REQUESTED` (`reservation: null`) on HTTP 201 when blocked, yet closing the modal leaves **zero UI action anywhere** to reserve/reschedule an existing `REQUESTED` work package!
  - **Permission leakage:** `ACTIVITY_RULE_UNCONFIGURED` renders a `Configure compatibility rules` button directly to `CONTRACTOR_SUPERVISOR` despite lacking PA rights.
  - `Focus Work Zone on Map` pans/selects the zone behind the still-open modal dialog.

### Stage 6 — Work-Package Creation, Planning & Dependencies
- **Persona:** Contractor Supervisor (`uxaudit.cs@example.com`) & Project Administrator (`uxaudit.pa@example.com`).
- **Actions Performed:** Inspected all 5 `WP-1` workspace tabs (`Overview`, `Planning`, `Evidence`, `Inspection`, `History`); PA assigned `uxaudit.fe@example.com` (`1` click `Assign engineer` -> `Save assignment`); PA added `WP-1` as mandatory prerequisite to `WP-2` (`REQUESTED`) and `WP-2b` (`READY_TO_START`).
- **Observed Result:** Adding `WP-1` prerequisite transitioned `WP-2b` immediately from `Ready to start` -> **`Blocked`** with explicit banner: *"Blocked: Waiting for North Corridor Trench Excavation to be accepted before work can start."* Neither PA nor CS could trigger `Start Work`.
- **Usability Assessment & Issues:**
  - Dependency/readiness cards (`0 of 1`, mandatory gate badge, blocker explanation) are very clear.
  - Request modal requires internal scrolling to reach submit buttons; `<select>` chevrons wrap onto a new line below text; long activity titles truncate (`UNDERGROUND_CABLE_INSTALLATION — Undergrou...`); `EXECUTION WINDOW (IST)` date strings wrap mid-date (`2026-12- / 19 16:00:00 IST`).
- **Evidence:** Host-verified screenshot `final_step_192.png` showing `WP-2b` `Blocked` state cleanly.

### Stage 7 — Coordination Hub
- **Persona:** Project Administrator (`uxaudit.pa@example.com`) & Contractor Supervisor (`uxaudit.cs@example.com`).
- **Actions Performed:** Inspected empty and populated Coordination Hub (`5` Work Packages, `3` Reservations), tested zone/status filters, search, map-to-register synchronization, and CS landing (`Schedule & Requests`).
- **Usability Assessment & Issues:**
  - Unified map + Work Packages / Reservations registers (`Work & Schedule`) work cohesively once populated.
  - **Role asymmetry gap:** PA sees no `+ Request Work` button and no guidance explaining that Contractor Supervisors submit work requests; register header `Contractor` wraps as `Contracto / r`; Legend overlaps the bottom-right map corner; badges expose `[READY]`, `[HELD] CONFIRMED`, `READY_TO_START`, `REQUESTED`.

### Stage 8 — Field Execution & Evidence Submission
- **Persona:** Field Engineer (`uxaudit.fe@example.com`).
- **Actions Performed:** Logged in to `/` (`My Tasks`); verified `WP-2b` (`Blocked`) could not be started; clicked `Start Work` (`1` click) and `Mark Work Completed` (`1` click) on `WP-1`; tested `Submit for Inspection` disabled at `0/3`; uploaded invalid `unsupported.txt` (`HTTP 422`); uploaded `06_trench_protected.png`, `07_trench_missing_protection.png`, `06_trench_protected.png` across all 3 requirements (`HTTP 201` each); clicked `Submit for Inspection` (`HTTP 200`, `ai_screening_queued: true`).
- **Usability Assessment & Issues:**
  - Task-first `My Tasks` landing + `Start Work` -> `Mark Work Completed` + auto-advancing checklist accordion work smoothly (`1` click per state transition).
  - Client-side file picker accepted `unsupported.txt` into a broken-image draft before failing `422` server-side, and the top `UNSUPPORTED_IMAGE_FORMAT` alert remained visible even after clicking `Remove`.
  - After submitting, stale banner `"Work marked completed. Upload required completion photos under Evidence."` stayed visible above the Evidence checklist; upload location alert leaked `(SKIPPED, NONE)`.
- **Evidence:** Host-verified screenshot `final_step_209.png` showing `WP-1` Evidence checklist `0/3` with disabled submission.

### Stage 9 — AI Visual Screening
- **Persona:** Field Engineer (`uxaudit.fe@example.com`, read-only) & Quality Inspector (`uxaudit.qi@example.com`).
- **Actions Performed:** Monitored automatic background Gemini Decision 2 screening after submission; expanded inline `AI Visual Screening` on `ACTIVE_EXCAVATION_SAFETY` (`07_trench_missing_protection.png`).
- **Observed Result:** All 3 photos completed background screening (`TRENCH_MARKOUT` `1 issue`, `ACTIVE_EXCAVATION_SAFETY` `4 issues` at `97.8%`, `95.5%`, `93.9%`, `95.0%`, `TRENCH_COMPLETION` `1 issue`). Panel clearly displayed `AI VISUAL SCREENING | AI ADVISORY — NON-BINDING`, `Google Gemini Decision 2 (gemini-decision-2)`, uncertainty caveats, and zero approval/override actions for FE.
- **Usability Assessment & Issues:**
  - Strong visual separation (Slate Indigo dashed container) and explicit non-calibrated probability caveats.
  - **Misleading copy for FE:** Panel tells FE `"Screening complete (click Run AI Screening to re-screen)"` even though FE has no `Run AI Screening` button; probability note leaks internal `"Clef"` provider name (`"not comparable to Clef or engineering accuracy"`).

### Stage 10 — Quality Inspector & Human Inspection
- **Persona:** Quality Inspector (`uxaudit.qi@example.com`).
- **Actions Performed:** Signed in to `Pending Inspections` (`/`), clicked `Review Inspection` (`1` click to `WP-1?tab=inspection`), cycled all 3 photos, verified neither decision option was preselected and submit was disabled, tested submitting `Request corrections` with blank reason, entered defect reason and confirmed `REWORK_REQUIRED` (`HTTP 200`).
- **Observed Result:** Empty rework reason blocked cleanly client-side (`"Enter a clear rework reason or defect explanation before recording REWORK_REQUIRED."`). Confirmation dialog clearly warned of defect flagging and blocked downstream dependencies. Decision persisted cleanly as `REJECTED · REWORK_REQUIRED`.
- **Usability Assessment & Issues:**
  - Clear split between evidence viewer, human decision ledger, and AI advisory box; accidental acceptance prevented (`selectedOutcome === null`).
  - Minor token leakage: `1. TRENCH_MARKOUT · AI:1 issue`, `2. ACTIVE_EXCAVATION_SAFETY · AI:4 issue` (singular grammar + raw enums), `Decision recorded: REWORK_REQUIRED (DECISION_RECORDED)`, `Inspector ID` raw UUID.
- **Evidence:** Host-verified screenshot `final_step_239.png` showing `07_trench_missing_protection.png` side-by-side with `REJECTED · REWORK_REQUIRED` and dashed `AI VISUAL SCREENING`.

### Stage 11 — Rework & Resubmission
- **Persona:** Field Engineer (`uxaudit.fe@example.com`) → Quality Inspector (`uxaudit.qi@example.com`).
- **Actions Performed:** Verified `WP-1` surfaced urgently on FE `My Tasks` (`Corrections required: 1`, `Review Corrections`); clicked `Reopen for Rework`, checked acknowledgment box + confirmed (`Submission #2` created in `EVIDENCE_PENDING`); uploaded `06_trench_protected.png` across all 3 requirements and resubmitted (`Submission #2`); QI verified Submission #1 (`SUPERSEDED · REWORK_REQUIRED`) vs Submission #2 (`SUBMITTED`), observed updated Gemini screening (`AI Advisory: 4 visibly satisfied` on `06_trench_protected.png`), and recorded `Accept completed work` (`ACCEPTED`).
- **Observed Result:** `WP-1` transitioned to `Accepted` with Approval Pine green styling (`SIGNED · ACCEPTED`), preserving both #1 and #2 decisions and submissions.
- **Usability Assessment & Issues:**
  - Urgent `My Tasks` surfacing and `Submission History:` switcher preserve full cycle lineage cleanly.
  - FE `My Tasks` card omits the inspector's actual defect reason (only generic text); after clicking `Reopen for Rework`, the rework-reason banner disappears from the Evidence tab; all 3 photos must be re-uploaded without a per-item failure tag; redundant double banners display raw UUID (`82a1085e-...`) and hash (`Supersedes fa431325…`) instead of `Submission #1`.

### Stage 12 — Work Acceptance, Dependency Unlock & Project Completion
- **Persona:** Quality Inspector (`uxaudit.qi@example.com`) & Project Administrator (`uxaudit.pa@example.com`).
- **Actions Performed:** Verified `WP-2b` (`f90e8fa7-...`) automatically unlocked from `Blocked` → `Ready to start` (`1 of 1` prerequisite `Accepted`); inspected `WP-1` `History` tab (`2` cycles, `23` events) and project `Audit` tab (`67` events); checked Project Overview KPIs; clicked `Archive project` on `UX Audit Lifecycle Corridor` while `4` open work packages and `3` confirmed reservations remained (`Adversarial #15`).
- **Observed Result:**
  - `WP-2b` unlocked automatically to `Ready to start`.
  - `Archive project` returned `HTTP 409 Conflict`: `"Cannot archive project while active work packages or confirmed reservations remain open."`
- **Usability Assessment & Issues:**
  - **Downstream readiness toast/banner** shows raw UUIDs and enums (`06a38c11-... → REQUESTED, f90e8fa7-... → READY_TO_START`); `Run AI Screening` stays active even after `ACCEPTED`.
  - **Project Overview lacks completion progress (`1 of 5 accepted`)** and only reports `Work packages: 5`, `Blocked: 0`, `Awaiting inspection: 0`, `Corrections required: 0`.
  - **Blocked `Archive project` UX bugs:** Confirmation modal does not warn *ahead of time* that 4 open packages / 3 confirmed reservations will block archival; the resulting inline error renders offscreen above the fold while the `"Archive blocked"` toast covers `Save project details` (`final_step_276.png`).

---

## 4. Role-Based UX Assessment

| Role | First-Screen Clarity | Primary Action Visibility | Unauthorized Guarding & Explanation | Biggest Role-Specific UX Friction |
|---|---|---|---|---|
| **Platform Admin** | Strong once redirected to `/platform-admin`, though `/` flashes workspace skeletons first. | `+ Create Project` is prominent in header. | Clean (`Work-Zone Map` & `Projects` hidden when 0 memberships; direct URL to unowned project gives clear `HTTP 403`). | Narrow wrapped project register table; `Projects` dropdown shows already-assigned admins; Create modal clips bottom buttons at `1440×900` when self-assign notice expands. |
| **Project Admin** | Good operational KPIs on `/`, but Overview CTA (`Open Work & Schedule`) misguides setup on new projects. | Quick links to all admin areas on `/`; clear Project Detail tabs. | Clean (`403` on `/platform-admin` with `Return to authorised Projects`; no QI inspection controls). | Cannot request/schedule work slots on Coordination Hub (`Request Work` is CS-only) with no hint; reversed `Team & Standards` tab order; desktop Spatial Analysis uses mobile tab bar. |
| **Contractor Supervisor** | Clear `Schedule & Requests` KPIs (`Needs coordination`, `Confirmed reservations`, `Active contractor work`). | `+ Request Work` prominent on `/` and `/coordination`. | Contractor-isolated; `Team Members` / `Audit` / `Inspection` decisions hidden; `403` on `/members` URL. | Dead-end `REQUESTED` packages after conflict; misleading `Configure compatibility rules` button on conflict card; raw enum badges (`[HELD] CONFIRMED`, `'membership:read'`). |
| **Field Engineer** | Excellent urgency sorting on `My Tasks` (`Corrections required` -> `Evidence needed` -> `Ready to start`). | Direct `Start Work` / `Review Corrections` / `View Blocker` buttons (`1` click). | Clean (no QI accept/rework buttons, no PA/CS config tabs, blocked packages cannot start). | Mobile (`390×844`) Evidence upload controls start far below fold (`y=1118px`); unsaved photo drafts lost silently on tab/nav switch; invalid `.txt` accepted into draft before upload; FE told to `"click Run AI Screening"` when button is hidden. |
| **Quality Inspector** | Very clear `Pending Inspections` queue with `Awaiting inspection` count and `Review Inspection` CTA. | Clear split canvas (Photo + AI Advisory + Solid `HUMAN INSPECTION DECISION` ledger). | Clean (`selectedOutcome === null` by default, empty rework reason blocked, confirmation modal prevents accidental acceptance). | Raw enums/IDs (`REWORK_REQUIRED (DECISION_RECORDED)`, `TRENCH_MARKOUT`, `Inspector ID` UUID, `Downstream readiness` raw UUIDs); `Run AI Screening` remains enabled after `ACCEPTED`. |

---

## 5. Navigation and Information Architecture

1. **Hierarchy:** Two-level structure (`Level 1`: `/` role home, `/work-zone-map`, `/projects`, `/platform-admin` -> `Level 2`: `/projects/:id` with 5 section links `Overview`, `Work & Schedule`, `Zones & Analysis`, `Team & Standards`, `Audit` -> `Work-Package Workspace` with 5 tabs `Overview`, `Planning`, `Evidence`, `Inspection`, `History`).
2. **Coherence Strengths:** Breadcrumbs (`Projects > Project Name > Work & Schedule > Work Package`), `Back to Work & Schedule`, and unified 5-tab Work-Package Workspace keep package-level work together without needing disconnected screens once a reservation exists.
3. **Architecture & Labeling Gaps:**
   - **Tab label vs Page H1 drift:** `Team & Standards` -> `Team Members` opens H1 `Project Memberships`; `Activities` -> `Activity Compatibility Rules`; `Zone Registry & Map` -> `Work-Zone Boundary Map`.
   - **Duplicate header links:** `/work-zones` includes a `Spatial Analysis` button right below the `Zones & Analysis` sub-nav; `/spatial-analysis` has a redundant `Work Zones` button; `/platform-admin` post-creation shows `View in Project Register` when already inside the register.
   - **Setup flow disconnect:** `Overview` -> `Open Work & Schedule` bypasses prerequisite project setup (`Contractors → Team Members → Activity Rules → Zones`), and `Team & Standards` defaults to Members before Contractors.
   - **Work-Package History split:** Package `History` starts at `Work Execution Started` (`23` events) rather than `PROJECT` / `WORK_PACKAGE_REQUESTED` / `RESERVATION_CONFIRMED`, forcing users to hunt in project `Audit` (`67` events) for early lifecycle history.

---

## 6. Visual Design Audit

- **Brand & Semantic Fidelity (`DESIGN.md`):** Preserves warm survey paper (`#F4F5F3`), drafting white (`#FFFFFF`), ink-blue rail (`#172F3D`), Survey Blue actions (`#245D78`), crisp 1px borders (`#BEC8CA` / `#DFE5E5`), IBM Plex Sans + tabular mono numerals, Slate Indigo dashed `AI ADVISORY — NON-BINDING`, and Approval Pine strictly reserved for persisted human `ACCEPTED` (`final_step_270` / `final_step_239`).
- **Observed Visual & Contrast/Clipping Defects:**
  - **Bottom-right Toast Collision:** Fixed toast notifications directly overlap bottom-right primary actions (`Create & associate contractor`, `Save project details` in `final_step_276.png`, and `Pan East` / `Reset view` / `Selected work zone` strip on `/work-zones`).
  - **Mid-word Table Wrapping (`1440×900`):** Narrow table columns split emails, organization names, and column headers mid-word (`Contr / actor`, `Contracto / r`, `uxaudit.cs / @example.c / om`, `admin@infrapulse.exam / ple.com`, `2026-12- / 19 16:00:00 IST`).
  - **Offscreen Map Inspector (`1440×900`):** On `/work-zones`, the `Work-zone inspector and controls` panel renders below `y=1067` offscreen, and the expanded `Legend` card floats over the southeast polygon corner with its own scrollbar (`final_step_114.png`).
  - **Desktop Spatial Analysis Regression:** Renders `"Mobile spatial workspace view"` segmented tabs on `1440×900` instead of a multi-column layout.
  - **Stale Status Banners:** `"Work marked completed..."` remains on Evidence after submission; duplicate 409 error on Create Project stays visible while editing the name; `UNSUPPORTED_IMAGE_FORMAT` alert stays visible after clicking `Remove`.

---

## 7. Interaction Design Audit

- **Strong Patterns:** Double-click prevention on `Start Work`; guarded `Confirm Quality Inspection Decision` modal with `Cancel` auto-focused and `selectedOutcome === null` default; `Check availability` advisory preview vs persistent booking; progressive checklist auto-expansion after each photo upload; clear `AI` vs `Human` separation.
- **High-Friction Interactions:**
  - **Geoman Vertex Selection Conflict:** Clicking inside an existing polygon during `Draw new draft zone` triggers selection and silently closes the draft creation form.
  - **Missing Edit/Reserve Action for `REQUESTED` Packages:** Zero affordance to assign a slot to an existing unreserved package.
  - **Silent Blank Contractor Submit:** Clicking `Create & associate contractor` empty gives zero visual validation feedback.
  - **Select Dropdown Layout:** Chevron arrows wrap onto a second line beneath `<select>` text in `Request Work Slot`.
  - **Unprotected File Drafts:** Selecting a photo (`Upload` enabled) without uploading loses the staged draft silently on tab or route switch.

---

## 8. Usability Heuristics Assessment (Nielsen's 10 Heuristics)

| # | Heuristic | Rating | Direct Browser Observations & Violations |
|---|---|---|---|
| 1 | **Visibility of System Status** | Good (with gaps) | Clear badges (`Blocked`, `Under inspection`, `Corrections required`, `Accepted`), IST windows, background AI polling. **Violations:** Blank contractor submit fails silently; stale banners linger post-submission/removal; Project Overview lacks overall completion (`1 of 5 accepted`) progress. |
| 2 | **Match Between System & Real World** | Fair | Domain flow fits construction well. **Violations:** Heavy exposure of internal enums/IDs (`REWORK_REQUIRED (DECISION_RECORDED)`, `READY_TO_START`, `TRENCH_MARKOUT`, `ADMIN_REGISTERED`, `(SKIPPED, NONE)`, raw UUIDs in notifications, `"not comparable to Clef"`, `"Atomically provisions"`). |
| 3 | **User Control & Freedom** | Fair (P0 gaps) | Modals support Cancel/Close; Reopen for Rework has safe acknowledgment. **Violations:** Reloading browser drops session to `/login`; drawing a zone vertex inside an existing zone cancels the form unexpectedly; un-uploaded photo drafts disappear on tab switch with zero prompt; no way to reserve/reschedule an existing `REQUESTED` package. |
| 4 | **Consistency & Standards** | Fair | Consistent DESIGN.md colors/typography. **Violations:** Tab vs H1 mismatches (`Team Members` vs `Project Memberships`); `Browse registry (view only)` alongside active `+ Register static zone`; Spatial Analysis uses mobile tabs on desktop; `Projects` archive works while empty vs blocked cleanly; `AI:4 issue` singular typo. |
| 5 | **Error Prevention** | Strong (with gaps) | Unselected inspection outcome (`null`), mandatory defect reason check, conflict checks, duplicate detection, disabled `0/3` submit, single-click `Start Work` guard. **Violations:** Client file input accepts `unsupported.txt` into draft before `422`; `Archive project` dialog doesn't pre-warn about the `4` open packages before submitting. |
| 6 | **Recognition Rather Than Recall** | Fair | Mandatory prerequisite blockers name predecessor title (`North Corridor Trench Excavation`); conflict cards name conflicting zone & times. **Violations:** After reopening rework, defect reason disappears from Evidence tab and per-photo failure markers don't exist; empty project doesn't show setup steps; `/platform-admin` assign dropdown lists already-assigned admins. |
| 7 | **Flexibility & Efficiency of Use** | Fair | Role-aware landing queues (`My Tasks`, `Pending Inspections`, `Schedule & Requests`) give 1-click entry to priority items. **Violations:** Two-role split (`PA` cannot request work, `CS` cannot assign engineer) forces multi-step/multi-account handoffs on small teams; post-conflict failure forces re-creating duplicate packages (`WP-2b`). |
| 8 | **Aesthetic & Minimalist Design** | Fair | Crisp drafting aesthetic, zero gradient/chart clutter. **Violations:** Double stacked post-creation banners push directory offscreen; floating Legend + bottom-right toast occlude buttons and map area; narrow nested table scrollbars cause awkward mid-word line breaks. |
| 9 | **Help Users Recognize, Diagnose & Recover** | Good (with gaps) | Conflict cards (`Spatial Intersection` + `Time Overlap` + `Compatibility`) and `403`/`404` error panels are exemplary. **Violations:** Contractor prerequisite failure on Members lacks direct link to Contractors; `Archive blocked` renders above fold offscreen and omits the list of open blockers; blank contractor submit shows no error. |
| 10 | **Help & Documentation** | Weak | Helpful `Photo guide` text per checklist requirement and GIS advisory disclaimer. **Violations:** Login and empty project provide zero explanation of the 5 roles, setup order, `Dynamic` vs `Static` zone differences in practice, or why PA lacks `Request Work`. |

---

## 9. Accessibility Assessment (WCAG 2.2)

- **Tested in Browser:**
  - Keyboard focus & semantic labeling inspected on Login (invalid submit focuses `Email address`, `aria-invalid="true"`), dialogs (`Cancel` auto-focused on confirm modals), and tablists.
  - Reflow & overflow measured across `1440`, `1280`, `768`, and `390`px viewports (`overflowRightCount: 0` at document root).
- **Observed WCAG 2.2 Risks / Failures:**
  - **1.4.10 Reflow / Horizontal Clipping (`390×844`):** `Work package sections` tablist overflows internally (`455 > 390`), clipping `Inspection` and `History` tabs behind a horizontal scroll region.
  - **2.4.11 Focus Not Obscured / Pointer Obstruction:** Bottom-right toast overlaps `Save project details`, `Create & associate contractor`, and `Pan East` / `Reset view` / `Selected work zone`.
  - **2.5.8 Target Size / Mobile 44px Guideline:** At `768×1024`, mode/status toggle pills (`34px`) and breadcrumb/Back buttons (`24px`/`40px`) fall below InfraPulse's `44×44` target rule; at `390×844`, `My Tasks` title links (`22px`) and `Back to My Tasks` (`40px`) fall under `44px` (though above WCAG 2.2 AA `24px` where spaced).
  - **1.3.1 / 4.1.2 Labeling Ambiguity:** `+ Create Project` shares `"Initial Project Administrator *"` across both `<fieldset><legend>` and `<select><label>`, plus checkbox copy `"Also assign me as the initial Project Administrator"`.
- **Requires Dedicated Tooling / Manual Verification:** Live screen-reader announcement testing (NVDA/VoiceOver on dynamic Leaflet polygons, AI status polling, and toast alerts), full 400% desktop browser zoom (`320px` CSS reflow), and automated contrast verification on dynamic map overlays.

---

## 10. Responsive Design Assessment

| Viewport | Horizontal Doc Overflow | Key Visual & Layout Findings | Touch Target Issues |
|---|---|---|---|
| **Desktop (`1440×900`)** | `0` | Work-Zone inspector pushed below fold (`y=1067`); Legend overlaps SE polygon; Spatial Analysis renders mobile segmented tabs (`Tools/Map/Results`); Platform Admin directory columns & team tables wrap mid-word; toast occludes buttons. | N/A |
| **Laptop (`1280×800`)** | `0` (`htmlW=1265`) | `/coordination` map and registers stack cleanly; `/platform-admin` readable without horizontal overflow. | `18` compact filter/tab/map pills (`<44px`). |
| **Tablet (`768×1024`)** | `0` (`htmlW=753`) | Sidebar cleanly collapses into top horizontal bar; `/coordination` and `WP-1` Inspection (`Evidence`, `Decision Ledger`, `AI`) stack cleanly without overlap. | `/work-zones` toggles (`34px`), breadcrumbs (`24px`), `Back to Work & Schedule` (`40px`). |
| **Mobile (`390×844`)** | `0` doc-level (`htmlW=375`), **clipped internal tablist (`455 > 390`)** | Nav wraps into clean 2×2 grid; `+ Create Project` dialog fits (`366×789px`) with `44px` actions. **Critical Field UX flaw:** On `WP-3b` Evidence, nav + header + banner + tabs consume `0..566px` (`67%` of height), tablist clips `Inspection`/`History`, and `Take Photo`/`Upload Existing Photo` sit completely below the fold (`y=1118..1162px`). On `My Tasks`, KPI + filters push task action buttons below `844px`. | `My Tasks` title links (`22px`); `Back to My Tasks` (`40px`). *(Checklist `Take Photo`/`Upload Existing Photo` `44px` and `Open Camera` `48px` meet target size cleanly.)* |

---

## 11. Adversarial Testing Results

| # | Scenario | Expected Behavior | Observed Result & Status |
|---|---|---|---|
| 1 | Empty Login / Empty Create Project / Empty Contractor | Block & inline validate | Login & Create Project validate cleanly (**PASS**); Blank Contractor submit fails silently with zero error message (**FAIL**). |
| 2 | Invalid login credentials (`wrong password`) | Clear `401` alert, keep email | Alert `"Invalid email or password."` (`HTTP 401`), email retained (**PASS**). |
| 3 | Duplicate project (`Metro Corridor Phase 1`) & duplicate contractor | `409` error, preserve inputs | Both returned `HTTP 409` with clear messages & preserved inputs; stale modal alert lingered on edit (**PARTIAL**). |
| 4 | Platform Admin opening delegated project & CS opening `/members` | `403 Forbidden`, zero leak | Both returned `HTTP 403` with clean access-denied panels; CS alert showed raw `'membership:read'` (**PASS**). |
| 5 | Conflicting `UNDERGROUND_CABLE_INSTALLATION` + unconfigured `ROAD_RESTORATION` slot | Block reservation & explain | Blocked cleanly (`ACTIVITY_INCOMPATIBILITY` / `ACTIVITY_RULE_UNCONFIGURED`), but left orphan `REQUESTED` packages with no UI to reschedule (**PARTIAL**). |
| 6 | Start/schedule `WP-2b` blocked by prerequisite `WP-1` | Block start until `WP-1` accepted | Shown `Blocked` with blocker banner; no `Start Work` action exposed; auto-unlocked when `WP-1` accepted (**PASS**). |
| 7 | Upload `unsupported.txt` to Evidence | Reject invalid format & recover | Client picker allowed `.txt` into broken draft before `HTTP 422` failure; `Retry`/`Remove` worked, but top error lingered after `Remove` (**PARTIAL**). |
| 8 | Submit for Inspection with `0/3` photos | Disable submit & explain | Button disabled with `"0 of 3 mandatory"` guidance (**PASS**). |
| 9 | Navigate away (`Overview` / `My Workspace`) with unsaved photo draft | Warn user before losing draft | **Zero warning prompt**; staged photo draft silently lost (**FAIL**). |
| 10 | Rapidly double-click `Start Work` | Idempotent single transition | Only **1** `POST .../start` fired (`HTTP 200`); second click ignored cleanly (**PASS**). |
| 11 | Full browser `reload()` on `/work-zones` with persisted data | Keep session & reload data | **Session dropped to `/login`** on reload; backend data persisted cleanly after re-auth (**FAIL**). |
| 12 | Open invalid work-package UUID link | Clean `404` error & recovery link | After re-auth from reload drop, rendered `HTTP 404` `"Work Package Unavailable"` + `Back to Work & Schedule` (**PASS**). |
| 13 | Review AI screening findings (`VISIBLE_ISSUE` & `VISIBLY_SATISFIED`) | Advisory-only separation | Clear `AI ADVISORY — NON-BINDING`, non-calibrated caveats; leaked internal `"Clef"` string & `"click Run AI Screening"` hint to FE (**PASS / Minor UX defect**). |
| 14 | FE views `Inspection` tab; QI submits blank rework reason | Hide QI controls; require reason | Zero QI controls rendered for FE; blank rework reason blocked client-side (**PASS**). |
| 15 | `Archive project` with open packages & reservations | Block archive & explain | Blocked (`HTTP 409`); inline alert offscreen above fold, toast occluded Save button, blockers not listed (**PARTIAL**). |

---

## 12. UX Issue Register

| ID | Sev | Page / Route | Persona | Observed Defect Summary | Primary Heuristic | Validation Status |
|---|---|---|---|---|---|---|
| **UX-E2E-001** | **P0** | Global (`AuthContext`) | All Roles | Browser refresh (`F5`) or direct URL navigation drops the in-memory JWT session and forces re-login. | H3: User Control & Freedom | Confirmed |
| **UX-E2E-002** | **P0** | `/coordination`, `WorkPackageWorkspace` | CS, PA | Conflicted requests create `REQUESTED` packages (`reservation: null`) with **no UI action anywhere** to reserve/reschedule later once the modal closes. | H7: Flexibility & Efficiency | Confirmed |
| **UX-E2E-003** | **P0** | `/work-zones` (Geoman Draw) | PA | Clicking a vertex inside an existing zone while drawing a new draft polygon selects that zone and **cancels/closes** the unsaved draft form. | H5: Error Prevention | Confirmed |
| **UX-E2E-004** | **P1** | `WP` Evidence (`390×844` Mobile) | FE | Mobile header/tabs consume `67%` of height (`0..566px`), horizontal tablist clips `Inspection`/`History`, and `Take Photo` / `Upload Existing Photo` fall below fold (`y=1118px`). | H8: Minimalist / Mobile Field | Confirmed |
| **UX-E2E-005** | **P1** | `/spatial-analysis` (`1440×900`) | PA, Inspectors | Renders `"Mobile spatial workspace view"` segmented tabs on `1440×900` desktop, hiding Tools and Results behind mobile tabs. | H4: Consistency & Standards | Confirmed |
| **UX-E2E-006** | **P1** | `/work-zones` (`1440×900`) | PA | `Work-zone inspector and controls` is pushed below fold (`y=1067`) and expanded Legend overlaps polygon corner with an inner scrollbar. | H8: Aesthetic & Minimalist | Confirmed |
| **UX-E2E-007** | **P1** | Project Overview / `Team & Standards` | PA | Empty project CTA skips setup (`Open Work & Schedule`), `Team & Standards` opens `Members` before `Contractors` with no inline prerequisite link, and Overview Attention (`2`) disagrees with Rules (`5` unconfigured). | H10: Help & Documentation | Confirmed |
| **UX-E2E-008** | **P1** | Global Toasts (`/contractors`, `/projects/:id`, `/work-zones`) | PA | Bottom-right toast covers `Create & associate contractor`, `Save project details`, and `Pan East` / `Reset view` controls (`ELEMENT_OCCLUDED`); blocked archive alert appears offscreen above fold. | H9: Error Recovery | Confirmed |
| **UX-E2E-009** | **P1** | `WP` Evidence (`Draft State`) | FE | Un-uploaded photo drafts vanish silently without confirmation prompt on tab or route switch; `.txt` files enter client draft before `422` failure; top error persists after `Remove`. | H5: Error Prevention | Confirmed |
| **UX-E2E-010** | **P1** | Conflict Card (`ACTIVITY_RULE_UNCONFIGURED`) & `AIScreeningPanel` | CS, FE | Shows `Configure compatibility rules` button to CS (non-PA) and `"click Run AI Screening to re-screen"` instruction to FE (no button). | H4: Consistency & Standards | Confirmed |
| **UX-E2E-011** | **P1** | Rework Cycle (`My Tasks`, `Evidence`) | FE | Rework card on `/` omits QI's actual defect reason; after `Reopen for Rework`, defect banner vanishes from Evidence, all 3 items force re-upload without item-level defect badges, and double banners show raw UUID/hash. | H6: Recognition Rather Than Recall | Confirmed |
| **UX-E2E-012** | **P2** | Across UI (Audit, Badges, AI Note, Denials) | All Roles | Exposes raw enums/jargon (`USER_CREATED_CLI`, `REWORK_REQUIRED (DECISION_RECORDED)`, `TRENCH_MARKOUT`, `(SKIPPED, NONE)`, `'membership:read'`, `"not comparable to Clef"`, `"AI:4 issue"`, raw UUIDs). | H2: Match System & Real World | Confirmed |
| **UX-E2E-013** | **P2** | `/platform-admin`, `/members`, `/contractors`, `/coordination` | PA, Plat Admin, CS | Narrow tables wrap emails/headers mid-word (`Contr / actor`, `uxaudit.cs / @example.c / om`, `2026-12- / 19`); nested scrollbars; `Request Work Slot` `<select>` chevrons wrap onto second line; modal buttons clip slightly on self-assign. | H8: Aesthetic & Minimalist | Confirmed |
| **UX-E2E-014** | **P2** | `/contractors` (Blank Submit) | PA | Clicking `Create & associate contractor` with blank fields fails silently with zero inline error feedback. | H1: Visibility of System Status | Confirmed |
| **UX-E2E-015** | **P2** | `/work-zones` (`STATIC` vs `DYNAMIC`), `/projects/:id` Overview | PA | Overview lacks `Accepted` (`1 of 5`) completion KPI; Static Zones header says `"Browse registry (view only)"` next to active `+ Register static zone`; `STATIC → DYNAMIC` switch does not re-fit bounds; selected Draft overrides dashed stroke. | H4: Consistency & Standards | Confirmed |
| **UX-E2E-016** | **P3** | `/login`, `/platform-admin` | All Roles | `/login` doesn't explain the 5 roles or recovery contact; `/` briefly flashes workspace skeletons before redirecting zero-project Platform Admin; Platform Admin assign dropdown includes already-assigned admins; redundant `Work Zones`/`Spatial Analysis` header buttons. | H10: Help & Documentation | Confirmed |

---

## 13. Recommendations (Component-Mapped)

### P0 — Essential Workflow Fixes
1. **Resilient Session Continuity (`AuthContext.tsx` / Backend Auth):** Implement an HttpOnly refresh-token cookie flow or explicit session restoration mechanism so browser refreshes and deep links do not boot users to `/login` mid-task.
2. **Add Post-Conflict Reserve/Reschedule Action (`WorkPackageWorkspacePage.tsx`, `CoordinationPage.tsx`, `WorkRequestFormPanel`):** Expose a **`Reserve / Change Slot`** action for `REQUESTED` (unreserved) packages inside the package `Overview`/`Planning` view and registers, reusing the existing reservation check & creation endpoints.
3. **Protect Draft Polygon Drawing from Hitbox Interception (`WorkZonesPage.tsx`, `WorkZoneMap.tsx`):** Disable feature-selection click handlers on existing persisted layers while Leaflet-Geoman draw/edit mode is active so overlapping zone boundaries can be traced cleanly without discarding the active draft.

### P1 — Major Usability Improvements
4. **Fix Mobile `390×844` Evidence Compression (`WorkPackageWorkspacePage.tsx`, `EvidenceChecklistPanel.tsx`):** Condense the mobile top header/metadata summary and switch the 5-tab bar to wrap or cleanly fit without clipping `Inspection`/`History` tabs, bringing the first incomplete checklist item's `Take Photo` / `Upload Existing Photo` controls above the `844px` fold.
5. **Fix Desktop `Spatial Analysis` & `Work-Zone Map` Layout (`SpatialAnalysisPage.tsx`, `WorkZonesPage.tsx`, `MapFurniture`):** Ensure desktop breakpoint renders side-by-side Tools / Map / Results on Spatial Analysis, dock `Work-zone inspector` alongside the map (`col-span`) on `1440×900`, and collapse the Legend by default (`Legend >`) when drawing.
6. **Guided Empty-Project Setup & Role Clarity (`ProjectAdministratorWorkspace.tsx`, `ProjectDetailPage.tsx`, `ProjectSubNav.tsx`):** Reorder `Team & Standards` to start with **Contractors → Team Members → Activity Rules → Checklists**; display a dismissible onboarding checklist on empty projects instead of leading with `Open Work & Schedule`; clarify on Coordination Hub for PAs that Contractor Supervisors initiate work slot requests.
7. **Toast Placement, Stale Alert Cleanup & Navigation Draft Guard (`ToastProvider.tsx`, `ProjectContractorsPage.tsx`, `EvidenceChecklistPanel.tsx`, `WorkPackageWorkspacePage.tsx`):** Move toasts to top-center/top-right away from bottom-right form buttons and map controls; add client-side MIME validation before creating broken image drafts + clear stale errors on `Remove`/input edit; prompt on tab/navigation away when un-uploaded photo drafts exist; preserve and surface the inspector's rework defect reason on both `My Tasks` cards and post-reopen `Evidence` views.
8. **Gate Non-Permitted CTAs (`ConflictResultCard.tsx`, `AIScreeningPanel.tsx`):** Hide `Configure compatibility rules` for non-`PROJECT_ADMINISTRATOR` roles and remove `"click Run AI Screening"` wording when the user lacks `AI_SCREENING_RUN` or the package is `ACCEPTED`.

### P2 & P3 — Interaction, Language & Visual Refinements
9. **Humanize Enum & UUID Leakage (`statusHelpers.ts`, `audit_service.py`, `HumanInspectionPanel.tsx`, `EvidenceChecklistPanel.tsx`):** Map `REWORK_REQUIRED`, `READY_TO_START`, `TRENCH_MARKOUT`, `(SKIPPED, NONE)`, and `"Clef"` to plain operational labels, list specific open packages/reservations on `Archive blocked` + scroll/focus the error inline, add explicit client-side required alerts on blank Contractor forms, add an `Accepted` progress KPI on Project Overview, fix `<select>` chevron wrapping and table `whitespace-nowrap`/word-wrap rules, and reconcile Project Overview vs Activity Rules unconfigured-pair counts.

---

## 14. Overall Product Assessment & Grounded UX Research

### Product Coherence Evaluation
InfraPulse behaves like a **cohesive lifecycle data model** whose core state machines (`REQUESTED → READY_TO_START → IN_PROGRESS → EVIDENCE_PENDING → UNDER_INSPECTION → REWORK_REQUIRED → ACCEPTED`), 3D conflict predicate, dependencies, and advisory AI vs human QA separation fit together logically. However, its **navigation and onboarding still reflect modular engineering phases rather than a unified human journey**: empty projects lack setup sequencing, two-role handoffs (`PA` vs `CS`) lack contextual explanation, conflicted packages strand users outside the booking modal, and raw backend identifiers surface whenever edge states appear.

### Research-Grounded Comparison (Observed Problems vs Authoritative Guidance)
1. **Error Recovery & Recognition vs Recall (Nielsen Norman Group — Complex Enterprise Applications):**
   - *External Research:* NN/g advises preventing errors via constraints before commit, surfacing errors inline in plain domain language without cryptic IDs, preserving user input, and allowing pick-from-list recognition rather than remembering context across screens.
   - *Observed in InfraPulse:* InfraPulse preserves duplicate-form inputs well, but violates plain-language recovery on `(SKIPPED, NONE)`, `USER_CREATED_CLI`, `Archive blocked` (rendering offscreen without listing open packages), and forces Field Engineers to recall which item failed once `Reopen for Rework` hides the rework banner.
2. **Human-in-the-Loop AI Calibration (Google PAIR Guidebook):**
   - *External Research:* PAIR emphasizes separating *recommendation* from *decision*, expressing probabilistic uncertainty cleanly to mitigate automation bias, and showing confidence only in ways that guide appropriate human scrutiny.
   - *Observed in InfraPulse:* InfraPulse implements this exceptionally well structurally—physical card separation (`AI ADVISORY — NON-BINDING` vs `HUMAN INSPECTION DECISION`), non-selected default outcomes, and explicit uncalibrated caveats prevented blind AI rubber-stamping during both `VISIBLE_ISSUE` (Rework) and `VISIBLY_SATISFIED` (Acceptance).
3. **Mobile Field-Work Usability (Construction & Field Service UX Patterns):**
   - *External Research:* Mobile field apps require chunked workflows, thumb-zone primary capture buttons (<10s time-to-first-action), >=`44–48px` touch targets, high contrast, and strict protection against losing in-progress field captures on accidental taps/drops.
   - *Observed in InfraPulse:* Checklist auto-advancing and `44–48px` capture buttons match field ergonomics well, **but** header vertical bloat pushing capture controls below `y=1118px`, clipped mobile tabs, and silent loss of un-uploaded drafts violate field resilience.
4. **WCAG 2.2 Reflow, Target Size & Obscuration (`1.4.10`, `2.5.8`, `2.4.11`):**
   - *Observed in InfraPulse:* Zero document-level horizontal overflow across all 4 viewports, yet internal tablist clipping (`390×844`) and toast occlusion of active controls (`Create & associate contractor`, `Save project details`, `Pan East`) fail the intent of unobstructed control visibility.
5. **Assumptions Requiring Real-User Validation:** Whether separating `Contractor Supervisor` (`+ Request Work`) from `Project Administrator` (no direct create CTA) matches field/PMO authority cleanly or slows real municipal project coordinators requires task-timed testing with actual civil engineers and project managers.

---

## 15. Final Acceptance Checklist

| Lifecycle Stage / Check | Status | Notes |
|---|---|---|
| Stage 1 — Platform Admin & Project Creation (Invite + Self-Assign) | **PASS** | Verified in browser (`UX Audit Delegated Corridor` + `UX Audit Lifecycle Corridor`), minor layout/modal clipping defects logged. |
| Stage 2 — Project Admin & Initial Setup Discovery | **PARTIAL** | All configuration succeeded, but setup order/tabs/guidance caused avoidable friction. |
| Stage 3 — Dynamic & Static Zones + Spatial Analysis + Map Usability | **PARTIAL** | Geometry creation/activation/overlap/mode switch worked; failed `page.reload()` session persistence and Geoman draw-hit cancellation. |
| Stage 4 — Contractors & Vendor Management + Team Assignments | **PARTIAL** | Registration, duplicate guard, and role scoping worked; blank-submit failed silently and toast occluded submit. |
| Stage 5 — Zone Reservations & 3D Conflict Validation | **PARTIAL** | `INCOMPATIBLE` & `ACTIVITY_RULE_UNCONFIGURED` detected cleanly, but conflicted `REQUESTED` packages hit a post-modal UI dead end; CS saw PA button. |
| Stage 6 — Work-Package Planning & Mandatory Dependencies | **PASS** | `WP-1 -> WP-2b` dependency blocking verified (`Blocked -> Ready to start`), minor layout wrap polish noted. |
| Stage 7 — Coordination Hub & Multi-Package Registers | **PARTIAL** | Filters/map sync worked once populated; PA lacked work-request guidance and Legend overlapped map. |
| Stage 8 — Field Execution & Evidence Submission | **PARTIAL** | Complete lifecycle + `0/3` gate + invalid `422` worked, but mobile fold density and unsaved draft loss degraded field UX. |
| Stage 9 — AI Visual Screening (Gemini Decision 2) | **PASS** | Live background screening flagged `4 VISIBLE_ISSUE` -> `4 VISIBLY_SATISFIED` safely as `AI ADVISORY — NON-BINDING`. |
| Stage 10 — Quality Inspector Human Decision (`REWORK_REQUIRED`) | **PASS** | Unselected default, mandatory reason enforcement, confirmation modal, and persisted decision verified. |
| Stage 11 — Rework & Resubmission -> Final Human Acceptance | **PASS** | Full cycle (`Submission #1` superseded -> `Submission #2` accepted) verified cleanly. |
| Stage 12 — Work Acceptance, Dependency Unlock, Audit & Archival Guard | **PARTIAL** | `WP-2b` unlocked, `67`-event audit & blocked `Archive project` (`409`) verified; project completion KPI absent and full project archival unexecuted while open test work remained. |
| Responsive Viewports (`1440×900`, `1280×800`, `768×1024`, `390×844`) | **PARTIAL** | Laptop & tablet clean with minor `<44px` pills; mobile clipped tabs & buried capture CTA; desktop Spatial Analysis stuck on mobile tabs. |
| Automated Accessibility Tooling / Screen Reader Traversal | **NOT TESTED** | Out of live-browser manual scope (referenced existing Vitest `axe` suite as separate test evidence only). |

---

## 16. Evidence Appendix & Final Evaluation Scorecard

### Host-Verified Visual & Runtime Evidence
*(Verified against host `BROWSER_HOST_FACTS` outputs from browser subagent `dfa1e970-f3fa-408a-a1b1-1954039f82b1`; all visited origins confirmed strictly `http://localhost:5173`, `blocked_origins: none`.)*

- **`final_step_28.png`** *(visually inspected)* — `UX Audit Lifecycle Corridor` Project Overview right after self-assigned creation (`Open Work & Schedule` primary CTA despite `0` zones/contractors).
- **`final_step_114.png`** *(visually inspected)* — `Work-Zone Boundary Map` (`1440×900`) showing `North Corridor Trench` & `Overlapping Utility Zone`, external `Pan`/`Reset`/`Selected work zone` controls, offscreen inspector wrap, and overlapping Legend scrollbar.
- **`final_step_192.png`** *(visually inspected)* — `WP-2b` (`Fiber Conduit Trunk Pull (13:00 Slot)`) `Blocked` state on `Planning` tab with mandatory predecessor banner.
- **`final_step_209.png`** *(visually inspected)* — `WP-1` `Evidence` tab (`0/3`) showing disabled `Submit for Inspection` state & checklist cards.
- **`final_step_239.png`** *(visually inspected)* — `WP-1` `Inspection` tab showing SeaweedFS-served `07_trench_missing_protection.png`, `REJECTED · REWORK_REQUIRED` ledger, and dashed Slate Indigo `AI VISUAL SCREENING`.
- **`final_step_276.png`** *(visually inspected)* — Project Overview showing bottom-right `"Archive blocked"` toast physically occluding `Save project details`.
- **`final_step_311.png`** *(recorded in host facts; DOM measurements captured)* — `WP-3b` Evidence tab at `390×844` mobile showing `0..566px` header consumption, `455 > 390` internal tablist clip, and `y=1118px` upload buttons.

### Final Evaluation Scorecard (1–10)

*(Methodology: Heuristic & task-completion expert scoring based exclusively on observed clicks, dead-ends, error recovery, role isolation, layout ergonomics, and lifecycle continuity across the executed evaluation—NOT a statistically validated user-satisfaction metric.)*

| Category | Score | Reasoning & Observed Evidence |
|---|---:|---|
| **First-time user experience** | **5 / 10** | Login and role homepages communicate immediate tasks well once populated, but `/login` omits role overview and an empty project points straight to `Open Work & Schedule` without setup guidance. |
| **Project creation experience** | **7 / 10** | Direct `/platform-admin` redirect, safe empty admin select, self-assignment checkbox, duplicate protection, and `Open Project Workspace` work well; docked modal clipping & narrow wrapped directory hurt polish. |
| **Navigation and information architecture** | **5 / 10** | Two-level hierarchy is clean conceptually, but full-reload session loss (`P0`), tab-vs-H1 mismatches, reversed `Team & Standards` order, and duplicate map links create confusion. |
| **Project administration** | **6 / 10** | All domain settings exist (`Modes`, `Contractors`, `Members`, `Rules`, `Checklists`), yet silent blank contractor submit, toast occlusion, mid-word table wraps, and attention-count mismatch reduce efficiency. |
| **Coordination Hub** | **6 / 10** | Map + synced registers + status/zone filters work cleanly once seeded, but PA sees zero work-request CTA/hint and Legend overlaps the map corner. |
| **Map usability** | **5 / 10** | Crisp CARTO Positron cartography, clear active/overlap geometry, external pan/reset strip; dragged down by polygon hitbox cancelling draw mode (`P0`), below-fold inspector, and desktop Spatial Analysis using mobile tabs. |
| **Work-package management** | **5 / 10** | Clear 5-tab workspace & strong `Blocked -> Ready to start` dependency tracking, severely undercut by the `P0` post-conflict dead end leaving `REQUESTED` packages unreservable in UI. |
| **Evidence submission** | **6 / 10** | Auto-advancing mandatory checklist (`3/3`) and disabled premature submit prevent incomplete runs; dragged down by `390×844` below-fold capture controls, silent loss of un-uploaded drafts, and `.txt` draft acceptance before `422`. |
| **AI Inspection UX** | **8 / 10** | Best-in-class non-binding framing (`AI ADVISORY — NON-BINDING`, Slate Indigo dashed border, non-calibrated confidence caveats, clear issue flagging); minor `"Clef"` string and FE `"click Run AI Screening"` copy leaks. |
| **Human Inspection UX** | **8 / 10** | Strongest end-to-end role flow: unselected default (`null`), mandatory defect reason, safe confirmation modal, clear photo switching, and Approval Pine strictly on human `ACCEPTED`; minor raw enum/ID clutter. |
| **Rework and resubmission** | **6 / 10** | Submission #1 vs #2 separation and history preservation work cleanly, but defect reasons vanish from Evidence after reopening, all 3 items force blind re-upload, and `My Tasks` rework card hides the defect detail. |
| **Project completion experience** | **5 / 10** | Backend safely blocks premature archival (`409`), but Project Overview shows zero completion percentage/`Accepted` count, confirmation doesn't warn of open blockers, and blocked alert renders offscreen behind toast. |
| **Role-based usability** | **7 / 10** | Clear RBAC isolation, role-tailored homequeues (`My Tasks`, `Pending Inspections`, `Schedule & Requests`), and explicit `403` screens; minor leaks (`Configure compatibility rules` shown to CS, FE AI prompt wording). |
| **Visual design and hierarchy** | **7 / 10** | Cohesive `DESIGN.md` drafting aesthetic, crisp typography, disciplined semantic colors; hurt by toast occlusion, mid-word table wraps, and Spatial Analysis/Work-Zone desktop layout flaws. |
| **Responsive experience** | **5 / 10** | Desktop/laptop/tablet avoid root overflow (`768×1024` clean), but mobile (`390×844`) clips the package tablist (`Inspection`/`History`) and pushes field evidence actions completely below the fold. |
| **Accessibility** | **6 / 10** | Good dialog focus, `aria-invalid`, and native controls; impacted by mobile tab clipping (`1.4.10`), toast obscuring controls (`2.4.11`), duplicate `Initial Project Administrator *` label, and `<44px` tablet/mobile header links. |
| **Error handling and recovery** | **6 / 10** | Conflict cards, duplicate `409` form preservation, `403`/`404` recovery links, and blank-reason validation are clear; undermined by silent blank contractor submit, persistent stale alerts, and un-uploaded draft loss. |
| **Overall lifecycle coherence** | **6 / 10** | Domain rules (`Plan → Reserve → Execute → Evidence → Advisory AI → Human QA → Rework → Accept → Unlock`) fit together soundly, but real users face critical dead-ends on session reload, conflict recovery, and empty-project onboarding. |

- **Overall Weighted UX Score:** **6.1 / 10** *(simple mean across 18 categories: `109 / 18 = 6.06`; core QA/AI stages score `8/10`, while operational navigation, setup continuity, and mobile/map ergonomics pull the end-to-end average down).*
- **Most Successful User Journey:** **Quality Inspector (`Stage 10–11`)** — immediate queue discovery (`1` click), intuitive multi-photo comparison, clear non-binding Gemini advisory separation, safe unselected decision controls, and unambiguous `REWORK_REQUIRED → ACCEPTED` progression.
- **Most Problematic User Journey:** **Reservation Conflict Recovery & Empty-Project Setup (`Stages 2, 3 & 5`)** — reversed `Team & Standards` tabs without setup checklist, Geoman vertex clicks cancelling draft zones, and orphaned `REQUESTED` packages with no UI path to reschedule after a conflict.
- **Three Biggest Usability Risks:**
  1. **Silent session drop on page reload / URL load (`UX-E2E-001`)** breaking field and inspection workflows mid-task.
  2. **Post-conflict orphaned `REQUESTED` packages (`UX-E2E-002`)** forcing duplicate package creation because no UI reschedule button exists.
  3. **Mobile field evidence fold & unsaved draft loss (`UX-E2E-004`, `UX-E2E-009`)** combined with **Geoman draft-zone cancellation (`UX-E2E-003`)**.
- **Five Highest-Impact Improvements:**
  1. Persist authentication sessions across browser reloads (`HttpOnly` refresh / safe rehydration).
  2. Add **`Reserve / Change Slot`** to `REQUESTED` work packages and registers.
  3. Lock out existing polygon click-selection during Geoman draw/edit mode and fix desktop `Spatial Analysis` / `Work Zones` layout splits.
  4. Compress `390×844` Work-Package Evidence header/tabs so `Take Photo` / `Upload Existing Photo` fit cleanly above the fold, and warn before discarding un-uploaded drafts.
  5. Add a guided empty-project setup sequence (`Contractors → Members → Rules → Zones`), hide non-permitted CTAs (`Configure rules` for CS), relocate toasts away from submit buttons, and replace raw enums/UUIDs in user copy.
