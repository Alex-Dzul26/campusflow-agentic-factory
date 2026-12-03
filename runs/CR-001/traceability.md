# Traceability Matrix — CR-001

- **Verification Status:** `PASS`
- **Software Review:** `PASS`
- **Security Review:** `PASS`
- **Git Tree SHA:** `efb453a76618af465a190a3a9a81343efb9bff05ee488b8ba608a03f8463fc94`

## Evidence Summary

# AC-to-Code-to-Test Traceability Matrix — CR-001 (Event Waitlist)

| Acceptance Criteria ID | Requirement Summary | Implementation Components | Automated Tests | Verification Status |
| :--- | :--- | :--- | :--- | :--- |
| **AC-CR001.1** | Below capacity remains active | `CampusFlowService.register` evaluates `active_count < event.capacity` and persists `status="ACTIVE"`. | `test_register_below_capacity_is_active`, `test_register_when_space_is_available` | **VERIFIED** (Pass) |
| **AC-CR001.2** | Full event -> WAITLISTED | `CampusFlowService.register` checks `active_count >= event.capacity` and persists `status="WAITLISTED"`. | `test_register_at_capacity_is_waitlisted`, `test_api_register_returns_active_then_waitlisted` | **VERIFIED** (Pass) |
| **AC-CR001.3** | Waitlist is FIFO | `SQLiteCampusFlowRepository.get_first_waitlisted` uses `ORDER BY id ASC LIMIT 1`. | `test_waitlist_fifo_promotion_on_cancellation`, `test_multi_capacity_waitlist_and_fifo_promotions`, `test_list_registrations_preserves_order_and_status` | **VERIFIED** (Pass) |
| **AC-CR001.4** | Cancellation promotes first waiting user | `CampusFlowService.cancel` checks registration status; if `"ACTIVE"`, queries and promotes oldest `"WAITLISTED"` user atomically. | `test_waitlist_fifo_promotion_on_cancellation`, `test_cancel_waitlisted_user_does_not_promote`, `test_multiple_promotions_sequential_cancellations` | **VERIFIED** (Pass) |
| **AC-CR001.5** | Baseline behavior does not regress | Event creation, unique increasing IDs, event listing order, `EventNotFoundError`, `RegistrationNotFoundError`, and schema migration. | `test_create_and_list_event`, `test_create_events_assigns_unique_ids_and_lists_in_order`, `test_legacy_schema_migration_adds_status_column`, `test_api_unknown_event_returns_404` | **VERIFIED** (Pass) |
| **NFR-01** | Layered Architecture | `API (`campusflow/api.py`) -> Service (`campusflow/service.py`) -> Repository (`campusflow/repository.py`)`. | Semgrep architecture scan, product unit & API test suites. | **VERIFIED** (Pass) |
| **NFR-02** | Automated Verification | Positive, negative, boundary, FIFO, and API integration tests in `tests/product/`. | `pytest tests/product/` (26 product tests passing). | **VERIFIED** (Pass) |
| **NFR-03** | Security & Least Privilege | Parameterized SQL queries (`?`), zero secret exposure, atomic transaction context (`with self.repository.connection:`). | Ruff security lint (`S`), `pip-audit`, secret scanner, semgrep. | **VERIFIED** (Pass) |
