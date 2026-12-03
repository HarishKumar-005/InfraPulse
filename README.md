# InfraPulse

**Smart work-zone coordination and evidence-based quality assurance for multi-vendor infrastructure projects.**

> **Project status:** Stage 2 — Solution Building / Proof of Concept (POC) in progress.  
> **Competition:** Virtusa Jatayu Season 6 — Use Case 2  
> **Team:** Tech Igniters

InfraPulse is a proposed platform for coordinating multi-vendor road and utility works. It brings work-zone reservations, task-dependency checks, photographic evidence, AI-assisted visual screening, and inspector-led work acceptance into one traceable workflow.

---

## Team Tech Igniters

| Team member | Name |
|---|---|
| 1 | Harish Kumar S P |
| 2 | Akshaya S |
| 3 | Pooja S |
| 4 | Haresh S |

---

## 1. Problem statement

Infrastructure projects can involve several contractors performing road cutting, underground cable or pipe installation, and road restoration within the same PIN-code area.

PIN-code-based allocation alone does not identify precise work zones or coordinate activity schedules and dependencies. This can lead to overlapping work, downstream activities starting before prerequisites are approved, and incomplete photographic evidence at inspection handovers. These issues can make work completion harder to verify and may delay work acceptance and milestone-payment approval.

## 2. Proposed solution

InfraPulse coordinates the work lifecycle from a contractor's work request through reservation checks, execution, evidence submission, and inspector-led acceptance.

The platform is intended to:

- define work zones using geographic boundaries;
- manage contractor work requests and proposed time windows;
- identify incompatible reservations that overlap spatially and temporally;
- enforce configured task prerequisites before dependent work or handovers proceed;
- link site photographs to the relevant work package;
- screen photographs for one selected visible road-restoration condition; and
- allow an authorised inspector to accept, reject, or request rework.

**AI is an inspection aid, not the acceptance authority.** The authorised inspector makes the final work-acceptance decision. Milestone approval eligibility is determined only after the applicable acceptance requirements are satisfied.

## 3. Proposed workflow

1. **Request Work** — Submit project details, work-zone boundaries, activity, contractor, and proposed time window.
2. **Check & Reserve** — Check spatial and time-window conflicts, then verify prerequisite activities before confirming the reservation.
3. **Execute Work** — Perform the assigned activity and upload the required photographs linked to the work package.
4. **Validate Evidence** — Check photo completeness, readability, and linkage. The vision-screening component checks the selected visible condition and flags potential defects for human review.
5. **Inspect & Accept** — An authorised inspector records acceptance, rejection, or a request for rework.

### Exception handling

| Exception | Expected handling |
|---|---|
| Zone conflict | Reject or reschedule the conflicting reservation, then repeat the reservation checks. |
| Missing or invalid evidence | Request corrected or additional photographs; resubmit and validate the evidence again. |
| Potential defect or failed inspection | Route the evidence for inspector review; carry out corrective work, resubmit evidence, and reinspect. |

---

## 4. Proposed system architecture

The architecture separates the user interface, workflow/business logic, structured spatial data, photographic object storage, and visual screening.

```mermaid
flowchart LR
    U[Users: Supervisors, Field Engineers, Inspectors, Administrators]
    FE[Frontend<br/>React + TypeScript + Vite]
    API[Backend and Workflow Services<br/>Python + FastAPI]
    DB[(PostgreSQL + PostGIS<br/>Projects, zones, reservations, dependencies, metadata)]
    STORE[(SeaweedFS<br/>S3-compatible photo storage)]
    VISION[Vision Screening<br/>OpenCV + selected vision model]
    REVIEW[Inspector review and decision<br/>through the application]

    U --> FE
    FE <-->|HTTPS / REST API| API
    API <-->|Spatial queries and structured records| DB
    API <-->|Store and retrieve photo files| STORE
    API -->|Screening request and image| VISION
    VISION -->|Screening findings| API
    API -->|Evidence and findings for review| FE
    FE -->|Inspector decision| API
```

### Component responsibilities

| Component | Proposed technology | Responsibility |
|---|---|---|
| Frontend | React, TypeScript, Vite | Work requests, scheduling views, photo uploads, and role-based interfaces. |
| Backend and workflow | Python, FastAPI | REST APIs, reservation rules, dependency enforcement, workflow state transitions, and audit records. |
| Spatial database | PostgreSQL, PostGIS | Store project and work-zone data, reservation records, task dependencies, and evidence metadata; support spatial queries. |
| Photo storage | SeaweedFS (S3-compatible) | Store the actual site-photo files separately from relational records. |
| Vision screening | OpenCV and a vision model to be selected | Check image usability and screen for one defined visible road-restoration condition. |
| Human review | Authorised inspector using the application | Review evidence and findings, then record acceptance, rejection, or reinspection. |

**Storage distinction:** SeaweedFS stores the image files. PostgreSQL stores structured records, work-package references, object keys, metadata, and workflow status. The proposed storage bucket must be private and accessed through appropriately restricted backend permissions.

---

## 5. Core business rules

### 5.1 Reservation conflict checks

A reservation should be flagged when all applicable conditions are met:

- the requested work-zone geometry intersects an existing reservation;
- the reservation time windows overlap; and
- the activities are incompatible under the configured work rules.

