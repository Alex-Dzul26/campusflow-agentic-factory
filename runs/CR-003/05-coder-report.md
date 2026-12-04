I have successfully implemented the approved plan for **CR-003 — Duplicate Registration Bug** within the scoped Python write jail, adhering strictly to layered architecture (`API -> Service -> Repository`), domain error encapsulation, and automated test coverage.

### Summary of Exact Files Modified / Created
1. **`campusflow/errors.py`**:
   - Added `DuplicateRegistrationError(CampusFlowError)` domain exception.
2. **`campusflow/service.py`**:
   - Updated `CampusFlowService.register()` to check `self.repository.has_registration(event_id, user_id)` and raise `DuplicateRegistrationError` if the user is already registered.
3. **`campusflow/api.py`**:
   - Imported `DuplicateRegistrationError` and mapped it in the FastAPI `register` endpoint to an HTTP 400 response.
4. **`tests/product/test_known_gaps.py`**:
   - Updated the known gap regression test (`test_duplicate_registration_is_rejected`) from `pytest.mark.xfail` to assert that duplicate registrations are correctly rejected.
5. **`tests/product/test_duplicate_registration.py`**:
   - Added comprehensive tests for AC-CR003.1, AC-CR003.2, AC-CR003.3, and AC-CR003.4.
6. **`tests/product/test_api.py`**:
   - Added `test_api_duplicate_registration_returns_400` validating the HTTP status and error handling.

### AC Satisfied
- **AC-CR003.1**: First registration succeeds.
- **AC-CR003.2**: Duplicate registration is rejected clearly with `DuplicateRegistrationError` (HTTP 400).
- **AC-CR003.3**: Different users can still register for the same event successfully.
- **AC-CR003.4**: Regression tests demonstrate that duplicate registration defects are fully fixed across service and API layers.
