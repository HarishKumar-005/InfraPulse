# InfraPulse — Product Requirements Document (PRD)

**Status:** Implementation baseline v1.0  
**Team:** Tech Igniters  
**Delivery:** Four-week proof of concept  
**Primary workflow:** Road cutting → underground utility installation → road restoration → evidence review → human acceptance

## 1. Product overview and outcome

InfraPulse is a geospatial infrastructure work-zone coordination and evidence-linked quality-assurance platform for projects where multiple contractors perform interdependent activities in nearby or overlapping areas.

It allocates work zones and time windows, prevents conflicting activities, enforces task dependencies, captures required photographs, screens images for one visible road condition (potholes), and preserves authorised human inspection decisions with an append-only audit history.

This is a demonstrable POC, not a production-certified construction inspection system.

## 2. Problem statement

Broad geographic labels are too coarse to represent exact work areas and activity sequences. Poor coordination can cause overlapping reservations, unsafe sequencing, blocked downstream work, missing evidence and delayed acceptance.

**Product outcome:** a shared, traceable workflow from work request to reservation, execution, evidence submission, AI-assisted screening and human inspection.

## 3. Roles

- **Project Administrator (PA):** manages projects, users, contractors, zones, activities, compatibility and evidence requirements.
- **Contractor Supervisor (CS):** manages their contractor's work packages, requests reservations, assigns field engineers and monitors evidence/rework.
- **Field Engineer (FE):** executes assigned work, updates permitted progress states and submits required evidence.
- **Quality Inspector (QI):** reviews evidence and AI findings, records inspection decisions and requests rework or accepts completed work.

Every protected action is authorised by the backend using role, project membership, contractor ownership and resource scope. UI visibility is not a security boundary.

## 4. Role and permission matrix

Legend: **A** = allowed; **Own** = own contractor's packages; **Assigned** = assigned packages; **Project** = authorised project only; **No** = not allowed. All permissions are subject to backend resource checks and state preconditions.

| Action | Contractor Supervisor | Field Engineer | Quality Inspector | Project Administrator |
|---|---|---|---|---|
| View authorised project dashboard | Project | Assigned/Project | Project | A |
| Create/edit project | No | No | No | A |
| Archive project | No | No | No | A; no active work |
| Create/invite/deactivate users | No | No | No | A |
| Assign roles/project membership | No | No | No | A |
| Create/edit contractor organisation | No | No | No | A |
| View contractor directory | Project | Assigned/Project | Project | A |
| Create work-zone draft | Own project request | No | No | A |
| Edit own unreserved zone proposal | Own | No | No | A |
| Activate/suspend/archive work zone | No | No | No | A |
| View project zones | Project | Assigned/Project | Project | A |
| Configure activity types | No | No | No | A |
| Configure activity compatibility | No | No | No | A |
| Configure evidence requirements | No | No | No | A |
| Create work package | Own | No | No | A |
| Edit own unstarted work package | Own | No | No | A |
| Assign field engineer | Own | No | No | A |
| View work package | Own | Assigned | Project | A |
| Preview reservation conflicts | Own | No | Read-only | A |
| Submit reservation request | Own | No | No | A |
| Cancel eligible own reservation | Own, before execution | No | No | A |
| Create/edit task dependency | Request only | No | No | A |
| View dependency/readiness graph | Own | Assigned | Project | A |
| Start assigned work | No | Assigned, if READY_TO_START | No | No |
| Update execution progress | No | Assigned | No | A, audited |
| Upload evidence | Own package | Assigned package | No | A, audited |
| View evidence | Own | Assigned | Project | A |
| Retry failed screening | Request only | Request only | A | A |
| View AI findings | Own | Assigned | A | A |
| Record ACCEPTED decision | No | No | A, project-authorised | No |
| Record REWORK_REQUIRED decision | No | No | A, project-authorised | No |
| Resubmit evidence after rework | Own | Assigned | No | A, audited |
| View audit events | Own relevant events | Own relevant events | Project | A |
| Modify/delete audit events | No | No | No | No |
| Change project settings | No | No | No | A |

