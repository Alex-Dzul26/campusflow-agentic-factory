import sqlite3

import pytest

from campusflow.errors import (
    EventNotFoundError,
    InvalidEventError,
    RegistrationNotFoundError,
)
from campusflow.repository import SQLiteCampusFlowRepository
from campusflow.service import CampusFlowService


@pytest.fixture
def service():
    return CampusFlowService(SQLiteCampusFlowRepository())


def test_create_and_list_event(service):
    event = service.create_event("AI Meetup", 2, "prof-1")
    assert event.id == 1
    assert service.list_events() == [event]


def test_create_events_assigns_unique_ids_and_lists_in_order(service):
    first = service.create_event("  First Event  ", 2, "  owner-1  ")
    second = service.create_event("Second Event", 5, "owner-2")
    assert first.id != second.id
    assert first.id < second.id
    assert first.title == "First Event"
    assert first.owner_id == "owner-1"
    assert service.list_events() == [first, second]


def test_create_event_rejects_blank_title_or_owner(service):
    with pytest.raises(InvalidEventError):
        service.create_event("   ", 2, "owner-1")
    with pytest.raises(InvalidEventError):
        service.create_event("Valid Title", 2, "   ")


def test_event_capacity_must_be_positive(service):
    with pytest.raises(InvalidEventError):
        service.create_event("Invalid", 0, "prof-1")
    with pytest.raises(InvalidEventError):
        service.create_event("Negative", -1, "prof-1")


def test_register_when_space_is_available(service):
    event = service.create_event("Bachata Tech", 2, "owner-1")
    registration = service.register(event.id, "student-1")
    assert registration.user_id == "student-1"
    assert registration.status == "ACTIVE"


def test_register_below_capacity_is_active(service):
    event = service.create_event("Workshop", 2, "owner-1")
    registration = service.register(event.id, "user-1")
    assert registration.event_id == event.id
    assert registration.user_id == "user-1"
    assert registration.status == "ACTIVE"


def test_register_at_capacity_is_waitlisted(service):
    event = service.create_event("Small Event", 1, "owner-1")
    first = service.register(event.id, "user-1")
    second = service.register(event.id, "user-2")
    assert first.status == "ACTIVE"
    assert second.status == "WAITLISTED"


def test_waitlist_fifo_promotion_on_cancellation(service):
    event = service.create_event("FIFO Event", 1, "owner-1")
    r1 = service.register(event.id, "user-1")
    r2 = service.register(event.id, "user-2")
    r3 = service.register(event.id, "user-3")
    assert (r1.status, r2.status, r3.status) == ("ACTIVE", "WAITLISTED", "WAITLISTED")

    service.cancel(event.id, "user-1")

    promoted = service.repository.get_registration(event.id, "user-2")
    still_waiting = service.repository.get_registration(event.id, "user-3")
    assert promoted is not None
    assert promoted.status == "ACTIVE"
    assert still_waiting is not None
    assert still_waiting.status == "WAITLISTED"


def test_cancel_waitlisted_user_does_not_promote(service):
    event = service.create_event("Waitlist Cancel", 1, "owner-1")
    service.register(event.id, "user-1")
    service.register(event.id, "user-2")
    service.register(event.id, "user-3")

    service.cancel(event.id, "user-2")

    assert service.repository.get_registration(event.id, "user-2") is None
    user_1 = service.repository.get_registration(event.id, "user-1")
    user_3 = service.repository.get_registration(event.id, "user-3")
    assert user_1 is not None and user_1.status == "ACTIVE"
    assert user_3 is not None and user_3.status == "WAITLISTED"


def test_cancel_active_with_empty_waitlist(service):
    event = service.create_event("Open Event", 2, "owner-1")
    service.register(event.id, "user-1")

    service.cancel(event.id, "user-1")

    assert service.repository.count_active_registrations(event.id) == 0
    assert not service.repository.has_registration(event.id, "user-1")


def test_multiple_promotions_sequential_cancellations(service):
    event = service.create_event("Sequential", 1, "owner-1")
    service.register(event.id, "u1")
    service.register(event.id, "w1")
    service.register(event.id, "w2")

    service.cancel(event.id, "u1")
    w1 = service.repository.get_registration(event.id, "w1")
    w2 = service.repository.get_registration(event.id, "w2")
    assert w1 is not None and w1.status == "ACTIVE"
    assert w2 is not None and w2.status == "WAITLISTED"

    service.cancel(event.id, "w1")
    w2_after = service.repository.get_registration(event.id, "w2")
    assert w2_after is not None and w2_after.status == "ACTIVE"
    assert service.repository.count_active_registrations(event.id) == 1


def test_register_unknown_event_raises_event_not_found(service):
    with pytest.raises(EventNotFoundError):
        service.register(999, "student-1")


def test_cancel_unknown_event_raises_event_not_found(service):
    with pytest.raises(EventNotFoundError):
        service.cancel(999, "student-1")


def test_cancel_existing_registration(service):
    event = service.create_event("Workshop", 2, "owner-1")
    service.register(event.id, "student-1")
    service.cancel(event.id, "student-1")
    assert not service.repository.has_registration(event.id, "student-1")


