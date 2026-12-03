Implemented the approved CR-001 (Event Waitlist) implementation plan within `campusflow/` and `tests/product/`.

### Files Modified
1. **`campusflow/domain.py`**
   - Updated `Registration` dataclass to include `status: str = "ACTIVE"`.
2. **`campusflow/repository.py`**
   - Updated `_create_schema()` to include `status TEXT NOT NULL DEFAULT 'ACTIVE'` on `registrations` and perform an idempotent `PRAGMA table_info(registrations)` check + `ALTER TABLE` migration if `status` is missing on an existing database.
   - Updated `add_registration(event_id, user_id, status="ACTIVE")` and `list_registrations(event_id)` to persist and return `status`.
   - Added parameterized repository queries:
     - `count_active_registrations(event_id)`
     - `get_registration(event_id, user_id)`
     - `get_first_waitlisted(event_id)` (ordered by `id ASC LIMIT 1`)
     - `promote_registration(event_id, user_id, *, commit=True)`
   - Updated `remove_registration(event_id, user_id, *, commit=True)` so `CampusFlowService.cancel` can coordinate atomic deletion and promotion inside `with self.repository.connection:`.
3. **`campusflow/service.py`**
   - Updated `CampusFlowService.register`: checks event existence (`EventNotFoundError`), counts `ACTIVE` registrations via `count_active_registrations`, and persists `"ACTIVE"` when `active_count < event.capacity` or `"WAITLISTED"` otherwise.
   - Updated `CampusFlowService.cancel`: checks event existence (`EventNotFoundError`) and existing registration (`RegistrationNotFoundError`), then atomically removes the registration inside `with self.repository.connection:` and, when the removed registration was `"ACTIVE"`, promotes the earliest `"WAITLISTED"` user (`get_first_waitlisted` + `promote_registration`).
4. **`campusflow/api.py`**
   - Added `RegistrationOut(BaseModel)` exposing `event_id`, `user_id`, and `status`.
   - Updated `POST /events/{event_id}/registrations` with `response_model=RegistrationOut` returning `201 Created` with serialized `RegistrationOut`, while preserving `404` (`EventNotFoundError`), `409` (`CapacityReachedError`), `400` (`CampusFlowError`), and `DELETE` `204` / `404` mappings.
5. **`tests/product/test_service.py`**
   - Updated the full-event test to verify `WAITLISTED` status and added automated tests covering `ACTIVE` below capacity, `WAITLISTED` at capacity, FIFO promotion on active cancellation, non-promotion on waitlisted cancellation, empty-waitlist cancellation, sequential promotions, and error handling (`EventNotFoundError`, `RegistrationNotFoundError`, `InvalidEventError`).
   - Preserved `tests/product/test_known_gaps.py` untouched.

### Acceptance Criteria Satisfied
- **AC-CR001.1**: Registrations below event capacity are stored with `status="ACTIVE"`.
- **AC-CR001.2**: Registrations at or above capacity are stored with `status="WAITLISTED"`.
- **AC-CR001.3**: Waitlist ordering is FIFO via `ORDER BY id ASC LIMIT 1`.
- **AC-CR001.4**: Cancelling an `ACTIVE` registration atomically promotes the first `WAITLISTED` user to `ACTIVE`; cancelling a `WAITLISTED` registration does not trigger promotion.
- **AC-CR001.5 & NFR-01 / NFR-02 / NFR-03**: Baseline event creation/listing and error semantics are preserved, all business policy remains in `CampusFlowService`, all SQLite queries remain parameterized (`?`), and automated tests cover positive, boundary, FIFO, and negative cases.
