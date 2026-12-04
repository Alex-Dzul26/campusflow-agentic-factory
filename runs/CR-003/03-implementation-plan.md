# Implementation Plan: CR-003 — Duplicate Registration Bug

## 1. Scope & Explicit Non-Goals
- **Scope**: Implement duplicate registration prevention for CR-003 per `00-change-request.md` and AC-CR003.1 through AC-CR003.4. Ensure that attempting to register the same user more than once for the same event (regardless of `ACTIVE` or `WAITLISTED` status) is rejected clearly, while first registrations and registrations by different users succeed. Move/update tests from `test_known_gaps.py` into active test suites (or update `test_known_gaps.py` / `test_service.py` / `test_api.py`) so that the regression test proves the defect is fixed.
- **Explicit Non-Goals**: Do not bundle requirements from CR-001 (waitlist rework if any), CR-002 (authorization), CR-004 (CSV export), or CR-005 (priority). Do not redesign the database schema beyond any necessary index/query checks, and do not modify the FastAPI route adapter beyond correct HTTP status mapping for duplicate registration errors (if a dedicated domain/error is defined) or standard error handling.

## 2. Requirement & AC Mapping
- **AC-CR003.1**: First registration succeeds (`test_duplicate_registration_first_succeeds`).
- **AC-CR003.2**: Duplicate registration is rejected clearly with a distinct domain error (`DuplicateRegistrationError` or `InvalidEventError` / `CampusFlowError`) and HTTP status (`400 Bad Request` or `409 Conflict`), tested in `test_service.py` and `test_api.py`.
- **AC-CR003.3**: Different users can still register for the same event (`test_different_users_can_register`).
- **AC-CR003.4**: Regression test demonstrates the defect is fixed (converting the `@pytest.mark.xfail` in `tests/product/test_known_gaps.py` into a passing assertion test or adding explicit test assertions).

## 3. Layer-by-Layer File Changes (`API -> Service -> Repository`)
1. **Domain / Errors (`campusflow/errors.py`)**:
   - Add `DuplicateRegistrationError(CampusFlowError)` to represent duplicate registration attempts.
2. **Repository (`campusflow/repository.py`)**:
   - Add or ensure repository support for checking existing registrations (`has_registration(event_id, user_id)` or `get_registration(event_id, user_id)` is already present).
3. **Service (`campusflow/service.py`)**:
   - In `CampusFlowService.register(event_id, user_id)`, check if the user already has a registration (`self.repository.has_registration(event_id, user_id)` or `get_registration`). If so, raise `DuplicateRegistrationError(f"user {user_id!r} is already registered for event {event_id}")`.
4. **API (`campusflow/api.py`)**:
   - Import `DuplicateRegistrationError`.
   - In `register` endpoint, catch `DuplicateRegistrationError` and map it to `HTTPException(status_code=400, detail=str(exc))` (or `409` as appropriate, aligning with domain error conventions).
5. **Tests (`tests/product/`)**:
   - Remove `pytest.mark.xfail` from `tests/product/test_known_gaps.py` (or integrate it into `test_service.py` / `test_api.py`), ensuring `>= 8` tests and full AC coverage.

## 4. Positive, Negative, and Boundary Automated Tests
- **Positive**: First registration for user A on event E succeeds (`ACTIVE` or `WAITLISTED` depending on capacity). User B registers successfully on the same event (AC-CR003.1, AC-CR003.3).
- **Negative**: User A attempts a second registration for event E while already registered; raises `DuplicateRegistrationError` / `HTTPException` (AC-CR003.2, AC-CR003.4).
- **Boundary**: User registers, cancels, and registers again (if allowed by cancellation semantics, or ensuring active vs cancelled duplicate handling behaves correctly).

## 5. Security & SQLite Atomicity Invariants
- **NFR-01 (Layering)**: Zero business logic in `api.py` or `repository.py`. All duplicate checks and policies reside in `CampusFlowService`.
- **NFR-03 (Security)**: No secrets, hardcoded keys, or factory imports in `campusflow/`.
- **SQLite Atomicity**: Ensure multi-statement registration checks use repository connection transactions or atomic guards where required.

## 6. Deterministic Verification Commands
- `python scripts/verify_repo.py`
- `pytest`
- `ruff check .`
- `pip-audit`
