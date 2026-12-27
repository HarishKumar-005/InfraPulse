# InfraPulse — Final Engineering Cleanup Report (Tasks 1–3)

**Date:** 2026-12-27 (~17:31–17:43 IST)  
**Scope:** Minimal, safe engineering fixes for Tasks 1–3 only (no full Android QA cycle, no APK/AAB rebuilds, no Git operations, no `.env` disclosure, no Play Integrity changes).

---

## Executive Summary

All three remaining engineering cleanup tasks are **implemented, verified with focused automated tests, and green across `pytest`, `ruff`, `mypy`, `tsc`, `eslint`, and `vitest`**.

---

## Task 1 — Backend Test Database Isolation & Scoped Assertions

### Root Cause
- Inspection confirmed `backend/tests/conftest.py` **already** routes backend tests to the isolated disposable `infrapulse_test` database (never the `infrapulse` dev database).
- The leftover rows observed earlier (`evidence: 9`, `evidence_geofence_checks: 9`, `ai_findings: 3`, `human_decisions: 2`, `projects: 1`, `users: 6`) live in **`infrapulse_test`**, not `infrapulse`. No rows were deleted.
- Three concrete hardening gaps remained:
  1. `conftest.py` did not explicitly assert `make_url(resolve_database_url()).database` matches `TEST_DB_NAME` (and differs from `POSTGRES_DB` / `infrapulse`) at startup.
  2. Individual `db_connection` fixtures in `test_evidence_location.py`, `test_evidence_storage_and_checklist.py`, and `test_geofence_verification.py` did not verify `current_database()` before executing fixture writes.
  3. `test_geofence_verification.py:1088` still contained an unscoped `select(func.count(EvidenceGeofenceCheck.id)) >= 2` assertion. (Previously scoped `test_evidence_location.py`, `test_evidence_storage_and_checklist.py`, and `resolve_s3_connection_params(day14_settings)` remain intact.)

### Exact Fixes
- `backend/tests/db_cleanup.py` — Added `assert_current_connection_is_test_db(conn)`.
- `backend/tests/conftest.py` — Added startup fail-closed assertion checking `make_url(resolve_database_url()).database` equals `test_db` and differs from `dev_db` / `"infrapulse"`.
- `backend/tests/test_evidence_location.py`, `backend/tests/test_evidence_storage_and_checklist.py`, `backend/tests/test_geofence_verification.py` — Added `assert_current_connection_is_test_db(conn)` immediately inside `tx = conn.begin()` before yielding `conn`.
- `backend/tests/test_geofence_verification.py:1088` — Scoped count assertion to `EvidenceGeofenceCheck.evidence_id.in_((ev_invalid.id, ev_valid_loc.id))` asserting `== 2`.
- `backend/tests/test_db_isolation_guard.py` *(new)* — Focused regression tests covering `resolve_test_db_name()` rejection of dev/non-`_test` targets, `assert_isolated_test_database()` fail-closed behavior, active pytest DB target + transaction rollback cleanliness, and `resolve_s3_connection_params()` host fallback.

### Database Safety Verification
- Verified `RUNTIME_CURRENT_DB: infrapulse_test`, `DEV_DB_NAME: infrapulse`, `TEST_DB_NAME: infrapulse_test`.
- Verified transaction rollback leaves `public.projects` count unchanged.
- Zero existing rows deleted; zero dev/prod migrations executed; zero credentials printed.
- *(Note: `test_demo_seed.py` retains whole-table counts because it expects a clean rolled-back empty DB; out of scope for these three focused suites.)*

---

## Task 2 — Safe Unknown HTTP Error Handling (`OnSiteCapture`)

### Root Cause
- The fallback branch `if (err.status >= 400 && err.status < 500)` in `captureErrorClassification.ts` treated **unknown `400`, unknown `409`, and unexpected `4xx` codes** as `CONFIRMED_REJECTED` (`terminal: true`), which hid the draft preview and disabled `Submit evidence`.
- Confirmed backend capture error codes live across `capture_service.py`, `capture_upload.py`, and `capture_checks.py`.