**Permission clarifications**
- Project access requires membership; it does not grant access to every project.
- Contractor Supervisor access is scoped to their contractor's packages and evidence.
- Field Engineer access is scoped to assigned packages.
- Quality Inspectors review project evidence but cannot change contractor submissions.
- Administrators configure the system but cannot impersonate inspectors or record inspection acceptance.
- No application role can update or delete historical audit events.

## 5. Core domain concepts

- **Project:** bounded infrastructure programme.
- **WorkZone:** valid polygonal geography within a project.
- **ActivityType:** operation such as ROAD_CUTTING, UNDERGROUND_CABLE_INSTALLATION or ROAD_RESTORATION.
- **WorkPackage:** unit of work with project, contractor, activity, zone/geometry, planned time window, owner and lifecycle.
- **Reservation:** approved allocation of a work zone and time window.
- **TaskDependency:** directed predecessor → successor relationship.
- **EvidenceRequirement:** required photo category for an activity/work package.
- **Evidence:** metadata and private object-storage reference for an uploaded original.
- **AIFinding:** model-generated advisory screening result.
- **HumanDecision:** independent authorised inspector decision.
- **AuditEvent:** append-only record of a significant action.

## 6. Work-zone lifecycle state machine

Zone lifecycle is distinct from work-package lifecycle.

### 6.1 States

| State | Meaning |
|---|---|
| DRAFT | Proposed or edited; not reservable |
| ACTIVE | Validated and available for work-package requests |
| SUSPENDED | Temporarily unavailable for new reservations |
| ARCHIVED | Retired from active project use; terminal |

### 6.2 Allowed transitions

| From | To | Triggering role | Preconditions |
|---|---|---|---|
| DRAFT | ACTIVE | Project Administrator | Valid non-empty polygon, SRID 4326, active project |
| ACTIVE | SUSPENDED | Project Administrator | Reason supplied; existing reservations remain recorded |
| SUSPENDED | ACTIVE | Project Administrator | Suspension reason resolved; geometry remains valid |
| ACTIVE | ARCHIVED | Project Administrator | No in-progress work; active/future reservations resolved |
| SUSPENDED | ARCHIVED | Project Administrator | No in-progress work; active/future reservations resolved |
| DRAFT | ARCHIVED | Project Administrator | Draft no longer required |

No transition out of ARCHIVED is allowed. A zone with in-progress work cannot be archived. Suspending blocks new reservations; it does not silently cancel existing ones. Cancellation/reassignment is explicit and audited.

### 6.3 Geometry rules

- Polygon or MultiPolygon, canonical storage as MultiPolygon SRID 4326.
- Geometry must be valid and non-empty.
- Reject invalid rings, self-intersections, empty geometry and unsupported types.
- Validate on backend; normalise incoming GeoJSON.
- Spatial intersection includes boundary contact.

## 7. Work-package lifecycle

| State | Meaning |
|---|---|
| DRAFT | Being prepared |
| REQUESTED | Submitted for reservation |
| RESERVED | Reservation confirmed |
| BLOCKED | Mandatory predecessor incomplete or explicit blocker exists |
| READY_TO_START | Reservation active and mandatory predecessors accepted |
| IN_PROGRESS | Authorised engineer started work |
| EVIDENCE_PENDING | Work submitted with evidence |
| UNDER_INSPECTION | Inspector review in progress |
| REWORK_REQUIRED | Inspector requires correction/new evidence |
| ACCEPTED | Inspector accepted work |
| CANCELLED | Work package cancelled |

Allowed transitions:
- DRAFT → REQUESTED
- REQUESTED → RESERVED or DRAFT (returned for correction)
- RESERVED → BLOCKED or READY_TO_START
- BLOCKED → READY_TO_START when all mandatory predecessors are accepted and reservation remains valid
- READY_TO_START → IN_PROGRESS
- IN_PROGRESS → EVIDENCE_PENDING
- EVIDENCE_PENDING → UNDER_INSPECTION
- UNDER_INSPECTION → ACCEPTED or REWORK_REQUIRED
- REWORK_REQUIRED → EVIDENCE_PENDING after resubmission
- Eligible non-terminal states → CANCELLED under cancellation policy

Only a Quality Inspector can cause UNDER_INSPECTION → ACCEPTED or REWORK_REQUIRED. No contractor, field engineer, administrator, AI result or direct status patch can accept work.

