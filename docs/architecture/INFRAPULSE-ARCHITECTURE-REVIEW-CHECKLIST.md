# InfraPulse — Architecture Document Author-Review Checklist

> **Companion to:** [`INFRAPULSE-ARCHITECTURE-DOCUMENT.md`](./INFRAPULSE-ARCHITECTURE-DOCUMENT.md) (`InfraPulse-System-AD-1.0`, Draft)  
> **Template:** Virtusa Architecture Document Template (`TMP-AD-AD-5-002`)  
> **Purpose:** Capture every unconfirmed metadata field, unverified claim, legal/licensing review item, POC limitation, and mentor sign-off gate before formal Virtusa submission.

---

## 1. Unconfirmed Metadata (Must Fill Before Formal Submission)

- [ ] **Client / Sponsor Name:** Currently marked `[To be confirmed]` on the Cover Page and Document Approval table.
- [ ] **Author / Lead Architect Attribution:** Confirm whether to list individual author names or team attribution (`Team Tech Igniters — Harish Kumar S P, Akshaya S, Pooja S, Haresh S`).
- [ ] **Document Approval Sign-Offs:** Faculty mentor and Virtusa mentor names, titles, signatures, and dates remain *Pending*.
- [ ] **Official Document ID / Version Scheme:** Confirm `InfraPulse-System-AD-1.0` matches submission portal naming rules; change status from `Draft` to `Submitted` only after review.
- [ ] **Confidentiality Notice:** Confirm whether the Virtusa client-confidentiality footer from `TMP-AD-AD-5-002` should be retained verbatim in the final submitted copy (`.doc`/`.pdf`).

---

## 2. Unverified Architecture Claims & Missing Evidence

- [ ] **Production Load & Capacity Benchmarks:** Zero Locust/k6/JMeter load tests, concurrent-user limits, or P95 API latency figures exist in the repository (`Appendix 2`). Do not add numeric SLAs until measured.
- [ ] **Production HA / DR Infrastructure:** No Kubernetes, multi-AZ PostgreSQL, distributed SeaweedFS cluster, automated backup/restore scripts, TLS reverse proxy deployment configs, or WAF exist in the repo.
- [ ] **Centralized Monitoring & Alerting:** No log aggregation (ELK/Loki/CloudWatch), Prometheus metrics endpoint, OpenTelemetry exporter collector, or SIEM integration is implemented.
- [ ] **Cloudflare Clef-flash Live Execution:** Demonstrated in prior AI-01 phases and mocked in AI-02 integration tests; **not** re-run live against Cloudflare APIs during the latest operator-manual walkthrough (which ran live Google Gemini Decision 2).
- [ ] **Static Zones Live Browser Walkthrough:** `StaticZoneFormPanel`, `ProjectZoneModeControl`, and `trg_static_zones_immutable_boundary` are code- and DB-verified; a dedicated live UI toggle walkthrough in Dynamic→Static→Dynamic mode can be added if evaluators ask.
- [ ] **End-to-End Archival Transition (`100% → Archived`):** Guard rejection (`409 PROJECT_HAS_ACTIVE_WORK`) was verified live; full happy-path archive after completing all packages was not run on `OMR Guide Demo`.
- [ ] **Orphan Object Reconciliation Job:** Compensating `DeleteObject` runs on failed uploads, but a scheduled orphan-reconciliation script/cron is not implemented or verified.
- [ ] **Local ONNX Pothole Detector (`backend/app/vision/`):** Package directory contains only `__init__.py` (`VISION_ENABLED=false`). Decide whether to remove stale references from `README.md` / `docs/ARCHITECTURE.md`.
- [ ] **Stale Code Comment Cleanup:** `backend/app/models/__init__.py` line 1 says `"all 17 core tables"` whereas **25 live SQLAlchemy ORM tables** exist. (Not modified during this docs-only task.)

---

## 3. Open Technical & Configuration Decisions

