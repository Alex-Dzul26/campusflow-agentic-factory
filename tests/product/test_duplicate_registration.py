import pytest

from campusflow.errors import DuplicateRegistrationError
from campusflow.repository import SQLiteCampusFlowRepository
from campusflow.service import CampusFlowService


def test_cr003_duplicate_registration_behavior():
    service = CampusFlowService(SQLiteCampusFlowRepository())
    event = service.create_event("CR003 Event", 2, "owner-1")

    # AC-CR003.1: first registration succeeds
    reg1 = service.register(event.id, "user-a")
    assert reg1.status == "ACTIVE"

    # AC-CR003.2: duplicate registration is rejected clearly
    with pytest.raises(DuplicateRegistrationError):
        service.register(event.id, "user-a")

    # AC-CR003.3: different users can still register
    reg2 = service.register(event.id, "user-b")
    assert reg2.status == "ACTIVE"

    # Duplicate for user-b also rejected
    with pytest.raises(DuplicateRegistrationError):
        service.register(event.id, "user-b")

    # Also test waitlisted duplicate rejection
    event_small = service.create_event("Small Event", 1, "owner-1")
    service.register(event_small.id, "u1")
    w1 = service.register(event_small.id, "u2")
    assert w1.status == "WAITLISTED"

    with pytest.raises(DuplicateRegistrationError):
        service.register(event_small.id, "u2")
