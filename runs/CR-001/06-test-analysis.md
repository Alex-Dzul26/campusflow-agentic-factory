Product tests under `tests/product/` have been audited against the CR-001 diff and hardened without modifying `tests/product/test_known_gaps.py` or deleting baseline tests.

### Test Additions & Refinements

1. **`tests/product/test_service.py`**
   - **Baseline event creation & validation regressions (AC-CR001.5 / FR-01 / FR-02):**
     - `test_create_events_assigns_unique_ids_and_lists_in_order`: verifies unique increasing IDs, trimming of `title` and `owner_id`, and ID-ordered listing.
     - `test_create_event_rejects_blank_title_or_owner`: verifies `InvalidEventError` on whitespace-only `title` or `owner_id`.
   - **Waitlist capacity, FIFO, and cancellation boundaries (AC-CR001.1–AC-CR001.4):**
     - `test_multi_capacity_waitlist_and_fifo_promotions`: tests `capacity > 1`, waitlist queueing, FIFO promotion on cancellation, and subsequent re-fill onto the waitlist.
     - `test_cancel_waitlisted_middle_preserves_remaining_fifo_order`: cancels a middle waitlisted entry and verifies active count and remaining FIFO promotion order are preserved.
     - `test_register_after_active_cancellation_with_empty_waitlist_is_active`: verifies new registrations become `ACTIVE` once an active slot reopens with an empty waitlist.
     - `test_double_cancel_raises_and_does_not_overpromote`: verifies repeated cancellation raises `RegistrationNotFoundError` without triggering extra promotions.
     - `test_waitlist_and_promotion_are_isolated_per_event`: verifies capacity, waitlists, and promotions do not leak across events.
     - `test_list_registrations_preserves_order_and_status`: verifies insertion-ordered `list_registrations` output with `ACTIVE`/`WAITLISTED` statuses.
   - **Schema migration regression (`campusflow/repository.py`):**
     - `test_legacy_schema_migration_adds_status_column`: creates a legacy SQLite DB without the `status` column, initializes `SQLiteCampusFlowRepository`, and verifies existing rows default to `ACTIVE`, new overflow rows become `WAITLISTED`, and cancellation promotes the waitlisted user.

2. **`tests/product/test_api.py`**
   - `test_api_register_returns_active_then_waitlisted`: verifies `campusflow/api.py` `create_event`, `list_events`, and `register` returning `RegistrationOut` with `ACTIVE` and `WAITLISTED` statuses.
   - `test_api_cancel_promotes_waitlisted_and_handles_missing`: verifies `cancel` promotes waitlisted users and maps missing registrations to HTTP `404`.
   - `test_api_unknown_event_returns_404`: verifies `register` and `cancel` map `EventNotFoundError` to HTTP `404`.

### Deterministic Verification Results (`run_baseline_verification`)

- **Pytest (`-m pytest -q`)**: `ok: true`, return code `0` — `37 passed, 1 xfailed, 4 warnings in 6.08s` (the single `xfailed` is the pre-existing strict xfail in `tests/product/test_known_gaps.py`).
- **Ruff (`-m ruff check campusflow tests factory_app scripts`)**: `ok: true`, return code `0` — `All checks passed!`.
- **Test-Integrity Check**: `ok: true`, `errors: []`, `product_test_count: 26`.
