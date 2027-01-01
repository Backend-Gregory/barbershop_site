import os
from dotenv import load_dotenv
from sqlalchemy import (Boolean, Column, Date, ForeignKey, Integer, String, Time,
                        UniqueConstraint, create_engine, false)
from sqlalchemy.orm import DeclarativeBase, Session

load_dotenv()
engine = create_engine(os.environ['DATABASE_URL'], pool_pre_ping=True)


def session():
    with Session(engine) as db:
        yield db


class Base(DeclarativeBase):
    pass


class Service(Base):
    __tablename__ = 'services'
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    price = Column(Integer, nullable=False)
    duration = Column(Integer, nullable=False)
    description = Column(String(300), nullable=False)
    deleted = Column(Boolean, nullable=False, server_default=false())


class Slot(Base):
    __tablename__ = 'slots'
    __table_args__ = (UniqueConstraint('date', 'time'),)
    id = Column(Integer, primary_key=True)
    date = Column(Date, nullable=False)
    time = Column(Time, nullable=False)
    busy = Column(Boolean, nullable=False, server_default=false())
    blocked = Column(Boolean, nullable=False, server_default=false())
    booking_id = Column(ForeignKey('bookings.id', name='slot_booking', use_alter=True), index=True)


class Booking(Base):
    __tablename__ = 'bookings'
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    phone = Column(String(16), nullable=False)
    service_id = Column(ForeignKey('services.id'), nullable=False)
    slot_id = Column(ForeignKey('slots.id'), nullable=False)
    service = Column(String(80), nullable=False)
    price = Column(Integer, nullable=False)
    duration = Column(Integer, nullable=False)
    cancelled = Column(Boolean, nullable=False, server_default=false())
    completed = Column(Boolean, nullable=False, server_default=false())