def test_cancel_nonexistent_registration_raises_registration_not_found(service):
    event = service.create_event("Workshop", 2, "owner-1")
    with pytest.raises(RegistrationNotFoundError):
        service.cancel(event.id, "student-1")


def test_multi_capacity_waitlist_and_fifo_promotions(service):
    event = service.create_event("Multi Cap", 2, "owner-1")
    r1 = service.register(event.id, "u1")
    r2 = service.register(event.id, "u2")
    r3 = service.register(event.id, "u3")
    r4 = service.register(event.id, "u4")
    assert (r1.status, r2.status, r3.status, r4.status) == (
        "ACTIVE",
        "ACTIVE",
        "WAITLISTED",
        "WAITLISTED",
    )

    service.cancel(event.id, "u1")
    assert service.repository.get_registration(event.id, "u2").status == "ACTIVE"
    assert service.repository.get_registration(event.id, "u3").status == "ACTIVE"
    assert service.repository.get_registration(event.id, "u4").status == "WAITLISTED"

    # Full again after promotion -> new registration enters waitlist
    r5 = service.register(event.id, "u5")
    assert r5.status == "WAITLISTED"

    service.cancel(event.id, "u2")
    assert service.repository.get_registration(event.id, "u4").status == "ACTIVE"
    assert service.repository.get_registration(event.id, "u5").status == "WAITLISTED"


def test_cancel_waitlisted_middle_preserves_remaining_fifo_order(service):
    event = service.create_event("FIFO Middle Cancel", 1, "owner-1")
    service.register(event.id, "active-1")
    service.register(event.id, "wait-1")
    service.register(event.id, "wait-2")
    service.register(event.id, "wait-3")

    service.cancel(event.id, "wait-2")
    assert service.repository.count_active_registrations(event.id) == 1

    service.cancel(event.id, "active-1")
    assert service.repository.get_registration(event.id, "wait-1").status == "ACTIVE"
    assert service.repository.get_registration(event.id, "wait-3").status == "WAITLISTED"

    service.cancel(event.id, "wait-1")
    assert service.repository.get_registration(event.id, "wait-3").status == "ACTIVE"


def test_register_after_active_cancellation_with_empty_waitlist_is_active(service):
    event = service.create_event("Reopen Slot", 1, "owner-1")
    service.register(event.id, "u1")
    service.cancel(event.id, "u1")

    r2 = service.register(event.id, "u2")
    assert r2.status == "ACTIVE"


def test_double_cancel_raises_and_does_not_overpromote(service):
    event = service.create_event("Double Cancel", 1, "owner-1")
    service.register(event.id, "u1")
    service.register(event.id, "w1")
    service.register(event.id, "w2")

    service.cancel(event.id, "u1")
    with pytest.raises(RegistrationNotFoundError):
        service.cancel(event.id, "u1")

    assert service.repository.get_registration(event.id, "w1").status == "ACTIVE"
    assert service.repository.get_registration(event.id, "w2").status == "WAITLISTED"


def test_waitlist_and_promotion_are_isolated_per_event(service):
    event_a = service.create_event("Event A", 1, "owner-1")
    event_b = service.create_event("Event B", 1, "owner-2")

    service.register(event_a.id, "a1")
    service.register(event_a.id, "a2")
    b1 = service.register(event_b.id, "b1")
    b2 = service.register(event_b.id, "b2")
    assert b1.status == "ACTIVE"
    assert b2.status == "WAITLISTED"

    service.cancel(event_a.id, "a1")
    assert service.repository.get_registration(event_a.id, "a2").status == "ACTIVE"
    assert service.repository.get_registration(event_b.id, "b1").status == "ACTIVE"
    assert service.repository.get_registration(event_b.id, "b2").status == "WAITLISTED"


def test_list_registrations_preserves_order_and_status(service):
    event = service.create_event("List Order", 1, "owner-1")
    service.register(event.id, "u1")
    service.register(event.id, "u2")
    service.register(event.id, "u3")

    registrations = service.repository.list_registrations(event.id)
    assert [(r.user_id, r.status) for r in registrations] == [
        ("u1", "ACTIVE"),
        ("u2", "WAITLISTED"),
        ("u3", "WAITLISTED"),
    ]


def test_legacy_schema_migration_adds_status_column(tmp_path):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            capacity INTEGER NOT NULL,
            owner_id TEXT NOT NULL
        );
        CREATE TABLE registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL,
            user_id TEXT NOT NULL,
            FOREIGN KEY(event_id) REFERENCES events(id)
        );
        INSERT INTO events(id, title, capacity, owner_id)
        VALUES (1, 'Legacy Event', 1, 'owner-1');
        INSERT INTO registrations(event_id, user_id)
        VALUES (1, 'legacy-user');
        """
    )
    conn.commit()
    conn.close()

    migrated_service = CampusFlowService(SQLiteCampusFlowRepository(db_path))
    existing = migrated_service.repository.get_registration(1, "legacy-user")
    assert existing is not None
    assert existing.status == "ACTIVE"

    waitlisted = migrated_service.register(1, "new-user")
    assert waitlisted.status == "WAITLISTED"

    migrated_service.cancel(1, "legacy-user")
    promoted = migrated_service.repository.get_registration(1, "new-user")
    assert promoted is not None and promoted.status == "ACTIVE"

