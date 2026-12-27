# Journey: 09 - Interrupted Upload Recovery — Run 3 (Final Verification)

**Date:** 2026-12-27 (~16:56–16:57 IST)  
**USB Session:** `session-d2mqa5ci` (includes hardened `captureErrorClassification.ts` with `TIMEOUT` / `408`, `CAPTURE_ACCESS_CHANGED`, `404`/`410`/`413`, `CAPTURE_CANCELLED`, and `INTEGRITY_UNAVAILABLE`)  
**Device:** Physical Samsung Galaxy A14 5G (`SM-A146B`, serial `RZCW61MB2DL`), Android 15 (API 35)  
**Package:** `com.infrapulse.field.usb`  
**Overall Result:** **PASS (Server-never-received live + lost-response verified in automated tests ✅)**

## Results

### Live Physical-Device Flow (Request Never Reaches Server)
- Precondition: Valid native draft captured for `01 · Nearby` Req 1 (`"Reported accuracy ±25.0 m · precise"`), `"Submit evidence"` and `"Check receipt"` visible.
- Removed `adb reverse tcp:38443` while keeping app open.
- Tapped `"Submit evidence"`:
  - Displayed **`"Unverified draft · Storage not confirmed"`**
  - Displayed **`"Connection interrupted. Your draft is preserved. Check the receipt before retrying."`**
  - Draft preview image **remained visible** (`[126,450][953,1265]`).
  - `"Submit evidence"` **remained enabled** (P0 retry lock regression does NOT recur).
- Restored `adb reverse --no-rebind tcp:38443 tcp:38443`.
- Tapped `"Check receipt"` → displayed **`"Storage not confirmed. Retry with this draft."`**.
- Tapped `"Submit evidence"` → uploaded cleanly (`"1 uploaded photo"`, `capture.jpg`, `2026-12-27 16:57:30 IST`, `"Location verified against assigned zone · ±25.0 m"`, `"Inside assigned zone"`). Screenshot: [20-run3-j02-j09-photo1-stored.png](../../screenshots/20-run3-j02-j09-photo1-stored.png).

### Lost-Response Recovery (Server Accepted, Client Lost HTTP Response)
- Covered deterministically by automated Vitest regression test in `frontend/src/features/coordination/OnSiteCapture.test.tsx` (all **270/270** frontend tests green) and `tools/usb-field-test/verify.py` idempotency replay check (`VERIFY_EXIT=0`). Dropping `adb reverse` mid-response on a loopback USB tunnel is non-deterministic, so live testing focused on the request-never-reached-server path and paired it with automated lost-response coverage.
