"""Transactional notification queue and one-use Telegram booking links."""
import hashlib
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from database import TelegramMessage


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def configured():
    username = os.getenv('TELEGRAM_BOT_USERNAME', '').lstrip('@')
    return bool(os.getenv('TELEGRAM_BOT_TOKEN') and
                re.fullmatch(r'[A-Za-z0-9_]{5,32}', username) and username.lower().endswith('bot'))


def connect_link(booking):
    if not configured():
        return None
    token = secrets.token_urlsafe(32)
    booking.telegram_token_hash = token_hash(token)
    booking.telegram_token_expires_at = utcnow() + timedelta(hours=48)
    username = os.environ['TELEGRAM_BOT_USERNAME'].lstrip('@')
    return f'https://t.me/{username}?start={token}'


def enqueue(db, chat_id, text):
    db.add(TelegramMessage(chat_id=chat_id, text=text, available_at=utcnow()))


def visit_text(booking, slot):
    return (f'{booking.service}\n{slot.date:%d.%m.%Y} в {slot.time:%H:%M} (МСК)\n'
            f'{booking.duration} мин · {booking.price} ₽')


def notify_owner(db, booking, slot):
    chat_id = os.getenv('TELEGRAM_OWNER_CHAT_ID', '')
    if configured() and re.fullmatch(r'[0-9]+', chat_id):
        enqueue(db, int(chat_id), f'Новая запись №{booking.id}\n{visit_text(booking, slot)}\n'
                f'Клиент: {booking.name}\nТелефон: {booking.phone}')


def notify_change(db, booking, previous, current=None):
    if booking.telegram_chat_id is None:
        return
    if current is None:
        text = f'Ваша запись №{booking.id} отменена мастером.\n{visit_text(booking, previous)}'
    else:
        text = (f'Мастер перенёс вашу запись №{booking.id}.\n'
                f'Было: {previous.date:%d.%m.%Y} в {previous.time:%H:%M} (МСК)\n'
                f'Новое время:\n{visit_text(booking, current)}')
    enqueue(db, booking.telegram_chat_id, text)