- [ ] **Align Image Upload Dimension Fallbacks:** `.env.example` specifies `MAX_IMAGE_WIDTH=12000`, `MAX_IMAGE_HEIGHT=12000`, `MAX_IMAGE_PIXELS=40000000`, while `docker-compose.yml` defaults if unset are `4096 / 4096 / 16777216`.
- [ ] **Production AI Provider & Data-Retention Policy:** Choose between Google Gemini Decision 2 and Cloudflare Workers AI on a paid/enterprise tier with explicit data-processing terms before permitting real site photographs (never free-tier with worker faces/plates).
- [ ] **Durable Background Queue (Post-POC):** Decide whether moving off in-process `FastAPI BackgroundTasks` to a durable queue (or adding a stale-`PENDING` sweeper) is required for production.
- [ ] **Distributed Rate Limiting (Post-POC):** Replace in-memory `SlidingWindowRateLimiter` with Redis or API gateway limits if scaling beyond 1 backend replica.
- [ ] **Identity & Recovery Roadmap:** Decide whether self-service password reset, MFA, or enterprise SSO/OIDC are in scope for post-POC phases.
- [ ] **Minor Residual UX Token Cleanup:** Four UI banners still expose raw backend tokens/UUIDs (`UNDER_INSPECTION`, `REWORK_REQUIRED`, `ACCEPTED`, raw UUIDs in reopen/dependency-unlock banners).
- [ ] **Mobile Multi-Cycle Rework Fold (`390×844`):** Decide whether to collapse previous rework feedback banners by default on phones so the upload button sits above the fold.

---

## 4. Legal, Licensing & External Service Confirmations

- [ ] **`react-leaflet@5.0.0` (`Hippocratic-2.1`):** Non-OSI ethical-use license — obtain explicit legal/compliance clearance (or evaluate an MIT/BSD wrapper alternative) before commercial distribution.
- [ ] **`psycopg@3.3.9` (`LGPL-3.0-only`):** Confirm dynamic-linking compliance for container/binary distribution.
- [ ] **PostGIS `3.5` (`GPL-2.0`) & Upstream Base Image Licenses:** Confirm upstream PostgreSQL, PostGIS, SeaweedFS (`Apache-2.0`), and Nginx (`BSD-2-Clause`) licenses match organizational compliance rules.
- [ ] **Google Gemini & Cloudflare Workers AI Terms of Service:** Obtain privacy/legal approval for external image transmission, retention, and regional residency.
- [ ] **CARTO Positron Basemap Free Tier:** Verify attribution requirements and commercial usage limits for production traffic.

---

## 5. Questions to Confirm With Faculty Mentor / Virtusa Mentor

1. Should the final submission remain in Markdown or be exported into the `.doc`/`.pdf` Virtusa Template (`TMP-AD-AD-5-002`) with formal cover branding?
2. Should `docs/architecture/assets/*.svg` be embedded inline as vector graphics when exporting to PDF/Word?
3. Are the **local Docker Compose POC** scope boundaries acceptable as the target deployment view, or should a separate conceptual *Target Production Reference Architecture* diagram be added?
4. Do evaluators require a formal live demonstration of **both** Gemini Decision 2 and Cloudflare Clef-flash provider switching, or Gemini only?
5. Is the team required to obtain formal legal disposition on `react-leaflet` (`Hippocratic-2.1`) before final submission?

---

## 6. Final Submission Readiness Checks

- [x] Every required Virtusa Template `TMP-AD-AD-5-002` chapter (`1`–`7`) and subsection (`1.1`–`1.4`, `2.1`–`2.10`, `3.1`–`3.3`, `4.1`–`4.6`, `5.1`–`5.7`) is populated with project-specific verified content.
- [x] All five appendices (`Appendix 1`–`Appendix 5`) are present and grounded in real repository evidence.
- [x] All 10 architecture diagrams exported to `docs/architecture/assets/*.svg` and linked accurately inside the Markdown report.
- [x] Exact package versions and license identifiers extracted directly from `frontend/package-lock.json` and `backend/.venv`.
- [x] Database tables (`25`), GiST indexes (`4`), triggers (`3`), CHECK constraints (`65`), advisory lock namespaces (`9`), routers (`16`), services (`23`), repositories (`19`), and migrations (`18`, head `4434a4cb32d8`) verified directly against live PostgreSQL and source files.
- [x] Zero secrets, API keys, passwords, JWTs, or private evidence URLs appear in any generated file.
- [x] Zero application source code, tests, migrations, or config files were modified.
- [ ] All `[To be confirmed]` metadata items in Section 1 resolved by the team prior to formal submission.
- [ ] Markdown visual preview & PDF/Word conversion checked (if required by Virtusa portal).
