# Implementation Plan: CR-001 (Event Waitlist)

## 1. Scope & Explicit Non-Goals

### In-Scope
- Implement a first-in, first-out (FIFO) waitlist for events that reach capacity, replacing the baseline rejection behavior (AC-CR001.1, AC-CR001.2, AC-CR001.3).
- Promote the oldest waitlisted user (lowest registration ID) to `ACTIVE` when an active participant cancels their registration (AC-CR001.4).
- Allow waitlisted users to cancel their waitlist position without triggering invalid promotions.
- Maintain backward compatibility and zero regressions for existing event creation, event discovery, and error semantics (AC-CR001.5).
- Ensure strict layered architecture (`API -> Service -> Repository`), parameterized SQLite storage, and atomic state transitions.

### Explicit Non-Goals
- **No unrelated CR bundling**: Do not implement organizer authorization (CR-002), duplicate registration prevention (CR-003), CSV export (CR-004), or priority waitlists (CR-005).
- **No database redesign or external infrastructure**: Do not introduce Redis, Celery, message queues, external DBMS, or asynchronous notification services. All storage remains SQLite with parameterized `?` queries.
- **No test weakening/deletion**: `tests/product/test_known_gaps.py` remains untouched. Baseline test count in `tests/product/` must not drop below 8.
- **No policy leaks**: FastAPI routes (`campusflow/api.py`) must never implement business rules or SQL; `campusflow/repository.py` must never decide capacity thresholds or business policy.

---

## 2. Requirement & Acceptance Criteria Mapping

| ID | Requirement / Acceptance Criteria | Component & Implementation Mapping |
| :--- | :--- | :--- |
| **AC-CR001.1** | Below capacity remains active | `CampusFlowService.register`: Counts active registrations. If `active_count < event.capacity`, persists registration with `status="ACTIVE"`. |
| **AC-CR001.2** | Full event -> WAITLISTED | `CampusFlowService.register`: If `active_count >= event.capacity`, persists registration with `status="WAITLISTED"`. Replaces `CapacityReachedError` for full events. |
| **AC-CR001.3** | Waitlist is FIFO | `SQLiteCampusFlowRepository`: Waitlist ordering is governed by insertion sequence (`id ASC`). Service queries the earliest waitlisted record. |
| **AC-CR001.4** | Cancellation promotes first waiting user | `CampusFlowService.cancel`: Atomically checks registration status upon deletion. If the cancelled registration was `ACTIVE`, queries the earliest `WAITLISTED` user for the event and updates status to `ACTIVE`. |
| **AC-CR001.5** | Baseline behavior does not regress | Event creation (capacity > 0), event discovery (ordered by ID), unknown event lookup (`EventNotFoundError`), and missing registration cancellation (`RegistrationNotFoundError`) remain fully functional. |
| **NFR-01** | Layered Architecture | `campusflow/api.py` -> `campusflow/service.py` -> `campusflow/repository.py`. No cross-layer bypasses. |
| **NFR-02** | Automated Verification | Positive, negative, boundary, and FIFO ordering tests in `tests/product/test_service.py`. |
| **NFR-03** | Security & Least Privilege | Parameterized SQL queries (`?`), zero secret exposure, and no external dependencies. |

---

## 3. Layer-by-Layer File Changes

### Layer 1: Domain Entities (`campusflow/domain.py`)
- Update `Registration` dataclass to include registration status:
  ```python
  @dataclass(frozen=True)
  class Registration:
      event_id: int
      user_id: str
      status: str = "ACTIVE"
  ```
  Status values: `"ACTIVE"`, `"WAITLISTED"`. Default `"ACTIVE"` ensures backward compatibility.

### Layer 2: Persistence Layer (`campusflow/repository.py`)
- **Schema Migration**:
  - Update `_create_schema()` to define `status TEXT NOT NULL DEFAULT 'ACTIVE'` on table `registrations`.
  - Add an idempotent column check (`PRAGMA table_info(registrations)`) in `_create_schema()` to execute `ALTER TABLE registrations ADD COLUMN status TEXT NOT NULL DEFAULT 'ACTIVE'` if migrating an existing SQLite database file.