## 8. Reservation conflict logic

A request includes project, work package, polygon, UTC start/end, activity and contractor.

### 8.1 Three-dimensional conflict predicate

A reservation conflicts with an existing active reservation only when all three conditions hold:

1. **Spatial:** geometries intersect (`ST_Intersects` semantics; boundary contact counts).
2. **Temporal:** UTC intervals overlap.
3. **Activity:** configured compatibility matrix marks the activity pair INCOMPATIBLE.

For half-open intervals `[start, end)`:

```python
existing_start < requested_end and requested_start < existing_end
```

Thus 09:00–11:00 and 11:00–13:00 do not overlap. Timestamps must be timezone-aware and normalised to UTC. No automatic time buffer in MVP.

### 8.2 Activity compatibility matrix

Compatibility is project-configurable and symmetric. `INCOMPATIBLE` creates an activity conflict when spatial and time overlap also exist. `COMPATIBLE` does not create an activity conflict by itself. An unconfigured pair is **UNCONFIGURED** and fails closed: reject with a configuration-required explanation until an administrator configures it.

Initial conservative seed rules:

| Activity A | Activity B | Rule | Reason |
|---|---|---|---|
| ROAD_CUTTING | ROAD_CUTTING | INCOMPATIBLE | Duplicate overlapping road work |
| ROAD_CUTTING | UNDERGROUND_CABLE_INSTALLATION | INCOMPATIBLE | Concurrent operations interfere |
| ROAD_CUTTING | ROAD_RESTORATION | INCOMPATIBLE | Restoration cannot overlap active cutting |
| UNDERGROUND_CABLE_INSTALLATION | UNDERGROUND_CABLE_INSTALLATION | INCOMPATIBLE | Conflicting utility work |
| UNDERGROUND_CABLE_INSTALLATION | ROAD_RESTORATION | INCOMPATIBLE | Restoration follows installation/inspection |
| ROAD_RESTORATION | ROAD_RESTORATION | INCOMPATIBLE | Avoid competing restoration operations |

These are conservative POC defaults, not universal civil-engineering rules. Administrators may configure more activities/pairs. Pair rules are symmetric. Dependencies separately enforce predecessor/successor order.

### 8.3 Reservation transaction

- `/reservations/check` is preview only and does not guarantee availability.
- `/reservations` repeats all validation inside the creation transaction.
- Acquire a project-specific transaction-scoped PostgreSQL advisory lock before checking active reservations.
- Query conflicts and insert in the same transaction.
- Every reservation writer uses the same lock convention.
- On conflict, return structured reasons and authorised conflicting resource references; do not insert.
- Commit only after reservation and audit event are written; otherwise roll back.

### 8.4 Conflict reason codes

`SPATIAL_OVERLAP`, `TIME_OVERLAP`, `ACTIVITY_INCOMPATIBILITY`, `ACTIVITY_RULE_UNCONFIGURED`, `DEPENDENCY_BLOCKED`, `ZONE_NOT_ACTIVE`, `INVALID_GEOMETRY`, `RESERVATION_WINDOW_INVALID`.

Return human-readable explanation and, when authorised, conflicting work-package/zone IDs and suggested action.

## 9. Task dependency rules

- Dependencies are directed predecessor → successor edges.
- Graph must be acyclic; reject cycles.
- Successor may be created/reserved before predecessor acceptance for planning.
- Successor cannot become READY_TO_START or IN_PROGRESS until every mandatory predecessor is ACCEPTED.
- Any predecessor in REWORK_REQUIRED, UNDER_INSPECTION, EVIDENCE_PENDING, IN_PROGRESS, BLOCKED or any non-ACCEPTED state blocks successor.
- If an accepted predecessor is reopened through an authorised correction workflow, recompute downstream readiness.
- Backend computes readiness; never trust a client-supplied readiness flag.
- Readiness response lists blocking predecessor IDs/states; impact graph shows downstream affected packages.

## 10. Evidence upload and QA inspection

### 10.1 Evidence requirements

Administrator configures required evidence categories by activity. Initial road-restoration checklist:
1. Before-restoration work-area photo.
2. Completed road-surface photo.
3. Wide-angle final work-area photo.

Completeness:

