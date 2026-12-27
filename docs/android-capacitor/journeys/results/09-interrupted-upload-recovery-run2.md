# Journey: 09 - Interrupted Upload Recovery — Run 2 (Post-Fix)

- **Device:** Samsung `SM-A146B` (`RZCW61MB2DL`), Android 15 (API 35)
- **Session:** `session-pxelysb2` (`com.infrapulse.field.usb`, Play Integrity disabled)
- **Result:** **PASS (P0 CRITICAL BUG FIXED & VERIFIED LIVE)**

## Results (Run 2)
- Captured valid native CameraX draft (`3/3` ready at poll 5).
- Dropped USB tunnel (`adb reverse --remove tcp:38443`) and tapped `Submit evidence`.
- **FIXED:** App displayed **`"Unverified draft · Storage not confirmed"`** and **`"Connection interrupted. Your draft is preserved. Check the receipt before retrying."`**. Draft preview remained visible and **`Submit evidence` stayed enabled (`disabled=False`)**.
- Restored tunnel (`adb reverse --no-rebind tcp:38443 tcp:38443`) and tapped `Check receipt`.
- **FIXED:** App displayed **`"Storage not confirmed. Retry with this draft."`** and **`Submit evidence` remained enabled (`disabled=False`)**.
- Retried `Submit evidence` with the **same preserved encrypted draft** → uploaded cleanly (`capture.jpg`, `1 uploaded photo`, `Uploaded 2026-12-27 16:08:04 IST`, `Android native · native review required`).
- Evidence card screenshot (no personal photo): [15-run2-evidence-card-fixed.png](../../screenshots/15-run2-evidence-card-fixed.png). *(Offline draft screenshot containing a room photo was kept in the scratch directory only.)*
- Historical Run 1 failure preserved at [09-interrupted-upload-recovery-result.md](09-interrupted-upload-recovery-result.md).
