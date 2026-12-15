from datetime import datetime
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.conversation import Conversations
from app.main import create_app
from app.reservations import Reservations, ReservationError, ZONE
from app.telemetry import report

NOW = datetime(2026, 11, 15, 12, tzinfo=ZONE)


def test_redacted_trace_and_retry(tmp_path):
    service = Reservations(tmp_path / 'db.sqlite3', clock=lambda: NOW)
    host = Conversations(service)
    session = host.create()['session_id']
    host.turn(session, str(uuid4()), 'A table for four tomorrow at 6:30 pm')
    ready = host.turn(session, str(uuid4()), 'My name is PrivateGuest')
    key = str(uuid4())
    result = host.turn(session, key, confirm_revision=ready['revision'])
    assert result == host.turn(session, key, confirm_revision=ready['revision'])
    with service.connect() as db:
        rows = db.execute('SELECT event FROM conversation_events').fetchall()
        summary = report(db)
    assert len(rows) == 3
    assert 'PrivateGuest' not in json.dumps(rows)
    assert summary['verified_bookings'] == 1
    assert summary['booking_mismatches'] == 0
    assert summary['turns'] == 3
    assert summary['cost_per_successful_task'] is None


def test_modify_preserves_old_booking_if_new_slot_full(tmp_path):
    service = Reservations(tmp_path / 'db.sqlite3', clock=lambda: NOW)
    def book(slot):
        return service.book('2026-11-16', slot, 6, 'Guest', '', str(uuid4()), True)
    first = book('17:00')
    second = book('18:30')
    with pytest.raises(ReservationError, match='original reservation unchanged'):
        service.modify(first['confirmation'], '2026-11-16', '18:30', 6, str(uuid4()), True)
    assert '17:00' not in service.availability('2026-11-16', 6)['slots']
    service.cancel(second['confirmation'])
    key = str(uuid4())
    changed = service.modify(first['confirmation'], '2026-11-16', '18:30', 6, key, True)
    assert changed['time'] == '18:30'
    assert service.modify(first['confirmation'], '2026-11-16', '18:30', 6, key, True) == changed
    assert '17:00' in service.availability('2026-11-16', 6)['slots']
    with pytest.raises(ReservationError):
        service.modify(first['confirmation'], '2026-11-16', '20:00', 6, key, True)


def test_policy_and_telemetry_api(tmp_path):
    client = TestClient(create_app(tmp_path / 'api.sqlite3', clock=lambda: NOW))
    assert client.get('/api/restaurant/policies/seatings').json()['known']
    assert not client.get('/api/restaurant/policies/dress_code').json()['known']
    assert client.get('/api/telemetry/report').json()['turns'] == 0