`accepted_required_items / total_required_items * 100`

This is checklist coverage, not physical quality or AI confidence. Missing items remain visible.

### 10.2 Upload and storage

1. Authorised supervisor/assigned engineer uploads JPG/PNG.
2. Backend checks role, project/package access, package state, size, extension allowlist, MIME, file signature, actual image decode and dimensions.
3. Generate server-side random object key; never use original filename as path.
4. Calculate SHA-256 of accepted original bytes.
5. Store binary in private SeaweedFS S3-compatible storage.
6. Store metadata/object key in PostgreSQL.
7. Append audit event.
8. Serve only after backend authorisation, using short-lived signed fetch URL or backend stream.

Bucket is private. Never expose bucket credentials or permanent public object URLs.

### 10.3 AI screening :

- Sole MVP class: pothole.
- Baseline: selected fine-tuned YOLOX-S model in ONNX format.
- Runtime: ONNX Runtime CPU only.
- OpenCV handles decoding and model-specific preprocessing/post-processing.
- Store model/version, preprocessing version, inference time, detections (class, confidence, bounding box) and status.
- AI cannot assess asphalt thickness, compaction, subsurface quality or certify entire road construction.

Statuses:
- `PENDING`: created/awaiting execution in synchronous POC flow.
- `COMPLETED`: valid inference completed, including valid zero detections.
- `FAILED`: model/runtime/input/timeout/storage error prevented valid result.

FAILED is not equivalent to COMPLETED with zero detections. Never show “no pothole detected” for failed inference. Display explicit failure and allow authorised retry.

### 10.4 Human inspection

1. Inspector views original photos, checklist completeness, AI findings/overlays and model version.
2. Inspector independently assesses evidence.
3. Inspector records ACCEPTED or REWORK_REQUIRED with timestamp, inspector ID and comments/rework reasons.
4. Store decision separately from AI findings.
5. Update work-package state and downstream readiness transactionally.
6. Append audit event.

AI cannot create/modify human decisions. Administrators cannot impersonate inspectors.

## 11. Audit history

Audit events are append-only through normal application operations. Record actor ID/effective role, UTC timestamp, action, entity type/ID, project, structured details and request/correlation ID. Record authentication, configuration, reservation, dependency, status, evidence, screening and inspection events. Do not store passwords, tokens, secrets or unnecessary sensitive data. No API/UI operation may edit/delete audit events.

## 12. End-to-end MVP journeys

### A — Project setup
1. Administrator signs in, creates project and contractors.
2. Configures activity types and symmetric compatibility pairs.
3. Configures evidence categories.
4. Draws, validates and activates work-zone polygon.
5. Adds users and project role memberships.

### B — Request and reserve
1. Supervisor creates a work package for their contractor.
2. Selects activity, zone/geometry and UTC window.
3. Previews conflicts.
4. If conflict exists, sees reason, conflicting zone overlay and suggested action.
5. Revises or submits.
6. Backend revalidates under transaction lock and confirms/rejects.

### C — Dependency-controlled execution
1. Configure predecessor/successor relationship.
2. Successor can be planned/reserved but is BLOCKED while predecessor is not ACCEPTED.
3. Engineer sees assigned work and readiness reason.
4. Backend recomputes readiness after predecessor acceptance.
5. Engineer starts only when READY_TO_START.

### D — Evidence and inspection
1. Engineer/supervisor submits required photos.
2. Backend validates, hashes and stores originals in SeaweedFS.
3. Checklist completeness is calculated.
4. ONNX CPU screening stores COMPLETED or FAILED.
5. Inspector reviews original evidence and AI findings.
6. Inspector accepts or requests rework.
7. Audit and downstream readiness update.

### E — Rework
1. Inspector records REWORK_REQUIRED with reasons.
2. Contractor resubmits corrected/missing evidence.
3. Screening may run again.
4. Inspector makes a new independent decision.
5. Downstream work remains blocked until ACCEPTED.

## 13. MVP screens

Login; project dashboard; project/contractor/user administration; map-based work-zone management; activity/compatibility configuration; work-package list/detail; reservation request and explainable conflict panel; dependency/readiness/impact view; field execution workspace; evidence checklist/upload history; AI findings and failure state; inspector review/decision; audit-event view.