### Exact Fixes
- `frontend/src/features/coordination/captureErrorClassification.ts`:
  - Added `'UNKNOWN_OUTCOME'` to `CaptureFailureKind` and `requiresReceiptCheck: boolean` to `ClassifiedCaptureFailure`.
  - Preserved all explicit recoverable mappings: `TRANSPORT` (`status === 0` / `NETWORK_ERROR`), `TIMEOUT` (`408`), `AUTH` (`401`), `FORBIDDEN` (`403` / `CAPTURE_ACCESS_CHANGED`), `RETRYABLE_SERVER` (`CAPTURE_BUSY`, `429`, `5xx` incl. `INTEGRITY_UNAVAILABLE`).
  - Explicitly mapped proven backend terminal codes (`CAPTURE_EXPIRED` / `410`, `CAPTURE_CANCELLED`, `CAPTURE_REPLAY`, `CAPTURE_NOT_FOUND` / `404`, `413`, `422`, `CAPTURE_IMAGE_MISMATCH`, `CAPTURE_ZONE_CHANGED`, `CAPTURE_BINDING_MISMATCH`, `CAPTURE_POLICY_CHANGED`, `CAPTURE_CLOCK`, `CAPTURE_TIMING_INVALID`, `CAPTURE_CHANNEL_INVALID`, `CAPTURE_TOO_LARGE`, `INVALID_CAPTURE_ENVELOPE`, `CAPTURE_DISABLED`, `CAPTURE_UNAVAILABLE`).
  - Changed unknown `400`, unknown `409`, and unexpected `4xx` responses to **`UNKNOWN_OUTCOME`** (`terminal: false`, `requiresReceiptCheck: true`, `"Unverified draft · Outcome unknown"`).
- `frontend/src/features/coordination/OnSiteCapture.tsx`:
  - Added `needsReceiptCheck` state: for `UNKNOWN_OUTCOME` (and `CAPTURE_REPLAY` with `requiresReceiptCheck: true`), preserves the encrypted draft, keeps the preview visible, never calls `discard()`, and disables `Submit evidence` until `Check receipt` reconciles the server state (`setNeedsReceiptCheck(false)` when session is confirmed open).
  - Kept existing Journey 09 `TRANSPORT` (`status === 0`) behavior intact.
- `frontend/src/features/coordination/OnSiteCapture.test.tsx`:
  - Added regression test covering unknown `400`, unknown `409`, unexpected `418`/`423`, malformed non-`ApiError`, proven terminal `CAPTURE_*` codes, and full UI receipt-reconciliation flow after an unknown `409`.

---

## Task 3 — Rework Reason Visibility After Field Engineer Re-login

### Root Cause
1. **Multi-cycle ordering bug in `EvidenceChecklistPanel.tsx`:** Backend `HumanDecisionRepository.list_for_work_package` returns decisions **newest-first** (`decided_at DESC, id DESC`), but `EvidenceChecklistPanel.tsx` called `[...(decisionData.decisions ?? [])].reverse().find(...)`, which returned the **oldest** `REWORK_REQUIRED` decision during multi-cycle resubmission fallback.
2. **Silent loading/error gaps in `FieldEngineerWorkspace.tsx` and `WorkPackageWorkspacePage.tsx`:** Pending and failed `getInspectionDecisions` queries silently fell back to generic text (or nothing) with no loading cue, error alert, or `Retry reason` button, and `FieldEngineerWorkspace` `Refresh` did not refetch `reworkDecisionQueries`.
3. **Verified already sound:** Backend `GET /projects/{project_id}/work-packages/{work_package_id}/inspection-decisions` enforces `Permission.WORK_PACKAGE_READ` + `enforce_contractor_scope(..., require_engineer_assignment=True)`; `AuthContext.tsx` calls `queryClient.removeQueries()` / `queryClient.clear()` on auth transitions.

