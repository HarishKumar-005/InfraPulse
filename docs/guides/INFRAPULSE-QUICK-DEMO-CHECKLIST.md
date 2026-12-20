# InfraPulse — Quick Demo Checklist (Virtusa Presentation Card)

> Keep this page open while presenting! For full click-by-click instructions and screenshots, see [`INFRAPULSE-COMPLETE-USER-GUIDE-AND-DEMO-MANUAL.md`](./INFRAPULSE-COMPLETE-USER-GUIDE-AND-DEMO-MANUAL.md).

---

## 1. Pre-Demo Checks (5 Minutes Before You Present)

- [ ] `docker compose ps` → all 4 containers **`Up`** (`db`, `seaweedfs`, `backend` healthy).
- [ ] `Invoke-RestMethod http://localhost:8000/api/v1/health` → `"status": "ok"`.
- [ ] Open `http://localhost:5173/login` at `1440×900` (100% zoom).
- [ ] Confirm active AI mode (`AI_INSPECTION_ENABLED` in local `.env` — **repo default is `false`**; only claim live AI screening when enabled and verified!).
- [ ] Synthetic images ready (`AI-01-9-Synthetic-Evaluation-Dataset/02_Excavation_Safety/`):
  - `06_trench_protected.png` (markout & depth)
  - `07_trench_missing_protection.png` (Submission #1 — deliberate defect)
  - `08_trench_barricades.png` (Submission #2 — corrected protection)
- [ ] Pick today's reusable dates:
  - **`Demo Day + 1`** = tomorrow (IST)
  - **`Demo Day + 2`** = day after tomorrow (IST)
- [ ] Unique project suffix ready: `OMR Guide Demo (<SUFFIX>)` (do **not** use an old archived project!).
- [ ] Backup screenshots ready in [`docs/guides/assets/`](./assets/) in case internet or AI quota fails.

---

## 2. Five-Role Quick Switch Card

*(Safest during a live demo: click **`Sign out`** top-right → **`Sign in`** as the next role.)*

| Role | Confirm You're on the Right User | Main Job in Demo |
|---|---|---|
| **Platform Administrator** | Lands on `/platform-admin` (`Platform Administration`) | Create project + assign initial Project Admin |
| **Project Administrator** | Badge `Project Administrator` on project header | Contractors → Members → Rules → Checklists → Zones → Dependencies → Archive check |
| **Contractor Supervisor** | Landing heading: **`Schedule & Requests`** | Request work, trigger conflict, recover with **`Reserve Slot`** |
| **Field Engineer** | Landing heading: **`My Tasks`** | `Start Work` → `Mark Work Completed` → upload 3 photos → `Submit` → Rework |
| **Quality Inspector** | Landing heading: **`Pending Inspections`** | Review photos + advisory AI → `Request corrections` → `Accept completed work` |

*(Passwords come strictly from your local `.env` / CLI — never paste passwords into slides or notes.)*

---

## 3. Express 10-Minute Critical Path *(Pre-Configured Project)*

Use a project where Stages 1–7 are already set up (`Cauvery Utility Works`, 4 members, 6 compatibility rules, active zone `Sector A — OMR Corridor`).

- [ ] **1. Contractor Supervisor (`Work & Schedule`):** Create `WP-GUIDE-CUT-001` (`Road Cutting`, `Demo Day + 1 09:00–13:00 IST`) → `Check availability` (Clear) → `Create work package`.
- [ ] **2. Conflict Recovery (`+ Request Work` → `Reserve Slot`):** Create `WP-GUIDE-RESTORE-002` (`Road Restoration`, overlapping `Demo Day + 1 10:00–14:00 IST`) → show **3-part conflict** → submit (stays `Requested`) → click **`Reserve Slot`** on existing row → book `Demo Day + 2 09:00–13:00 IST` (zero duplicate!).
- [ ] **3. Project Admin (`WP-2 → Planning`):** `Add prerequisite` → select `WP-GUIDE-CUT-001` (keep **Mandatory acceptance gate** checked) → WP-2 flips to **`Blocked`**.
- [ ] **4. Field Engineer (`My Tasks → WP-1`):** `Start Work` → `Open` → `Mark Work Completed` → **`Evidence`** tab → upload 3 synthetic photos → **`Submit for Inspection`** (locks `Submission #1`).
- [ ] **5. Quality Inspector (`Pending Inspections → WP-1`):** Show **AI Visual Screening** (`AI ADVISORY — NON-BINDING`!) → select **`Accept completed work`** → **`Record inspection decision`** → **`Confirm Decision`**.
- [ ] **6. Payoff (`WP-2 → Planning` & `Overview`):** Show WP-2 automatically unlocked to **`Ready to start`**, `Accepted work packages: 1 / 2 (50%)`, and click **`Archive project`** → show **`Archival blockers currently active`** → click **`Cancel`**.

---

## 4. Expanded 15–20 Minute Demo *(Adds Role Separation + Full Rework Loop)*

Add these three high-impact moments to the 10-minute path:

- [ ] **Add Stage 1 (Platform Admin):** Click **`+ Create Project`**, leave **`Also assign me as the initial Project Administrator`** unchecked, assign your PA user, show Platform Admin has **no workspace link** (clean governance separation!).
- [ ] **Add Stage 5 & 7 Tour (Project Admin):** Briefly show **`Activity Rules`** (`3 Allowed`, `3 Not permitted`, `0 Not configured` — fail-closed default) and **`Zone Registry & Map`** (`Active` immutable PostGIS polygon + mention `Static Zones`).
- [ ] **Add Stage 16 (Rework Cycle):**
  1. On **WP-1 Submission #1**, upload `07_trench_missing_protection.png` for Item 2 (`Active Excavation & Shoring Safety`).
  2. As **QI**, show live/advisory AI issues flagged, select **`Request corrections`**, enter reason, confirm.
  3. As **FE**, open `My Tasks` (show feedback inline!), click **`Review Corrections`** → **`Reopen for Rework`** → check acknowledgment box → **`Confirm & Create New Submission`** (`Submission #2`; `#1` becomes **`Superseded`**).
  4. Upload `08_trench_barricades.png` for Item 2 + markout/depth photos → **`Submit for Inspection`**.
  5. As **QI**, show **`SUBMISSION HISTORY:`** (`#1 Superseded`, `#2 Submitted`) → **`Accept completed work`** → show automatic WP-2 unlock!

---

## 5. Five Golden Talking Points for Evaluators

1. **Role Separation:** *"Platform Admins provision projects; Project Admins configure them; Contractors request slots; Field Engineers upload proof; only an independent Quality Inspector can accept work."*
2. **3D Fail-Closed Conflict Engine:** *"Overlap = PostGIS spatial intersection + UTC time overlap + `INCOMPATIBLE` activity rule. Any unconfigured rule fails closed."*
3. **No Duplicate Recovery:** *"Failed bookings stay in `Requested` state and recover on the exact same work-package ID via `Reserve Slot`."*
4. **Private Evidence & Tamper Traceability:** *"Photos stay in private SeaweedFS with EXIF stripped and SHA-256 hashes. Rework never erases history — old submissions stay permanently `Superseded`."*
5. **Advisory AI Only:** *"AI findings are strictly non-binding and never approve or reject work. Confidence scores are uncalibrated provider probabilities, not engineering accuracy."*

---

## 6. Emergency Quick Fixes (Mid-Demo)

| Issue | Fast Recovery |
|---|---|
| `Submit for Inspection` disabled | Ensure **all 3** mandatory photo items show `Uploaded` (`3/3 complete`). |
| `Record inspection decision` disabled | Select **`Accept completed work`** or **`Request corrections`** first (never preselected). |
| Cannot start `WP-2` | Expected while `WP-1` isn't **`Accepted`** yet! Accept `WP-1` first. |
| AI screening stuck on `Screening in progress` | Wait 10–15 s; or click **`Run AI Screening`** as QI/PA — **or** proceed directly to human review! |
| External AI quota/network drops | Open [`docs/guides/assets/14-ai-screening.png`](./assets/14-ai-screening.png) as verified backup evidence. |
| Accidentally created a project with duplicate name | Append a fresh `<SUFFIX>` (e.g., `V2`, `B`) and continue. |
| Remember to NOT touch `docker compose down -v` | Use plain `docker compose down` only after the presentation. |
