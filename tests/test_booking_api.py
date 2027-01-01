"""Booking lifecycle without a messaging service or a PostgreSQL server."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from database import Base, Booking, Service, session
from main import app, now

AUTH = {'X-Admin-Password': 'testing'}


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD', 'testing')
    # A deployed site's obsolete environment must not enable any notifications.
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'unused')
    monkeypatch.setenv('TELEGRAM_BOT_USERNAME', 'unused_bot')
    monkeypatch.setenv('TELEGRAM_OWNER_CHAT_ID', '100')
    db_engine = create_engine('sqlite://', poolclass=StaticPool,
                              connect_args={'check_same_thread': False})
    Base.metadata.create_all(db_engine)
    with Session(db_engine) as db, db.begin():
        db.add(Service(name='Стрижка', price=1800, duration=60, description='Тест'))

    def test_session():
        with Session(db_engine) as db:
            yield db

    app.dependency_overrides[session] = test_session
    try:
        with TestClient(app) as client:
            yield client, db_engine
    finally:
        app.dependency_overrides.clear()
        db_engine.dispose()


def book(client):
    date = now().date() + timedelta(days=1)
    url = f'/slots?date={date}'
    slots = client.get(url).json()
    payload = dict(name='Иван', phone='+79990000000', service_id=1, slot_id=slots[0]['id'])
    response = client.post('/bookings', json=payload)
    assert response.status_code == 201
    assert response.json() == {'ok': True}
    assert response.headers['cache-control'] == 'no-store'
    return url, slots, payload


def test_book_move_cancel_without_notifications(site):
    client, db_engine = site
    url, slots, _ = book(client)
    assert client.get('/admin/bookings').status_code == 401
    booking = client.get('/admin/bookings', headers=AUTH).json()[0]
    assert set(booking) == {'id', 'date', 'time', 'name', 'phone', 'service',
                            'duration', 'price', 'status'}
    assert client.get(url).json() == slots[2:]
    assert client.patch('/admin/bookings/1', json={'slot_id': slots[1]['id']},
                        headers=AUTH).is_success
    assert client.get(url).json() == slots[:1] + slots[3:]
    assert client.patch('/admin/bookings/1', json={'slot_id': None}, headers=AUTH).is_success
    assert client.get(url).json() == slots
    assert client.get('/admin/bookings', headers=AUTH).json() == []
    with Session(db_engine) as db:
        assert db.get(Booking, 1).cancelled


def test_failed_booking_and_move_preserve_reservation(site):
    client, db_engine = site
    url, slots, payload = book(client)
    assert client.post('/bookings', json=payload).status_code == 409
    assert client.patch('/admin/slots/' + str(slots[3]['id']),
                        json={'blocked': True}, headers=AUTH).is_success
    assert client.patch('/admin/bookings/1', json={'slot_id': slots[2]['id']},
                        headers=AUTH).status_code == 409
    assert client.get(url).json() == slots[2:3] + slots[4:]
    with Session(db_engine) as db:
        assert db.get(Booking, 1).slot_id == slots[0]['id']
        assert len(db.scalars(select(Booking)).all()) == 1


def test_complete_preserves_reserved_time(site):
    client, _ = site
    url, slots, _ = book(client)
    complete = '/admin/bookings/1/complete'
    assert client.post(complete).status_code == 401
    assert client.post(complete, headers=AUTH).is_success
    assert client.post(complete, headers=AUTH).is_success
    assert client.get('/admin/bookings', headers=AUTH).json() == []
    assert client.get(url).json() == slots[2:]
    assert client.patch('/admin/bookings/1', json={'slot_id': None}, headers=AUTH).status_code == 409
    assert client.patch('/admin/bookings/1', json={'slot_id': slots[2]['id']},
                        headers=AUTH).status_code == 409


def test_delete_service_requires_owner_and_hides_service(site):
    client, db_engine = site
    url = '/admin/services/1'
    assert client.delete(url).status_code == 401
    assert client.delete(url, headers={'X-Admin-Password': 'wrong'}).status_code == 401
    assert len(client.get('/services').json()) == 1
    response = client.delete(url, headers=AUTH)
    assert response.status_code == 204
    assert response.content == b''
    assert response.headers['cache-control'] == 'no-store'
    assert client.get('/services').json() == []
    assert client.delete(url, headers=AUTH).status_code == 204
    assert client.delete('/admin/services/999', headers=AUTH).status_code == 404
    with Session(db_engine) as db:
        assert db.get(Service, 1).deleted
    service = dict(name='Борода', price=900, duration=30, description='Тест')
    assert client.post('/admin/services', headers=AUTH, json=service).is_success
    assert [s['name'] for s in client.get('/services').json()] == ['Борода']


@pytest.mark.parametrize('action', ['move', 'cancel', 'complete'])
def test_deleted_service_preserves_booking_lifecycle(site, action):
    client, db_engine = site
    url, slots, payload = book(client)
    before = client.get('/admin/bookings', headers=AUTH).json()
    assert client.delete('/admin/services/1', headers=AUTH).status_code == 204
    assert client.get('/admin/bookings', headers=AUTH).json() == before
    assert client.get(url).json() == slots[2:]
    assert client.get(url + '&service_id=1').status_code == 404
    assert client.post('/bookings', json={**payload, 'slot_id': slots[2]['id']}).status_code == 404
    assert client.patch('/admin/services/1', headers=AUTH,
                        json=dict(name='Тест', price=1, duration=30, description='Тест')).status_code == 404
    if action == 'move':
        assert client.patch('/admin/bookings/1', headers=AUTH,
                            json={'slot_id': slots[1]['id']}).is_success
        assert client.get(url).json() == slots[:1] + slots[3:]
    elif action == 'cancel':
        assert client.patch('/admin/bookings/1', headers=AUTH, json={'slot_id': None}).is_success
        assert client.get(url).json() == slots
    else:
        assert client.post('/admin/bookings/1/complete', headers=AUTH).is_success
        assert client.get(url).json() == slots[2:]
    with Session(db_engine) as db:
        booking = db.get(Booking, 1)
        assert (booking.service, booking.price, booking.duration) == ('Стрижка', 1800, 60)
