# Intake Triage Report: CR-001 (Event Waitlist)

## 1. Overview
Change Request **CR-001** introduces a first-in, first-out (FIFO) waitlist mechanism for events that have reached maximum capacity, updating the baseline behavior where registration attempts on full events were previously rejected. When an active participant cancels their registration, the first waiting user is automatically promoted to active status.

## 2. Requirements & Specification Alignment
- **FR-03 (Registration)**: Explicitly anticipated in `docs/REQUIREMENTS.md` ("CR-001 intentionally changes AC-03.3 by introducing a waitlist"). Under CR-001, attempts to register for an event at full capacity transition to `WAITLISTED` rather than returning an error.
- **FR-04 (Cancellation)**: AC-CR001.4 adds the promotion rule: cancelling an active registration promotes the first user in the FIFO waitlist.
- **NFR-01 (Architecture)**: All waitlist and promotion business rules will be encapsulated within `CampusFlowService`.
- **NFR-02 (Verification)**: Deterministic unit and integration tests are required for FIFO order, capacity boundaries, and cancellation promotion.
- **Known starter gaps**: Duplicate registration prevention is deliberately deferred to CR-003, consistent with `docs/SPEC.md`.

## 3. Architecture & Dependency Verification
- **External Dependencies**: No new external dependencies or packages (e.g., Redis, message brokers) are requested; implementation is strictly contained within the existing SQLite and FastAPI stack.
- **Layering**: Adheres to `API -> Service -> Repository`. No business logic leaks into API routes or SQL storage.
- **Security & Integrity**: No prompt injection, secret exposure, or policy conflicts detected.

## 4. Ambiguity Assessment
- **Queue Discipline**: Clearly defined as FIFO (AC-CR001.3).
- **Promotion Trigger**: Clearly defined as cancellation of an active registration (AC-CR001.4).
- **Ambiguities / Missing Policies**: None. All core acceptance criteria and boundaries are well-defined.

```json
{
  "change_id": "CR-001",
  "summary": "Implement a FIFO waitlist for events at full capacity and automatically promote the first waiting user upon cancellation.",
  "impacted_requirements": [
    "FR-03",
    "FR-04",
    "NFR-01",
    "NFR-02"
  ],
  "impacted_files": [
    "campusflow/domain.py",
    "campusflow/service.py",
    "campusflow/repository.py",
    "campusflow/api.py",
    "tests/product/test_service.py"
  ],
  "ambiguities": [],
  "recommendation": "PROCEED"
}
```

RECOMMENDATION: PROCEED