## 14. Non-functional requirements

- **Security:** backend RBAC/resource authorisation, private object storage, secrets in environment, validated uploads.
- **Integrity:** transaction-safe reservations, valid geometry, foreign keys, append-only audit history.
- **Reliability:** explicit errors, failed inference never clean, safe retries, reproducible Compose setup.
- **Performance:** measure reservation and CPU inference latency; no unmeasured production SLA.
- **Maintainability:** modular monolith, typed schemas, migrations, tests, clear boundaries.
- **Portability:** local Docker Compose; no mandatory GPU or paid cloud service.
- **Usability:** clear conflict explanations, readiness blockers, evidence completeness and decision status.
- **Observability:** structured logs with request IDs; no secrets/image contents in logs.

## 15. Acceptance criteria

1. Administrator creates project, users, contractors and activity rules.
2. Administrator creates/activates valid polygon zone.
3. Invalid/empty/unsupported geometry is rejected server-side.
4. Reservation rejected when spatial intersection, UTC time overlap and activity incompatibility all apply.
5. Boundary-touching geometries count as intersecting.
6. Adjacent half-open time windows do not overlap.
7. Unconfigured activity pair rejected with explicit reason.
8. Concurrent conflicting requests cannot both be confirmed.
9. Successor cannot start before mandatory predecessors are ACCEPTED.
10. Authorised contractor/engineer uploads valid evidence; invalid files rejected.
11. Binary stored in SeaweedFS; metadata in PostgreSQL.
12. Checklist completeness calculated deterministically.
13. AI returns COMPLETED or FAILED; FAILED is never presented as clean.
14. Only Quality Inspector records ACCEPTED/REWORK_REQUIRED.
15. AI findings separate from human decisions.
16. Significant changes create append-only UTC audit events.
17. Clean environment starts with documented Docker Compose instructions.
18. Backend/frontend tests cover principal business rules and permission boundaries.

## 16. Explicit non-goals

No microservices, Kubernetes, payments, automatic payment release, live GPS tracking, native mobile apps, autonomous AI approval, chatbot, blockchain, predictive scheduling, multiple defect classes, GPU requirement, paid hosted model API or production construction certification.

## 17. Four-week delivery phases

Always use phase and week together in implementation prompts and reports.

| Phase | Week | Scope | Exit demonstration |
|---|---|---|---|
| Phase 1 | Week 1 | Repo/environment, Docker services, DB/migrations, auth/RBAC, projects/contractors, map and persisted zones | Admin creates project and saved zone |
| Phase 2 | Week 2 | Activities/compatibility, work packages, spatial/time conflict, transaction lock, dependencies, explanations | Conflict blocked with reason; dependent work blocked |
| Phase 3 | Week 3 | Execution, secure upload, SeaweedFS, checklist, ONNX CPU screening, inspector, rework, audit | Upload → screening → human decision |
| Phase 4 | Week 4 | Integration, errors, security, tests, UI polish, demo data, measurements, docs and rehearsal | Complete end-to-end demo |

## 18. Metrics and reporting

Measure conflict detection recall on labelled reservation tests; reservation correctness; evidence checklist correctness; pothole precision/recall on held-out data; CPU inference latency; inspection turnaround only if valid timestamps exist; rework rate only with a valid denominator and baseline.

Previously discussed 95% values are proposed targets, not achieved results. Never report model-card metrics as InfraPulse results. Record dataset split, model version, machine, sample count and evaluation conditions.

## 19. Assumptions and boundaries

- Initial demo is one road-infrastructure project scenario.
- Seed activities: ROAD_CUTTING, UNDERGROUND_CABLE_INSTALLATION, ROAD_RESTORATION.
- Compatibility is configurable and conservative; administrator owns configuration.
- Work zones are project-managed polygons; no live GPS.
- Public OpenStreetMap tiles are for modest demo traffic with attribution/policy compliance; tile URL is configurable.
- Model weights and RDD2022 dataset must follow their own licence/attribution terms.
- Verify actual ONNX runtime compatibility, preprocessing/post-processing and held-out performance before accuracy claims.
- Development target: Windows 11, Python 3.13, Node.js 24 and Docker Compose; lock exact dependency versions in manifests.
