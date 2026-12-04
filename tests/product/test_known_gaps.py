import pytest

from campusflow.errors import DuplicateRegistrationError
from campusflow.repository import SQLiteCampusFlowRepository
from campusflow.service import CampusFlowService


def test_duplicate_registration_is_rejected():
    service = CampusFlowService(SQLiteCampusFlowRepository())
    event = service.create_event("Popular Event", 3, "owner-1")
    service.register(event.id, "student-1")
    with pytest.raises(DuplicateRegistrationError):
        service.register(event.id, "student-1")
    assert len(service.repository.list_registrations(event.id)) == 1
