from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from database import Base, engine, session
from main import app, now


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD', 'testing')
    schema = 'test_' + uuid4().hex
    with engine.begin() as conn:
        conn.exec_driver_sql(f'CREATE SCHEMA {schema}')
    scoped = engine.execution_options(schema_translate_map={None: schema})

    def test_session():
        with Session(scoped) as db:
            yield db

    try:
        Base.metadata.create_all(scoped)
        app.dependency_overrides[session] = test_session
        with TestClient(app) as http:
            yield http
    finally:
        app.dependency_overrides.clear()
        with engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA {schema} CASCADE')


def test_schedule(client):
    auth = {'X-Admin-Password': 'testing'}
    assert client.get('/admin/bookings').status_code == 401
    service = dict(name='Стрижка', duration=60, price=1600, description='Тест')
    assert client.post('/admin/services', json=service, headers=auth).status_code == 200
    date = now().date() + timedelta(days=1)
    url = f'/slots?date={date}'
    slots = client.get(url).json()
    assert len(slots) == 22
    assert len(client.get(url + '&service_id=1').json()) == 21
    payload = dict(name='Test', phone='+7 (000) 000-00-00', service_id=1, slot_id=slots[0]['id'])
    assert client.post('/bookings', json={**payload, 'phone': 'a'}).status_code == 422
    assert client.post('/bookings', json={**payload, 'slot_id': slots[-1]['id']}).status_code == 409
    with ThreadPoolExecutor(2) as pool:
        results = pool.map(lambda _: client.post('/bookings', json=payload).status_code, range(2))
        assert sorted(results) == [201, 409]
    assert client.get(url).json() == slots[2:]
    assert client.patch('/admin/services/1', json={**service, 'duration': 30}, headers=auth).is_success
    b = client.get('/admin/bookings', headers=auth).json()[0]
    assert b['duration'] == 60
    edit = '/admin/bookings/' + str(b['id'])
    assert client.patch('/admin/slots/1', json={'blocked': True}, headers=auth).status_code == 409
    assert client.patch('/admin/slots/4', json={'blocked': True}, headers=auth).is_success
    assert client.patch(edit, json={'slot_id': 3}, headers=auth).status_code == 409
    assert client.get(url).json() == slots[2:3] + slots[4:]
    assert client.patch(edit, json={'slot_id': 2}, headers=auth).is_success
    assert client.get(url).json() == slots[:1] + slots[4:]
    assert client.patch(edit, json={'slot_id': None}, headers=auth).is_success
    assert client.get('/admin/bookings', headers=auth).json() == []
    assert client.post(edit + '/complete', headers=auth).status_code == 409
    assert client.patch('/admin/slots/4', json={'blocked': False}, headers=auth).is_success
    assert client.get(url).json() == slots


def test_complete_booking(client):
    auth = {'X-Admin-Password': 'testing'}
    service = dict(name='Стрижка', duration=60, price=1600, description='Тест')
    assert client.post('/admin/services', json=service, headers=auth).is_success
    date = now().date() + timedelta(days=1)
    url = f'/slots?date={date}'
    slots = client.get(url).json()
    payload = dict(name='Test', phone='+70000000000', service_id=1, slot_id=slots[0]['id'])
    assert client.post('/bookings', json=payload).status_code == 201
    booking = client.get('/admin/bookings', headers=auth).json()[0]
    edit = '/admin/bookings/' + str(booking['id'])
    assert client.post(edit + '/complete').status_code == 401
    assert client.get('/admin/bookings', headers=auth).json() == [booking]
    assert client.post(edit + '/complete', headers=auth).is_success
    assert client.get('/admin/bookings', headers=auth).json() == []
    # Finishing an appointment does not reopen its reserved time.
    assert client.get(url).json() == slots[2:]
    assert client.post(edit + '/complete', headers=auth).is_success
    assert client.patch(edit, json={'slot_id': None}, headers=auth).status_code == 409
    assert client.patch(edit, json={'slot_id': slots[2]['id']}, headers=auth).status_code == 409
    assert client.post('/admin/bookings/999999/complete', headers=auth).status_code == 404
