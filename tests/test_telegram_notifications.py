from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from database import Base, Booking, Service, TelegramCursor, TelegramMessage, session
from main import app, now
from telegram_api import TelegramError
from telegram_notifications import enqueue, token_hash, utcnow
from telegram_worker import deliver_messages, handle_message, receive_updates

AUTH = {'X-Admin-Password': 'testing'}


@pytest.fixture
def telegram_site(monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD', 'testing')
    monkeypatch.setenv('TELEGRAM_BOT_TOKEN', 'test-token-never-sent')
    monkeypatch.setenv('TELEGRAM_BOT_USERNAME', 'test_barber_bot')
    monkeypatch.setenv('TELEGRAM_OWNER_CHAT_ID', '100')
    monkeypatch.setattr('telegram_worker.call', lambda *args: pytest.fail('Unexpected Telegram request'))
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
    slots = client.get(f'/slots?date={date}').json()
    payload = dict(name='Иван', phone='+79990000000', service_id=1, slot_id=slots[0]['id'])
    response = client.post('/bookings', json=payload)
    assert response.status_code == 201
    assert response.headers['cache-control'] == 'no-store'
    return response.json(), slots, payload


def message(text, chat_id=200, chat_type='private'):
    return {'chat': {'id': chat_id, 'type': chat_type}, 'text': text}


def start(db_engine, result, chat_id=200):
    token = parse_qs(urlparse(result['telegram_url']).query)['start'][0]
    with Session(db_engine) as db, db.begin():
        handle_message(db, message('/start ' + token, chat_id))
    return token


def texts(db_engine, chat_id):
    with Session(db_engine) as db:
        return list(db.scalars(select(TelegramMessage.text).where(
            TelegramMessage.chat_id == chat_id).order_by(TelegramMessage.id)))


def test_new_move_cancel_notifications(telegram_site):
    client, db_engine = telegram_site
    result, slots, payload = book(client)
    assert 'Новая запись №1' in texts(db_engine, 100)[0]
    assert 'Иван' in texts(db_engine, 100)[0]
    assert '+79990000000' in texts(db_engine, 100)[0]
    assert texts(db_engine, 200) == []
    assert not client.get('/admin/bookings', headers=AUTH).json()[0]['telegram_connected']
    token = start(db_engine, result)
    with Session(db_engine) as db:
        booking = db.get(Booking, 1)
        assert booking.telegram_chat_id == 200
        assert booking.telegram_token_hash is None
    assert token not in ''.join(texts(db_engine, 100) + texts(db_engine, 200))
    assert client.get('/admin/bookings', headers=AUTH).json()[0]['telegram_connected']
    # A conflict rolls back both the booking and its notification.
    assert client.post('/bookings', json=payload).status_code == 409
    assert len(texts(db_engine, 100)) == 1
    edit = '/admin/bookings/1'
    assert client.patch('/admin/slots/' + str(slots[3]['id']),
                        json={'blocked': True}, headers=AUTH).is_success
    assert client.patch(edit, json={'slot_id': slots[2]['id']}, headers=AUTH).status_code == 409
    assert len(texts(db_engine, 200)) == 1
    assert client.patch(edit, json={'slot_id': slots[1]['id']}, headers=AUTH).is_success
    moved = texts(db_engine, 200)[-1]
    assert 'Было:' in moved and '10:00' in moved and '10:30' in moved
    assert client.patch(edit, json={'slot_id': None}, headers=AUTH).is_success
    assert 'отменена мастером' in texts(db_engine, 200)[-1]
    assert '10:30' in texts(db_engine, 200)[-1]
    assert client.get('/admin/bookings', headers=AUTH).json() == []


def test_one_use_expired_and_private_links(telegram_site):
    client, db_engine = telegram_site
    result, _, _ = book(client)
    token = parse_qs(urlparse(result['telegram_url']).query)['start'][0]
    with Session(db_engine) as db, db.begin():
        assert db.get(Booking, 1).telegram_token_hash == token_hash(token)
        handle_message(db, message('/start ' + token, chat_type='group'))
    assert texts(db_engine, 200) == []
    start(db_engine, result)
    start(db_engine, result, chat_id=300)
    assert 'недействительна' in texts(db_engine, 300)[0]
    with Session(db_engine) as db:
        assert db.get(Booking, 1).telegram_chat_id == 200


def test_expired_link_cannot_subscribe(telegram_site):
    client, db_engine = telegram_site
    result, _, _ = book(client)
    with Session(db_engine) as db, db.begin():
        db.get(Booking, 1).telegram_token_expires_at = utcnow() - timedelta(seconds=1)
    start(db_engine, result)
    assert 'истекла' in texts(db_engine, 200)[0]
    with Session(db_engine) as db:
        assert db.get(Booking, 1).telegram_chat_id is None


def test_late_connection_reports_current_state_and_stop(telegram_site):
    client, db_engine = telegram_site
    result, _, _ = book(client)
    assert client.patch('/admin/bookings/1', json={'slot_id': None}, headers=AUTH).is_success
    start(db_engine, result)
    assert 'отменена' in texts(db_engine, 200)[0]
    with Session(db_engine) as db, db.begin():
        handle_message(db, message('/stop'))
    with Session(db_engine) as db:
        assert db.get(Booking, 1).telegram_chat_id is None
        messages = db.scalars(select(TelegramMessage).where(TelegramMessage.chat_id == 200)
                             .order_by(TelegramMessage.id)).all()
        assert [m.status for m in messages] == ['failed', 'pending']
        assert 'отключены' in messages[-1].text


def test_polling_cursor_survives_restarts(telegram_site, monkeypatch):
    _, db_engine = telegram_site
    events = [{'update_id': 10, 'message': message('/id')}]
    offsets = []

    def fake_call(token, method, payload):
        assert method == 'getUpdates'
        offsets.append(payload['offset'])
        return events

    monkeypatch.setattr('telegram_worker.call', fake_call)
    receive_updates(db_engine, 'unused')
    receive_updates(db_engine, 'unused')
    assert offsets == [0, 11]
    assert texts(db_engine, 200) == ['Ваш chat_id: 200']
    with Session(db_engine) as db:
        assert db.get(TelegramCursor, 1).offset == 11


def test_delivery_retries_without_losing_message(telegram_site, monkeypatch):
    client, db_engine = telegram_site
    book(client)

    def unavailable(*args):
        raise TelegramError(429, retry_after=120)

    monkeypatch.setattr('telegram_worker.call', unavailable)
    deliver_messages(db_engine, 'unused')
    with Session(db_engine) as db, db.begin():
        queued = db.scalar(select(TelegramMessage))
        assert queued.status == 'pending' and queued.attempts == 1
        assert queued.available_at > utcnow() + timedelta(seconds=110)
        queued.available_at = utcnow() - timedelta(seconds=1)
        db.get(TelegramCursor, 1).paused_until = utcnow() - timedelta(seconds=1)
    sent = []
    monkeypatch.setattr('telegram_worker.call', lambda *args: sent.append(args))
    deliver_messages(db_engine, 'unused')
    deliver_messages(db_engine, 'unused')
    assert len(sent) == 1 and sent[0][1] == 'sendMessage'
    with Session(db_engine) as db:
        queued = db.scalar(select(TelegramMessage))
        assert queued.status == 'sent' and queued.attempts == 2


def test_blocked_bot_disables_client_notifications(telegram_site, monkeypatch):
    client, db_engine = telegram_site
    result, _, _ = book(client)
    start(db_engine, result)

    def blocked(token, method, payload):
        if payload['chat_id'] == 200:
            raise TelegramError(403)

    monkeypatch.setattr('telegram_worker.call', blocked)
    deliver_messages(db_engine, 'unused')
    with Session(db_engine) as db:
        assert db.get(Booking, 1).telegram_chat_id is None
        assert db.scalar(select(TelegramMessage.status).where(TelegramMessage.chat_id == 200)) == 'failed'


def test_booking_without_telegram_configuration(telegram_site, monkeypatch):
    client, db_engine = telegram_site
    monkeypatch.delenv('TELEGRAM_BOT_TOKEN')
    result, _, _ = book(client)
    assert result['telegram_url'] is None
    assert texts(db_engine, 100) == []


def test_complete_hides_booking_without_sending_or_reopening_time(telegram_site):
    client, db_engine = telegram_site
    result, slots, _ = book(client)
    start(db_engine, result)
    complete = '/admin/bookings/1/complete'
    assert client.post(complete).status_code == 401
    assert client.post(complete, headers=AUTH).is_success
    assert client.post(complete, headers=AUTH).is_success
    assert client.get('/admin/bookings', headers=AUTH).json() == []
    assert len(texts(db_engine, 200)) == 1
    assert len(texts(db_engine, 100)) == 1
    date = now().date() + timedelta(days=1)
    assert client.get(f'/slots?date={date}').json() == slots[2:]
    assert client.patch('/admin/bookings/1', json={'slot_id': None}, headers=AUTH).status_code == 409


def test_move_without_connected_client_only_notifies_owner(telegram_site):
    client, db_engine = telegram_site
    _, slots, _ = book(client)
    assert client.patch('/admin/bookings/1', json={'slot_id': slots[1]['id']}, headers=AUTH).is_success
    assert client.patch('/admin/bookings/1', json={'slot_id': None}, headers=AUTH).is_success
    with Session(db_engine) as db:
        queued = db.scalars(select(TelegramMessage)).all()
        assert len(queued) == 1 and queued[0].chat_id == 100


def test_retries_preserve_order_for_each_chat(telegram_site, monkeypatch):
    _, db_engine = telegram_site
    with Session(db_engine) as db, db.begin():
        enqueue(db, 200, 'Перенос')
        enqueue(db, 200, 'Отмена')
        enqueue(db, 300, 'Другой клиент')
    delivered = []

    def flaky(token, method, payload):
        if payload['text'] == 'Перенос':
            raise TelegramError(500)
        delivered.append(payload['text'])

    monkeypatch.setattr('telegram_worker.call', flaky)
    deliver_messages(db_engine, 'unused')
    assert delivered == ['Другой клиент']
    with Session(db_engine) as db, db.begin():
        db.scalar(select(TelegramMessage).where(TelegramMessage.text == 'Перенос')
                  ).available_at = utcnow() - timedelta(seconds=1)
    monkeypatch.setattr('telegram_worker.call', lambda token, method, payload: delivered.append(payload['text']))
    deliver_messages(db_engine, 'unused')
    assert delivered == ['Другой клиент', 'Перенос', 'Отмена']


def test_rate_limit_pauses_other_chats_too(telegram_site, monkeypatch):
    _, db_engine = telegram_site
    with Session(db_engine) as db, db.begin():
        enqueue(db, 200, 'Первое сообщение')
        enqueue(db, 300, 'Другой чат')

    def rate_limited(*args):
        raise TelegramError(429, retry_after=120)

    monkeypatch.setattr('telegram_worker.call', rate_limited)
    deliver_messages(db_engine, 'unused')
    sent = []
    monkeypatch.setattr('telegram_worker.call', lambda *args: sent.append(args))
    deliver_messages(db_engine, 'unused')
    assert sent == []
