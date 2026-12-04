---
trigger: manual
description: "Invoke with @release-audit before merging a feature, completing a phase, preparing the Virtusa milestone submission, or creating the final InfraPulse POC release."
---

# InfraPulse Pre-Merge & Milestone Release Audit

Run this checklist before merge, milestone sign-off or release. Read `@AGENTS.md`, `@.agents/rules/backend-standards.md`, `@docs/PRD.md`, `@docs/ARCHITECTURE.md` and `@DESIGN.md` first. State the current phase and week (Phase 1–4 / Week 1–4).

Do not mark a checklist item complete without inspecting the implementation or running the relevant verification. Report **PASS**, **FAIL**, **NOT RUN** or **NOT APPLICABLE** for each item, with evidence (file, test, command output or browser observation). Never conceal an unresolved failure.

## 1. Architecture and scope integrity

- [ ] Three-layer modular monolith retained; no microservices, Kubernetes, Redis, Celery, RabbitMQ or unapproved infrastructure added.
- [ ] Backend boundaries remain `api/`, `services/`, `repositories/`, `models/`, `schemas/`, `vision/`, `storage/`, `core/` and `db/` under `backend/app/`.
- [ ] Frontend and backend contracts remain under `/api/v1`; no undocumented route or payload changes.
- [ ] Only MVP use case and one AI class (pothole) implemented; explicit non-goals not introduced.
- [ ] Phase/week scope and milestone exit criteria are met; any phase deviation is documented and approved.

## 2. RBAC and resource-level access

- [ ] Exact roles used: `PROJECT_ADMINISTRATOR`, `CONTRACTOR_SUPERVISOR`, `FIELD_ENGINEER`, `QUALITY_INSPECTOR`.
- [ ] Every protected API operation authenticates and checks active user, project membership and resource scope.
- [ ] Contractor Supervisor is limited to own contractor packages/evidence.
- [ ] Field Engineer is limited to assigned packages.
- [ ] Quality Inspector can review authorised project evidence and alone records `ACCEPTED` / `REWORK_REQUIRED`.
- [ ] Project Administrator cannot impersonate inspector or record QA acceptance.
- [ ] UI gating is not treated as security; direct API access tests cover 401/403 and inaccessible resource cases.
- [ ] No IDOR path exposes projects, zones, packages, evidence or audit data across memberships.

## 3. Geospatial and reservation correctness

- [ ] Work-zone/reservation geometry canonicalised as `geometry(MultiPolygon, 4326)`.
- [ ] Backend validates non-empty geometry, geometry type, SRID 4326 and `ST_IsValid`; invalid geometry returns structured 422 with safe reason.
- [ ] GiST indexes exist for `work_zones.geometry` and `reservations.reserved_geometry`.
- [ ] Spatial checks use index-aware `ST_Intersects`; boundary contact is treated as intersection.
- [ ] UTC timestamps are timezone-aware; naive values are rejected.
- [ ] Half-open interval logic is tested: adjacent intervals do not overlap; true overlaps do.
- [ ] Activity compatibility is symmetric; unconfigured pairs fail closed with `ACTIVITY_RULE_UNCONFIGURED`.
- [ ] Conflict requires spatial intersection AND UTC time overlap AND incompatible activity.
- [ ] `/api/v1/reservations/check` is preview only; `/api/v1/reservations` revalidates at commit.
- [ ] All reservation writers use the same project-scoped transaction advisory lock.
- [ ] Concurrent conflicting requests cannot both confirm; test uses independent DB sessions/connections.
- [ ] Reservation and `audit_events` insertion are atomic; rollback leaves neither partial booking nor orphan audit event.

## 4. State machine and dependencies

- [ ] Work-zone states match PRD: `DRAFT`, `ACTIVE`, `SUSPENDED`, `ARCHIVED`.
- [ ] Work-package states/transitions match PRD; no client-controlled arbitrary status patch.
- [ ] Zone cannot be archived while work is in progress; suspension does not silently cancel reservations.
- [ ] Dependency graph is acyclic; self-edge and cycle tests exist.
- [ ] Successor may be planned/reserved but cannot become `READY_TO_START` or start before every mandatory predecessor is `ACCEPTED`.
- [ ] Readiness/blocker explanation is computed by backend and downstream impact is recomputed after relevant decisions.

## 5. Evidence, storage and AI integrity