### Exact Fixes
- `frontend/src/features/coordination/EvidenceChecklistPanel.tsx` — Sorted `decisions` explicitly descending by `decided_at` before selecting matching `supersedes_submission_id` or latest `REWORK_REQUIRED`.
- `frontend/src/features/dashboard/FieldEngineerWorkspace.tsx` — Added newest-first `decisions` fallback when `latest_decision` is absent, explicit loading (`"Loading latest inspector correction reason..."`), explicit error + **`Retry reason`** button, decision timestamp alongside inspector name, and wired `onRefresh` to refetch `reworkDecisionQueries`.
- `frontend/src/features/coordination/WorkPackageWorkspacePage.tsx` — Added newest-first fallback, loading state, error + **`Retry reason`** button, inspector name, and `Comments`/`Remarks` display on the non-evidence tab rework banner.
- `frontend/src/features/dashboard/ReworkReasonPersistence.test.tsx` *(new)* — Tests fresh `QueryClient` (simulating re-login/cache clear) loading persisted rework reason, error + `Retry reason` recovery, and multi-cycle newest-first selection in both `FieldEngineerWorkspace` and `EvidenceChecklistPanel`.

---

## Focused Test & Quality-Gate Results

| Check | Exit | Result |
| --- | --- | --- |
| `backend\.venv\Scripts\python.exe -m pytest backend/tests/test_db_isolation_guard.py backend/tests/test_evidence_location.py backend/tests/test_evidence_storage_and_checklist.py backend/tests/test_geofence_verification.py backend/tests/test_human_inspection_decisions.py -q` | `0` | **PASS — 39 passed in 86.14s** |
| `backend\.venv\Scripts\python.exe -m ruff check backend` | `0` | **PASS — All checks passed!** |
| `backend\.venv\Scripts\python.exe -m mypy backend/app` | `0` | **PASS — Success: no issues found in 175 source files** |
| `frontend: npm run lint` | `0` | **PASS (0 errors, 0 warnings)** |
| `frontend: npx vitest run src/features/coordination/OnSiteCapture.test.tsx src/features/dashboard/ReworkReasonPersistence.test.tsx src/features/dashboard/RoleAwareWorkspaces.test.tsx` | `0` | **PASS — 3/3 files, 19/19 tests** |
| `frontend: npm run typecheck` (after final `isTruncated: false` test fix) | `0` | **PASS** |
| `frontend: npx vitest run src/features/dashboard/ReworkReasonPersistence.test.tsx` (after final edit) | `0` | **PASS — 1/1 file, 2/2 tests** |

*(Note: Full suite `vitest`, APK/AAB rebuilds, and all 9 Android Journeys were intentionally NOT re-run per cleanup scope.)*

---

## Exact Files Modified / Added

- `backend/tests/db_cleanup.py`
- `backend/tests/conftest.py`
- `backend/tests/test_evidence_location.py`
- `backend/tests/test_evidence_storage_and_checklist.py`
- `backend/tests/test_geofence_verification.py`
- `backend/tests/test_db_isolation_guard.py` *(new)*
- `frontend/src/features/coordination/captureErrorClassification.ts`
- `frontend/src/features/coordination/OnSiteCapture.tsx`
- `frontend/src/features/coordination/OnSiteCapture.test.tsx`
- `frontend/src/features/coordination/EvidenceChecklistPanel.tsx`
- `frontend/src/features/dashboard/FieldEngineerWorkspace.tsx`
- `frontend/src/features/coordination/WorkPackageWorkspacePage.tsx`
- `frontend/src/features/dashboard/ReworkReasonPersistence.test.tsx` *(new)*
- `docs/android-capacitor/FINAL-ENGINEERING-CLEANUP-REPORT.md` *(this report)*

---

## Remaining Limitations

- Live staging HTTPS smoke test (`com.infrapulse.field`), signed release APK/AAB runtime testing, and Google Play Integrity remain external dependencies outside this cleanup task.
- `test_demo_seed.py` still asserts whole-table counts expecting an empty rolled-back DB; left unchanged as it is outside the three targeted areas.
- Other existing backend test files outside the three touched evidence/geofence suites do not yet call `assert_current_connection_is_test_db(conn)` individually, though all run under the fail-closed `conftest.py` startup guard.
