import os
import re
import secrets
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from database import Booking, Service, Slot, session

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=os.getenv('CORS_ORIGINS', '').split(','),
                   allow_methods=['GET', 'POST', 'PATCH', 'DELETE'],
                   allow_headers=['Content-Type', 'X-Admin-Password'])
for folder in ('assets', 'styles', 'scripts'):
    app.mount('/' + folder, StaticFiles(directory=folder))


@app.get('/')
def home():
    return FileResponse('index.html')


@app.get('/admin')
def admin_page():
    return FileResponse('admin.html')


@app.get('/manifest.json')
def manifest():
    return FileResponse('manifest.json')


@app.get('/sw.js')
def worker():
    return FileResponse('sw.js', media_type='application/javascript')


def owner(response: Response, x_admin_password: str = Header('')):
    password = os.getenv('ADMIN_PASSWORD')
    if not password or not secrets.compare_digest(password.encode(), x_admin_password.encode('latin1')):
        raise HTTPException(401, 'Проверьте пароль владельца.')
    response.headers['Cache-Control'] = 'no-store'


admin = APIRouter(prefix='/admin', dependencies=[Depends(owner)])


class ServiceData(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    price: int = Field(ge=0, le=1000000)
    duration: int = Field(ge=1, le=660)
    description: str = Field(min_length=1, max_length=300)


class NewBooking(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    phone: str = Field(max_length=32)
    service_id: int
    slot_id: int
    price: int | None = None
    duration: int | None = None

    @field_validator('phone')
    @classmethod
    def validate_phone(cls, value):
        phone = re.sub(r'[ ()-]', '', value)
        if not re.fullmatch(r'[+]?[0-9]{10,15}', phone):
            raise ValueError('Неверный номер телефона')
        return phone


class Change(BaseModel):
    slot_id: int | None  # null cancels the appointment


class Block(BaseModel):
    blocked: bool


def now():
    return datetime.now(ZoneInfo('Europe/Moscow')).replace(tzinfo=None)


def require(item):
    if item is None:
        raise HTTPException(404, 'Данные не найдены. Обновите страницу.')
    return item


def active_service(db, service_id, **options):
    service = require(db.get(Service, service_id, **options))
    return require(None if service.deleted else service)


def schedule(db, day, lock=False):
    if not now().date() <= day <= now().date() + timedelta(days=60):
        raise HTTPException(400, 'Выберите дату в ближайшие 60 дней.')
    query = select(Slot).where(Slot.date == day).order_by(Slot.time)
    if not db.scalar(select(Slot.id).where(Slot.date == day).limit(1)):
        rows = [dict(date=day, time=time(i // 2, i % 2 * 30)) for i in range(20, 42)]
        db.execute(insert(Slot).values(rows).on_conflict_do_nothing())
        if not lock:
            db.commit()
    return db.scalars(query.with_for_update() if lock else query).all()


def available(slots, minutes, current=None):
    size = (minutes + 29) // 30
    instant = now()
    for i, slot in enumerate(slots):
        window = slots[i:i + size]
        if (len(window) == size and datetime.combine(slot.date, slot.time) > instant
                and all(not s.blocked and (not s.busy or s.booking_id == current) for s in window)):
            yield window


def reserve(db, booking, target):
    day = require(db.get(Slot, target)).date
    slots = schedule(db, day, lock=True)
    window = next((w for w in available(slots, booking.duration, booking.id)
                   if w[0].id == target), None)
    if not window:
        raise HTTPException(409, 'Время недоступно. Выберите другой слот.')
    booking.slot_id = target
    db.add(booking)
    db.flush()
    for slot in window:
        slot.booking_id = booking.id
        slot.busy = True


@app.get('/services')
def services(db: Session = Depends(session)):
    return db.scalars(select(Service).where(Service.deleted.is_(False)).order_by(Service.id)).all()


@app.get('/slots')
def free_slots(date: date, service_id: int | None = None, db: Session = Depends(session)):
    duration = active_service(db, service_id).duration if service_id is not None else 30
    return [dict(id=w[0].id, time=w[0].time) for w in available(schedule(db, date), duration)]


@app.post('/bookings', status_code=201)
def book(data: NewBooking, response: Response, db: Session = Depends(session)):
    response.headers['Cache-Control'] = 'no-store'
    service = active_service(db, data.service_id, with_for_update={'read': True})
    if data.price not in (None, service.price) or data.duration not in (None, service.duration):
        raise HTTPException(409, 'Условия изменились. Обновите страницу и проверьте цену и время.')
    booking = Booking(name=data.name, phone=data.phone, service_id=service.id,
                      service=service.name, price=service.price, duration=service.duration)
    reserve(db, booking, data.slot_id)
    db.commit()
    return {'ok': True}


@admin.post('/services')
def add_service(data: ServiceData, db: Session = Depends(session)):
    db.add(Service(**data.model_dump()))
    db.commit()


@admin.patch('/services/{service_id}')
def edit_service(service_id: int, data: ServiceData, db: Session = Depends(session)):
    service = active_service(db, service_id, with_for_update=True)
    for key, value in data.model_dump().items():
        setattr(service, key, value)
    db.commit()


@admin.delete('/services/{service_id}', status_code=204)
def delete_service(service_id: int, db: Session = Depends(session)):
    # Retain the foreign key and booking snapshots, including upcoming visits.
    service = require(db.get(Service, service_id, with_for_update=True))
    service.deleted = True
    db.commit()


@admin.get('/bookings')
def bookings(db: Session = Depends(session)):
    rows = db.execute(select(Booking, Slot).join(Slot, Booking.slot_id == Slot.id)
                      .where(Booking.cancelled.is_(False), Booking.completed.is_(False))
                      .order_by(Slot.date, Slot.time))
    return [dict(id=b.id, date=s.date, time=s.time, name=b.name, phone=b.phone,
                 service=b.service, duration=b.duration, price=b.price,
                 status='Подтверждена') for b, s in rows]


@admin.post('/bookings/{booking_id}/complete')
def complete(booking_id: int, db: Session = Depends(session)):
    booking = require(db.get(Booking, booking_id, with_for_update=True))
    if booking.cancelled:
        raise HTTPException(409, 'Запись уже отменена.')
    booking.completed = True
    db.commit()


@admin.patch('/bookings/{booking_id}')
def change(booking_id: int, data: Change, db: Session = Depends(session)):
    booking = require(db.get(Booking, booking_id, with_for_update=True))
    if booking.cancelled:
        raise HTTPException(409, 'Запись уже отменена.')
    if booking.completed:
        raise HTTPException(409, 'Запись уже выполнена.')
    # Lock both days chronologically before moving, including overlapping intervals.
    previous = db.get(Slot, booking.slot_id)
    days = {previous.date}
    if data.slot_id is not None:
        days.add(require(db.get(Slot, data.slot_id)).date)
    rows = db.scalars(select(Slot).where(Slot.date.in_(days)).order_by(Slot.date, Slot.time)
                      .with_for_update().execution_options(populate_existing=True)).all()
    for s in rows:
        if s.booking_id == booking.id:
            s.busy = False
            s.booking_id = None
    if data.slot_id is None:
        booking.cancelled = True
    else:
        reserve(db, booking, data.slot_id)
    db.commit()


@admin.get('/slots')
def slots(date: date, moving: int | None = None, db: Session = Depends(session)):
    rows = schedule(db, date)
    if moving is not None:
        booking = require(db.get(Booking, moving))
        return [w[0] for w in available(rows, booking.duration, moving) if w[0].id != booking.slot_id]
    return rows


@admin.patch('/slots/{slot_id}')
def block(slot_id: int, data: Block, db: Session = Depends(session)):
    row = require(db.get(Slot, slot_id, with_for_update=True))
    if row.busy:
        raise HTTPException(409, 'Сначала перенесите или отмените запись.')
    row.blocked = data.blocked
    db.commit()


app.include_router(admin)
