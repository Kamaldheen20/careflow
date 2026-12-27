"""Relational models shared by SQLite (development) and PostgreSQL (hosting)."""
from datetime import datetime, timezone
from sqlalchemy import String, Integer, Boolean, Date, DateTime, ForeignKey, UniqueConstraint, Index, CheckConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column as col

def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Base(DeclarativeBase): pass

class Branch(Base):
    __tablename__ = "branches"
    id: Mapped[int] = col(primary_key=True)
    code: Mapped[str] = col(String(12), unique=True)
    name: Mapped[str] = col(String(120))
    city: Mapped[str] = col(String(80), default="")
    active: Mapped[bool] = col(Boolean, default=True)

class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("branch_id","code"),)
    id: Mapped[int] = col(primary_key=True)
    branch_id: Mapped[int] = col(ForeignKey("branches.id"), index=True)
    code: Mapped[str] = col(String(12))
    name: Mapped[str] = col(String(100))

class Room(Base):
    __tablename__ = "rooms"
    __table_args__ = (UniqueConstraint("branch_id","code"),)
    id: Mapped[int] = col(primary_key=True)
    branch_id: Mapped[int] = col(ForeignKey("branches.id"), index=True)
    department_id: Mapped[int] = col(ForeignKey("departments.id"))
    code: Mapped[str] = col(String(24))
    name: Mapped[str] = col(String(100))

class Doctor(Base):
    __tablename__ = "doctors"
    __table_args__ = (UniqueConstraint("branch_id","code"),)
    id: Mapped[int] = col(primary_key=True)
    branch_id: Mapped[int] = col(ForeignKey("branches.id"), index=True)
    department_id: Mapped[int] = col(ForeignKey("departments.id"))
    room_id: Mapped[int|None] = col(ForeignKey("rooms.id"), nullable=True)
    code: Mapped[str] = col(String(20))
    name: Mapped[str] = col(String(100))
    specialty: Mapped[str] = col(String(100))
    active: Mapped[bool] = col(Boolean, default=True)

class Schedule(Base):
    __tablename__ = "doctor_schedules"
    __table_args__ = (UniqueConstraint("doctor_id","weekday","start"), CheckConstraint("weekday BETWEEN 1 AND 7"), CheckConstraint("slot BETWEEN 5 AND 120"))
    id: Mapped[int] = col(primary_key=True)
    branch_id: Mapped[int] = col(ForeignKey("branches.id"), index=True)
    doctor_id: Mapped[int] = col(ForeignKey("doctors.id"),index=True)
    weekday: Mapped[int] = col(Integer)
    start: Mapped[str] = col(String(5))
    end: Mapped[str] = col(String(5))
    slot: Mapped[int] = col(Integer)

class Leave(Base):
    __tablename__ = "doctor_leaves"
    __table_args__ = (UniqueConstraint("doctor_id","day"),)
    id: Mapped[int] = col(primary_key=True)
    branch_id: Mapped[int] = col(ForeignKey("branches.id"), index=True)
    doctor_id: Mapped[int] = col(ForeignKey("doctors.id"))
    day: Mapped[object] = col(Date)
    reason: Mapped[str] = col(String(150), default="Unavailable")

class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[int] = col(primary_key=True)
    branch_id: Mapped[int] = col(ForeignKey("branches.id"), index=True)
    mrn: Mapped[str] = col(String(35), unique=True)
    name: Mapped[str] = col(String(120))
    dob: Mapped[object|None] = col(Date, nullable=True)
    gender: Mapped[str] = col(String(15), default="unspecified")
    phone: Mapped[str] = col(String(30), default="")
    city: Mapped[str] = col(String(80), default="")
    created: Mapped[datetime] = col(DateTime, default=now)

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = col(primary_key=True)
    branch_id: Mapped[int|None] = col(ForeignKey("branches.id"), nullable=True,index=True)
    doctor_id: Mapped[int|None] = col(ForeignKey("doctors.id"), nullable=True,unique=True)
    username: Mapped[str] = col(String(50), unique=True)
    name: Mapped[str] = col(String(100))
    password_hash: Mapped[str] = col(String(255))
    role: Mapped[str] = col(String(30))
    active: Mapped[bool] = col(Boolean, default=True)
    version: Mapped[int] = col(Integer, default=1)

class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (Index("ix_appointment_doctor_day","branch_id","doctor_id","day","status"),Index("ix_appointment_patient_day","patient_id","day"))
    id: Mapped[int] = col(primary_key=True)
    branch_id: Mapped[int] = col(ForeignKey("branches.id"), index=True)
    department_id: Mapped[int] = col(ForeignKey("departments.id"))
    doctor_id: Mapped[int] = col(ForeignKey("doctors.id"))
    patient_id: Mapped[int] = col(ForeignKey("patients.id"))
    reference: Mapped[str] = col(String(35), unique=True)
    day: Mapped[object] = col(Date)
    start: Mapped[str] = col(String(5))
    end: Mapped[str] = col(String(5))
    source: Mapped[str] = col(String(15))
    visit: Mapped[str] = col(String(15), default="new")
    status: Mapped[str] = col(String(25), default="booked")
    created: Mapped[datetime] = col(DateTime, default=now)

class Queue(Base):
    __tablename__ = "queue_tokens"
    __table_args__ = (UniqueConstraint("branch_id","department_id","day","number"),Index("ix_queue_doctor_status","branch_id","doctor_id","day","status"))
    id: Mapped[int] = col(primary_key=True)
    branch_id: Mapped[int] = col(ForeignKey("branches.id"),index=True)
    department_id: Mapped[int] = col(ForeignKey("departments.id"))
    doctor_id: Mapped[int] = col(ForeignKey("doctors.id"))
    appointment_id: Mapped[int] = col(ForeignKey("appointments.id"), unique=True)
    day: Mapped[object] = col(Date)
    number: Mapped[int] = col(Integer)
    token: Mapped[str] = col(String(24))
    status: Mapped[str] = col(String(25), default="waiting")
    issued: Mapped[datetime] = col(DateTime,default=now)
    called: Mapped[datetime|None] = col(DateTime, nullable=True)
    started: Mapped[datetime|None] = col(DateTime, nullable=True)
    completed: Mapped[datetime|None] = col(DateTime, nullable=True)

class Audit(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = col(primary_key=True)
    branch_id: Mapped[int] = col(ForeignKey("branches.id"), index=True)
    actor: Mapped[str] = col(String(50))
    action: Mapped[str] = col(String(120))
    reference: Mapped[str] = col(String(100),default="")
    created: Mapped[datetime] = col(DateTime, default=now)

class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    key: Mapped[str] = col(String(64), primary_key=True)
    failures: Mapped[int] = col(Integer, default=0)
    last: Mapped[datetime] = col(DateTime, default=now)
