# InfraPulse — Production Android Release Report (`com.infrapulse.field`)

**Date:** 28 December 2026  
**Package Under Release:** `com.infrapulse.field` (regular production field app)  
**Isolated Test Package (DO NOT SHIP):** `com.infrapulse.field.usb`  
**Status:** **NOT RELEASE-READY — BLOCKED ON EXTERNAL HTTPS API HOST & RELEASE SIGNING KEY**

---

## 1. Current Verified State

| Check | Result | Evidence |
|---|---|---|
| Package separation on connected device (`RZCW61MB2DL`) | **PASS** | `adb shell pm list packages infrapulse` shows both `com.infrapulse.field.usb` and `com.infrapulse.field` distinctly installed |
| `frontend/scripts/android-config.test.cjs` | **PASS** | `4/4` tests passed (`https:` + `/api/v1` enforcement, rejects numeric/local/placeholder hosts, `field.<api-host>` origin) |
| Capacitor config (`frontend/capacitor.config.ts` & synced JSON) | **VERIFIED** | `appId: "com.infrapulse.field"`, `webDir: "dist-android"`, `androidScheme: "https"`, `cleartext: false`, `allowMixedContent: false`, `webContentsDebuggingEnabled: false`, `loggingBehavior: "none"` |
| Current synced API hostname | **PLACEHOLDER** | `frontend/android/app/src/main/assets/capacitor.config.json` currently has `hostname: "field.api.infrapulse.invalid"` — must be rebuilt once the real public HTTPS API URL exists |
| Secret & local-endpoint scan (`86` files under `frontend/android/app/src/main/assets` & `frontend/dist-android`) | **PASS (0 real leaks)** | Zero matches for `neon.tech`, `DATABASE_URL`, `AWS_SECRET`, `AWS_ACCESS_KEY`, `nak_live_`, `nsk_live_`, `nt_live_`, `JWT_SECRET`, `localhost:8000/5432/8333`, or `seaweedfs`. Only benign JS logic literals for `127.0.0.1` (`hostname !== '127.0.0.1'` localhost override guard and `isSecureContext` helper) |
| Keystore `.gitignore` hardening | **DONE** | Uncommented `*.jks` and `*.keystore` in `frontend/android/.gitignore`; added to root `.gitignore` and `.dockerignore` |
| Physical-device live acceptance against hosted Neon backend | **NOT RUN (blocked)** | Cannot execute until public HTTPS FastAPI (`https://<api-host>/api/v1`) is live and signed APK is built |

## 2. Exact Release Build Commands (Once External HTTPS API Host Is Live)

```powershell
Set-Location frontend
$env:FIELD_API_URL = "https://<api-host>/api/v1"
npm run android:sync
```

For signed pilot/release AAB/APK (keeping signing keystore strictly outside the repository):

```powershell
$env:FIELD_API_URL            = "https://<api-host>/api/v1"
$env:INTEGRITY_PROJECT_NUMBER = "<google-cloud-project-number>"
$env:FIELD_VERSION_CODE       = "<unused-integer-version-code>"
$env:FIELD_PROJECT_ID         = "<production-project-uuid>"
npm run android:pilot
```

Confirm before distributing:
- `CORS_ORIGINS` and `FRONTEND_BASE_URL` on the FastAPI host include exact `https://field.<api-host>`.
- Rescan built assets/APK for zero DB/S3/Neon/JWT secrets and zero `.invalid` / `localhost` API URLs.

## 3. Physical-Device Acceptance Checklist (Run on `RZCW61MB2DL` After Deployment)

1. Install signed `com.infrapulse.field` APK (confirm PC can be powered off / USB disconnected).
2. Login & refresh-cookie session restoration (`SameSite=lax`, `Secure`, `https://field.<api-host>` ↔ `https://<api-host>`).
3. Project and work-package loading (role-scoped).
4. Map and Dynamic/Static Zone loading.
5. Reservations, conflicts, and dependency readiness.
6. Field Engineer CameraX capture + location metadata.
7. Evidence upload (`<= 10 MiB`, timeout `>= 90s`).
8. Evidence preview streamed through FastAPI (never direct S3).
9. Interrupted-network recovery & capture receipt reconciliation.
10. Encrypted draft recovery after app force-stop/restart.
11. Quality Inspector evidence retrieval.
12. Human `ACCEPTED` and `REWORK_REQUIRED` decisions.
13. Field Engineer rework reason visibility after logout/re-login.
14. Submission lineage (`SUPERSEDED` vs active) & immutable audit history.
15. Confirm `com.infrapulse.field.usb` remains isolated for local testing.