- **Repository Methods**:
  - `add_registration(event_id: int, user_id: str, status: str = "ACTIVE") -> Registration`:
    Insert `(event_id, user_id, status)` using parameterized SQL:
    ```sql
    INSERT INTO registrations(event_id, user_id, status) VALUES (?, ?, ?)
    ```
    Return `Registration(event_id, user_id, status)`.
  - `count_active_registrations(event_id: int) -> int`:
    ```sql
    SELECT COUNT(*) AS count FROM registrations WHERE event_id = ? AND status = 'ACTIVE'
    ```
  - `get_registration(event_id: int, user_id: str) -> Registration | None`:
    Fetch existing registration row (`event_id, user_id, status`) to inspect active vs. waitlisted state prior to deletion.
  - `get_first_waitlisted(event_id: int) -> Registration | None`:
    ```sql
    SELECT event_id, user_id, status FROM registrations
    WHERE event_id = ? AND status = 'WAITLISTED'
    ORDER BY id ASC LIMIT 1
    ```
  - `promote_registration(event_id: int, user_id: str) -> bool`:
    ```sql
    UPDATE registrations SET status = 'ACTIVE'
    WHERE event_id = ? AND user_id = ? AND status = 'WAITLISTED'
    ```
  - `remove_registration(event_id: int, user_id: str) -> bool`:
    Delete registration matching `event_id` and `user_id`.
  - `list_registrations(event_id: int) -> list[Registration]`:
    Include `status` column in query and return `Registration(r["event_id"], r["user_id"], r["status"])`.

### Layer 3: Service Layer (`campusflow/service.py`)
- **`register(event_id: int, user_id: str) -> Registration`**:
  1. Retrieve event via `self.repository.get_event(event_id)`. If `None`, raise `EventNotFoundError(f"event {event_id} not found")`.
  2. Query active count via `self.repository.count_active_registrations(event_id)`.
  3. If `active_count < event.capacity`, call `self.repository.add_registration(event_id, user_id, status="ACTIVE")`.
  4. If `active_count >= event.capacity`, call `self.repository.add_registration(event_id, user_id, status="WAITLISTED")`.
  5. Return created `Registration`.
- **`cancel(event_id: int, user_id: str) -> None`**:
  1. Retrieve event via `self.repository.get_event(event_id)`. If `None`, raise `EventNotFoundError(f"event {event_id} not found")`.
  2. Inspect user registration via `self.repository.get_registration(event_id, user_id)`. If `None`, raise `RegistrationNotFoundError(f"user {user_id!r} is not registered for event {event_id}")`.
  3. Within an atomic repository connection context (`with self.repository.connection:`):
     - Delete the registration via `self.repository.remove_registration(event_id, user_id)`.
     - If the removed registration was `"ACTIVE"`:
       - Query `self.repository.get_first_waitlisted(event_id)`.
       - If a waitlisted registration exists, execute `self.repository.promote_registration(event_id, candidate.user_id)`.
     - If the removed registration was `"WAITLISTED"`, no promotion is triggered.

### Layer 4: API Adapter Layer (`campusflow/api.py`)
- Pydantic models:
  - `RegistrationOut(BaseModel)`: Expose `event_id: int`, `user_id: str`, `status: str`.
- Endpoints:
  - `POST /events/{event_id}/registrations`:
    - Returns `201 Created` with serialized `Registration` (including `status: "ACTIVE"` or `"WAITLISTED"`).
    - Preserves HTTP 404 mapping for `EventNotFoundError` and HTTP 400 for `CampusFlowError`.
  - `DELETE /events/{event_id}/registrations/{user_id}`:
    - Retains `204 No Content` on successful cancellation and HTTP 404 for `EventNotFoundError` and `RegistrationNotFoundError`.

---

## 4. Automated Test Strategy (`tests/product/test_service.py`)

All product test suites are updated and expanded without weakening or deleting baseline assertions:

