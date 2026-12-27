# Journey: 09 - Interrupted Upload Recovery

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Session:** `session-kjqwnfsq` (`com.infrapulse.field.usb`, Play Integrity disabled)
- **Result:** **FAIL — CRITICAL REAL-DEVICE BUG REPRODUCED**

## Results

### Action: Capture native draft and drop USB tunnel (`adb reverse --remove tcp:38443`). ✅
- **Comment:** Draft captured (`Reported accuracy ±26.7 m · precise`, `"Local draft · Pending verification"`). Tunnel removed (`tcp:38443` absent from `adb reverse --list`).

### Action: Tap "Submit evidence" while offline. ❌
- **Comment:** Expected `"Unverified draft · Storage not confirmed"` and `"Connection interrupted. Check the receipt before retrying."` with retry enabled after reconnect. **Actual:** Displayed **`"Rejected"`** and **`"Unable to reach the InfraPulse API server."`**, hid the review photo preview, and set **`Submit evidence` to `disabled: true`**.

### Action: Restore tunnel (`adb reverse --no-rebind tcp:38443 tcp:38443`) and tap "Check receipt". ❌
- **Screenshot:** [03-offline-retry-locked-bug.png](../../screenshots/03-offline-retry-locked-bug.png)
- **Comment:** Server confirmed session open and app displayed **`"Storage not confirmed. Retry with this draft."`**, **but `Submit evidence` remained permanently `disabled: true`**, forcing the engineer to discard the valid encrypted draft and recapture.

## Root Cause (Code Verified)
In `frontend/src/features/coordination/OnSiteCapture.tsx` line 153:
```ts
const rejected = err instanceof ApiError && err.status < 500 && err.code !== 'CAPTURE_BUSY'
setStatus(rejected ? 'Rejected' : 'Unverified draft · Storage not confirmed')
setError(explanation(err))
if (rejected) setExpired(true)
```
Network failures throw `ApiError` with **`status === 0`**, which satisfies `err.status < 500`! Thus an offline/dropped connection is wrongly marked `Rejected` + `setExpired(true)`, and `Check receipt` does not call `setExpired(false)` when the server confirms the session is still open.