- [ ] Image bytes are in private SeaweedFS bucket `infrapulse-evidence`; PostgreSQL stores metadata/object keys only.
- [ ] Object keys follow project/work-package/submission/evidence path and are server-generated.
- [ ] Upload validates allowlisted format, size, MIME/signature, decode, dimensions and pixel count.
- [ ] SHA-256 metadata matches original accepted bytes; original filename is never a storage path.
- [ ] Authorised evidence fetch uses backend authorisation and short-lived signed URL or backend stream.
- [ ] ONNX runtime uses `CPUExecutionProvider` only; no GPU execution provider configured.
- [ ] Model input/output preprocessing and postprocessing are verified against the actual ONNX artefact.
- [ ] `ai_findings` and `human_decisions` remain separate tables and code paths.
- [ ] Failed/missing/timed-out inference records `FAILED` with `inference_failed` or an appropriate specific error code.
- [ ] FAILED is never shown as zero detections, “no pothole detected”, clean, pass or accepted.
- [ ] Tests cover model missing, load failure, corrupt input, invalid tensor, timeout, zero-detection COMPLETED and FAILED.
- [ ] AI cannot write human decisions or accept work; only authorised Quality Inspector can create the human decision.
- [ ] Evidence completeness is checklist coverage, not AI confidence or a certification score.

## 6. Audit trail and data integrity

- [ ] `audit_events` records actor, effective role, action, entity, project, UTC timestamp, request ID and safe details.
- [ ] Reservation and inspection decision audit writes are in the same transaction as the domain change where practical.
- [ ] No application route/repository updates or deletes audit rows.
- [ ] Audit coverage includes configuration, reservations, dependencies, work transitions, evidence, screening, retries and inspector decisions.
- [ ] No secrets, passwords, tokens, presigned URLs or raw image bytes are stored in audit details/logs.
- [ ] No unapproved destructive migration or data reset occurred.

## 7. Alembic and database release safety

- [ ] Migration history and model metadata reviewed; no silent schema change.
- [ ] New migration is focused and generated SQL manually reviewed.
- [ ] Fresh database upgrade is tested.
- [ ] Upgrade from previous revision is tested.
- [ ] Downgrade is tested only if safe and non-destructive; destructive downgrade requires owner approval.
- [ ] PostGIS extension, SRID, geometry types, GiST indexes, foreign keys and check constraints are present.
- [ ] No applied migration was rewritten to change historical schema.

## 8. API, tests and runtime checks

Run and record actual outcomes from repository root:
```powershell
backend/.venv/Scripts/python.exe -m pytest backend/tests -q
backend/.venv/Scripts/python.exe -m ruff check backend
backend/.venv/Scripts/python.exe -m mypy backend/app
backend/.venv/Scripts/python.exe -m alembic -c backend/alembic.ini check
docker compose config
docker compose up -d --build
docker compose ps
```

From `frontend/`:
```powershell
npm run typecheck
npm run lint
npm test -- --run
npm run build
```

- [ ] API error envelope matches `{"error":{"code","message","details","request_id"}}`.
- [ ] No stack trace or internal credential appears in client responses.
- [ ] Automated tests cover business invariants and role boundaries; no assertions were weakened to obtain passing results.
- [ ] Compose services are healthy and persistent volumes are not removed during routine shutdown.
- [ ] Actual browser walkthrough is performed via `/browser` when UI is part of the milestone.

## 9. DESIGN.md visual compliance

Verify desktop at 1440px and tablet at 768px using `/browser`:
- [ ] Warm survey-paper chrome, drafting-white panels and crisp 1px hairlines; map remains primary desktop surface.
- [ ] Primary accent is Survey Blue; pure black, neon gradients, heavy glassmorphism and emoji KPI hero banners are absent.
- [ ] Approval Pine appears only for a persisted human `ACCEPTED` decision.
- [ ] Slate Indigo appears only for AI advisory findings; all AI findings say non-binding.
- [ ] Fault Rust appears for failed ONNX inference; no failed state has a green check or clean wording.
- [ ] Draft/Active/Conflict/Blocked map geometries differ by both stroke pattern and color.
- [ ] Coordinates, SRID, UTC timestamps, IDs, confidence and audit hashes use monospace/tabular numerals.
- [ ] Evidence photo, AI advisory and human sign-off ledger are visibly separate.
- [ ] Conflict card shows conflicting zone/work-package identifiers, UTC window, incompatible activity pair and `Focus Overlap on Map`.
- [ ] Audit history is labelled append-only and has no edit/delete controls.
- [ ] Below 1024px touch targets are at least 44 × 44 CSS px; page has no horizontal overflow.
- [ ] 403, loading, empty, failed and retry states are intentionally designed.

## 10. Secrets, repository hygiene and final report

- [ ] `.env` and model secrets/credentials are git-ignored; `.env.example` contains safe placeholders only.
- [ ] No secrets in source, commits, logs, screenshots, browser artefacts or frontend `VITE_` variables.
- [ ] No unrelated files or generated artefacts are included in the merge.
- [ ] Documentation updated for any approved behaviour/API/schema change.
- [ ] Final report lists phase/week, commit or merge reference, files changed, commands and actual results, browser viewport/results, known limitations, metric sample counts and decisions needing owner approval.

**Release decision:** do not recommend merge/release while any security, data-integrity, reservation-concurrency, failed-inference, human-approval separation or audit immutability check is FAIL. NOT RUN is not PASS.