PostGIS supports the spatial comparison. The backend applies time-window and activity-compatibility rules. Reservation writes must also be handled safely when requests arrive concurrently, so two incompatible requests are not both accepted.

### 5.2 Task dependency checks

A dependent activity or handover must not proceed until its configured prerequisite activities and required inspections are completed and approved.

### 5.3 Evidence checks

Each required photograph should be associated with the correct work package. The POC should check required-photo completeness, file usability, and the relationship between the uploaded image and its work package before the evidence is sent for visual screening.

### 5.4 Human acceptance

The vision component returns findings for review. An authorised inspector records the final acceptance, rejection, or reinspection decision through the application. The backend records the decision and updates the workflow state.

---


## 6. Proof-of-concept scope

The initial POC will prioritise one end-to-end work-package journey rather than attempting to implement every possible infrastructure workflow.

| POC area | Intended demonstration |
|---|---|
| User and project setup | Create or select a project and represent the key user roles. |
| Work-zone management | Define and store geographic work-zone boundaries. |
| Reservation workflow | Submit a work request with contractor, activity, zone, and time window. |
| Conflict detection | Test spatial overlap, time-window overlap, and configured activity compatibility. |
| Dependency enforcement | Block a dependent step when its prerequisites are not approved. |
| Evidence management | Upload photographs and associate them with a work package. |
| Vision screening | Evaluate one selected visible condition using a suitable model. |
| Inspector workflow | Review evidence and record accept, reject, or reinspection. |

The specific vision model and target defect are to be finalised after reviewing model suitability and available labelled data. No model accuracy or operational improvement is claimed at this stage.

---

## 7. Success measures and validation plan

The following are proposed evaluation measures. They are not achieved results.

| Measure | Definition / evaluation method |
|---|---|
| Conflict detection recall | Known conflicts correctly detected divided by all known conflicts in a labelled test set. Also record conflicting reservations incorrectly accepted. |
| Evidence completeness | First submissions containing all required evidence divided by all first submissions. |
| AI screening quality | Precision and recall measured against a labelled image test set for the selected visible condition. |
| Operational impact | Compare median request-to-inspector-decision time and rework rate against the existing-process baseline. |
| Dependency compliance | Count invalid handovers allowed while required prerequisites remain unmet in the defined rule-test suite. |

### Validation approach

1. **Scenario testing:** Test overlapping and non-overlapping zones, time-window conflicts, unmet prerequisites, missing or duplicate photographs, and failed inspections.
2. **Baseline comparison:** Run comparable scenarios through the existing workflow and the POC, then compare the defined measures.
3. **User validation:** Seek feedback from contractor supervisors and inspectors during a pilot or structured review.

Any numerical targets will be treated as provisional until the team can justify them and evaluate them against test data.

---

## 8. Proposed repository structure

The repository will be organised so that the frontend, backend, documentation, and tests can be developed and reviewed separately.

```text
InfraPulse/
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   └── types/
│   └── README.md
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   └── main.py
│   └── README.md
│
├── docs/
│   ├── architecture.md
│   ├── database-design.md
│   ├── workflow.md
│   └── decisions/
│
├── tests/
│   ├── backend/
│   └── integration/
│
├── .env.example
├── .gitignore
└── README.md
```

This is the proposed starting structure. It can be adjusted as the implementation evolves.

---

## 9. Development roadmap

The Stage 2 solution-building plan is organised into four weeks.

| Sprint | Focus | Expected outcome |
|---|---|---|
| Week 1 | Architecture and project setup | Review the architecture, define the initial data model, establish the repository and development environment. |
| Week 2 | Core feature development | Implement work requests, work zones, reservation checks, and dependency rules. |
| Week 3 | Integration | Connect the frontend, backend, database, photo storage, evidence workflow, and initial vision screening. |
| Week 4 | Refinement and submission readiness | Test the POC, fix defects, document the code, complete the architecture document, and prepare the final presentation and demo. |

---

## 10. Getting started

The application is currently in the project setup / POC development stage. Setup commands will be updated as the actual frontend, backend, database, and storage configuration is committed to the repository.

### Planned prerequisites

- Node.js and npm for the frontend.
- Python for the FastAPI backend.
- PostgreSQL with the PostGIS extension.
- SeaweedFS for S3-compatible photo storage.
- Git for version control.

### Environment configuration

Create a local environment file based on `.env.example` once the application configuration is added. Do not commit passwords, access keys, tokens, or other secrets to Git.

### Running the application

Frontend and backend installation and run commands will be documented in their respective directories after the initial project scaffolding is committed.

---

## 11. Current project status

InfraPulse is currently being developed as a Stage 2 proof of concept for Virtusa Jatayu Season 6.

**Current focus:** architecture alignment, project setup, database design, reservation rules, and selection of the initial vision-screening scope.

Features, integrations, and performance measures will be updated here as they are implemented and tested. Planned capabilities should not be interpreted as completed functionality.

---

## 12. Acknowledgements

Developed by **Team Tech Igniters** as part of **Virtusa Jatayu Season 6 — Use Case 2**.

**Team members:**

- Harish Kumar S P
- Akshaya S
- Pooja S
- Haresh S

---

*InfraPulse — Coordinating infrastructure work through spatial planning, evidence and accountable acceptance.*
