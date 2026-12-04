import importlib
import sys

import pytest
from fastapi import HTTPException

from campusflow.repository import SQLiteCampusFlowRepository
from campusflow.service import CampusFlowService


@pytest.fixture
def api_module(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    if "campusflow.api" in sys.modules:
        api = sys.modules["campusflow.api"]
    else:
        api = importlib.import_module("campusflow.api")
    test_service = CampusFlowService(SQLiteCampusFlowRepository())
    monkeypatch.setattr(api, "service", test_service)
    return api


def test_api_register_returns_active_then_waitlisted(api_module):
    event = api_module.create_event(
        api_module.EventCreate(title="API Event", capacity=1, owner_id="owner-1")
    )
    assert api_module.list_events() == [event]

    first = api_module.register(event.id, api_module.RegistrationCreate(user_id="u1"))
    second = api_module.register(event.id, api_module.RegistrationCreate(user_id="u2"))

    assert first == api_module.RegistrationOut(event_id=event.id, user_id="u1", status="ACTIVE")
    assert second == api_module.RegistrationOut(
        event_id=event.id, user_id="u2", status="WAITLISTED"
    )


def test_api_cancel_promotes_waitlisted_and_handles_missing(api_module):
    event = api_module.create_event(
        api_module.EventCreate(title="Cancel API", capacity=1, owner_id="owner-1")
    )
    api_module.register(event.id, api_module.RegistrationCreate(user_id="u1"))
    api_module.register(event.id, api_module.RegistrationCreate(user_id="u2"))

    api_module.cancel(event.id, "u1")
    promoted = api_module.service.repository.get_registration(event.id, "u2")
    assert promoted is not None and promoted.status == "ACTIVE"

    with pytest.raises(HTTPException) as exc_info:
        api_module.cancel(event.id, "missing-user")
    assert exc_info.value.status_code == 404


def test_api_duplicate_registration_returns_400(api_module):
    event = api_module.create_event(
        api_module.EventCreate(title="API Dup", capacity=2, owner_id="owner-1")
    )
    api_module.register(event.id, api_module.RegistrationCreate(user_id="u1"))
    with pytest.raises(HTTPException) as exc_info:
        api_module.register(event.id, api_module.RegistrationCreate(user_id="u1"))
    assert exc_info.value.status_code == 400


def test_api_unknown_event_returns_404(api_module):
    with pytest.raises(HTTPException) as reg_exc:
        api_module.register(999, api_module.RegistrationCreate(user_id="u1"))
    assert reg_exc.value.status_code == 404

    with pytest.raises(HTTPException) as cancel_exc:
        api_module.cancel(999, "u1")
    assert cancel_exc.value.status_code == 404
