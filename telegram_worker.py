"""Run one worker: python -m telegram_worker. No public webhook is required."""
import logging
import os
import re
import time
from datetime import timedelta

from sqlalchemy import exists, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from database import Booking, Slot, TelegramCursor, TelegramMessage, engine
from telegram_api import TelegramError, call
from telegram_notifications import configured, enqueue, token_hash, utcnow, visit_text

logger = logging.getLogger(__name__)


def handle_message(db, message):
    chat = message.get('chat', {})
    chat_id = chat.get('id')
    if chat.get('type') != 'private' or not isinstance(chat_id, int):
        return
    parts = message.get('text', '').split()
    command = parts[0].split('@')[0] if parts else ''
    if command == '/id':
        enqueue(db, chat_id, f'Ваш chat_id: {chat_id}')
    elif command == '/stop':
        db.execute(update(Booking).where(Booking.telegram_chat_id == chat_id)
                   .values(telegram_chat_id=None))
        db.execute(update(TelegramMessage).where(TelegramMessage.chat_id == chat_id,
                                                TelegramMessage.status == 'pending')
                   .values(status='failed'))
        enqueue(db, chat_id, 'Уведомления о ваших записях отключены. Сами записи сохранены.')
    elif command == '/start' and len(parts) == 2 and re.fullmatch(r'[A-Za-z0-9_-]{43}', parts[1]):
        booking = db.scalar(select(Booking).where(Booking.telegram_token_hash == token_hash(parts[1]))
                            .with_for_update())
        if (booking is None or booking.telegram_token_expires_at is None or
                booking.telegram_token_expires_at <= utcnow()):
            enqueue(db, chat_id, 'Ссылка недействительна, уже использована или истекла. Свяжитесь с мастером.')
            return
        booking.telegram_chat_id = chat_id
        booking.telegram_token_hash = None
        booking.telegram_token_expires_at = None
        slot = db.get(Slot, booking.slot_id)
        status = 'отменена' if booking.cancelled else 'выполнена' if booking.completed else 'подтверждена'
        enqueue(db, chat_id, f'Ваша запись №{booking.id} {status}.\n{visit_text(booking, slot)}\n'
                'Уведомления о переносе и отмене подключены. Отключить: /stop')
    else:
        enqueue(db, chat_id, 'Чтобы получать уведомления, откройте ссылку после записи на сайте '
                'и нажмите «Старт». Узнать свой chat_id: /id. Отключить уведомления: /stop.')


def receive_updates(db_engine, token):
    with Session(db_engine) as db:
        db.execute(insert(TelegramCursor).values(id=1, offset=0).on_conflict_do_nothing())
        db.commit()
        offset = db.get(TelegramCursor, 1).offset
    updates = call(token, 'getUpdates', {'offset': offset, 'timeout': 5,
                                        'allowed_updates': ['message']})
    for event in updates:
        with Session(db_engine) as db, db.begin():
            cursor = db.get(TelegramCursor, 1, with_for_update=True)
            if event['update_id'] < cursor.offset:
                continue
            if 'message' in event:
                handle_message(db, event['message'])
            cursor.offset = event['update_id'] + 1


def deliver_messages(db_engine, token):
    earlier = aliased(TelegramMessage)
    for _ in range(20):
        with Session(db_engine) as db, db.begin():
            cursor = db.get(TelegramCursor, 1)
            if cursor is not None and cursor.paused_until is not None and cursor.paused_until > utcnow():
                return
            message = db.scalar(select(TelegramMessage).where(
                TelegramMessage.status == 'pending', TelegramMessage.available_at <= utcnow(),
                ~exists(select(earlier.id).where(earlier.chat_id == TelegramMessage.chat_id,
                                                earlier.status == 'pending',
                                                earlier.id < TelegramMessage.id)))
                .order_by(TelegramMessage.id).with_for_update(skip_locked=True).limit(1))
            if message is None:
                return
            message.attempts += 1
            try:
                call(token, 'sendMessage', {'chat_id': message.chat_id, 'text': message.text})
                message.status = 'sent'
            except TelegramError as error:
                if error.code in (400, 403):
                    message.status = 'failed'
                    if error.code == 403:
                        db.execute(update(Booking).where(Booking.telegram_chat_id == message.chat_id)
                                   .values(telegram_chat_id=None))
                else:
                    delay = min(3600, 5 * 2 ** min(message.attempts, 10))
                    if isinstance(error.retry_after, int):
                        delay = max(delay, min(86400, error.retry_after))
                    message.available_at = utcnow() + timedelta(seconds=delay)
                    if error.code == 429:
                        db.execute(insert(TelegramCursor).values(id=1, offset=0).on_conflict_do_nothing())
                        db.get(TelegramCursor, 1).paused_until = message.available_at
                logger.warning('Telegram delivery unsuccessful, code=%s', error.code)
                if error.code in (401, 409, 429):
                    return


def run():
    if not configured():
        raise SystemExit('Задайте TELEGRAM_BOT_TOKEN и TELEGRAM_BOT_USERNAME в .env.')
    token = os.environ['TELEGRAM_BOT_TOKEN']
    # Hold a dedicated connection so a second worker cannot consume the same updates.
    with engine.connect() as lock:
        if not lock.scalar(text('SELECT pg_try_advisory_lock(719243018)')):
            raise SystemExit('Telegram worker уже запущен для этой базы.')
        lock.commit()
        try:
            while True:
                deliver_messages(engine, token)
                try:
                    receive_updates(engine, token)
                except TelegramError as error:
                    logger.warning('Telegram polling unsuccessful, code=%s', error.code)
                    time.sleep(5)
        finally:
            lock.execute(text('SELECT pg_advisory_unlock(719243018)'))
            lock.commit()


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    try:
        run()
    except KeyboardInterrupt:
        pass
    except SQLAlchemyError:
        logger.error('Ошибка базы данных. Worker остановлен; проверьте подключение и миграции.')
        raise SystemExit(1) from None