### Positive Test Cases
1. `test_register_below_capacity_is_active`:
   - Create event with capacity 2. Register `user-1`.
   - Assert `registration.status == "ACTIVE"`.
2. `test_register_at_capacity_is_waitlisted`:
   - Create event with capacity 1. Register `user-1` (ACTIVE).
   - Register `user-2`. Assert `registration.status == "WAITLISTED"`.
3. `test_waitlist_fifo_promotion_on_cancellation`:
   - Create event with capacity 1.
   - Register `user-1` (ACTIVE), `user-2` (WAITLISTED), `user-3` (WAITLISTED).
   - Cancel `user-1`.
   - Assert `user-2` is now promoted to `"ACTIVE"`.
   - Assert `user-3` remains `"WAITLISTED"`.

### Boundary & Edge Cases
4. `test_cancel_waitlisted_user_does_not_promote`:
   - Event capacity 1. Register `user-1` (ACTIVE), `user-2` (WAITLISTED), `user-3` (WAITLISTED).
   - Cancel `user-2`.
   - Assert `user-2` is removed.
   - Assert `user-1` remains `"ACTIVE"`.
   - Assert `user-3` remains `"WAITLISTED"`.
5. `test_cancel_active_with_empty_waitlist`:
   - Event capacity 2. Register `user-1` (ACTIVE).
   - Cancel `user-1`.
   - Assert active count drops to 0; no errors or unhandled promotion lookups occur.
6. `test_multiple_promotions_sequential_cancellations`:
   - Event capacity 1. Register `u1` (ACTIVE), `w1` (WAITLISTED), `w2` (WAITLISTED).
   - Cancel `u1` -> `w1` becomes ACTIVE, `w2` remains WAITLISTED.
   - Cancel `w1` -> `w2` becomes ACTIVE.
   - Active count is 1.

### Negative & Error Handling Test Cases
7. `test_register_unknown_event_raises_event_not_found`:
   - Register for nonexistent event ID `999` -> raises `EventNotFoundError`.
8. `test_cancel_unknown_event_raises_event_not_found`:
   - Cancel on nonexistent event ID `999` -> raises `EventNotFoundError`.
9. `test_cancel_nonexistent_registration_raises_registration_not_found`:
   - Cancel unregistered user -> raises `RegistrationNotFoundError`.
10. `test_event_capacity_must_be_positive`:
    - Create event with capacity 0 or -1 -> raises `InvalidEventError`.

### Known Gaps Preservation
- `tests/product/test_known_gaps.py` remains strictly untouched. Baseline strict `xfail` on duplicate registrations is preserved for CR-003.

---

## 5. Security & SQLite Atomicity Invariants

1. **SQL Injection Defense**:
   - Every database interaction uses parameterized placeholders (`?`). No string interpolation, formatting, or dynamic SQL concatenation.
2. **Atomic Cancellation & Promotion**:
   - The deletion of an active registration and the subsequent promotion of the next FIFO waitlisted user are executed inside a single SQLite transaction block (`with self.connection:`). This prevents intermediate states where a slot is vacant but unassigned, or double promotion under concurrent invocations.
3. **Information Disclosure & IDOR Preconditions**:
   - Registration queries are scoped strictly by `event_id` and `user_id`.
   - No sensitive environment variables (`.env`), API keys, or platform credentials are accessed or echoed.
4. **Product Isolation**:
   - Zero imports from `factory_app` or `scripts` in any `campusflow/` or `tests/product/` files.

---

## 6. Deterministic Verification Commands

To verify baseline compliance, linting, security, and test integrity, execute:

```bash
python scripts/verify_repo.py
```

Underlying deterministic tool commands executed:
1. `pytest tests/product/ -v` (unit and integration product tests pass; >= 8 tests preserved).
2. `ruff check .` (PEP 8, import sorting, flake8/bandit linting compliance).
3. `pip-audit` (dependency vulnerability check).
4. `semgrep --config .semgrep/` (enforces layered architecture and prevents factory cross-imports).

---

STATUS: AWAITING_HUMAN_GATE_1
