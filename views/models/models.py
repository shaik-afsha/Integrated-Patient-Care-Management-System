"""ORM models for IPCMS+."""
import datetime as dt

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey, Integer, Numeric, String,
    Text, Time, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from core.database import Base

ROLE_PATIENT = "patient"
ROLE_DOCTOR = "doctor"
ROLE_ADMIN = "admin"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    full_name = Column(String(120), nullable=False)
    email = Column(String(160), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default=ROLE_PATIENT)
    gender = Column(String(20))
    dob = Column(Date)
    phone = Column(String(30))
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    doctor = relationship(
        "Doctor", back_populates="user", uselist=False,
        cascade="all, delete-orphan",
    )


class Specialty(Base):
    __tablename__ = "specialties"

    id = Column(Integer, primary_key=True)
    name = Column(String(80), unique=True, nullable=False)
    description = Column(String(255))
    icon = Column(String(16), default="\U0001FA7A")  # stethoscope

    doctors = relationship("Doctor", back_populates="specialty")


class Doctor(Base):
    __tablename__ = "doctors"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    specialty_id = Column(Integer, ForeignKey("specialties.id"))
    bio = Column(Text)
    experience_years = Column(Integer, default=0)
    consultation_fee = Column(Numeric(10, 2), default=0)
    avatar_url = Column(String(255))

    user = relationship("User", back_populates="doctor")
    specialty = relationship("Specialty", back_populates="doctors")
    slots = relationship(
        "DoctorSlot", back_populates="doctor", cascade="all, delete-orphan",
    )
    appointments = relationship("Appointment", back_populates="doctor")


class DoctorSlot(Base):
    """A recurring weekly availability block for a doctor."""

    __tablename__ = "doctor_slots"

    id = Column(Integer, primary_key=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=False)
    day_of_week = Column(Integer, nullable=False)  # 0=Monday .. 6=Sunday
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    is_active = Column(Boolean, default=True)

    doctor = relationship("Doctor", back_populates="slots")


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True)
    patient_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=False)
    scheduled_date = Column(Date, nullable=False)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time)
    status = Column(String(20), default="booked")  # booked/completed/cancelled/no_show
    reason = Column(String(255))
    source = Column(String(20), default="web")  # web/chatbot
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    patient = relationship("User", foreign_keys=[patient_id])
    doctor = relationship("Doctor", back_populates="appointments")

    # Prevents two patients from taking the same doctor slot.
    __table_args__ = (
        UniqueConstraint(
            "doctor_id", "scheduled_date", "start_time", name="uq_doctor_slot"
        ),
    )


class HealthRecord(Base):
    __tablename__ = "health_records"

    id = Column(Integer, primary_key=True)
    patient_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    recorded_at = Column(DateTime, default=dt.datetime.utcnow)
    heart_rate = Column(Integer)
    blood_pressure = Column(String(20))  # "130/85"
    troponin = Column(Numeric(6, 3))
    ejection_fraction = Column(Integer)
    cardiac_output = Column(Numeric(5, 2))
    pulse_oximetry = Column(Integer)
    ecg_note = Column(String(120))
    diagnosis = Column(String(255))
    notes = Column(Text)
    doctor_id = Column(Integer, ForeignKey("doctors.id"))

    patient = relationship("User", foreign_keys=[patient_id])


class MedicineCategory(Base):
    __tablename__ = "medicine_categories"

    id = Column(Integer, primary_key=True)
    name = Column(String(80), unique=True, nullable=False)

    medicines = relationship("Medicine", back_populates="category")


class Medicine(Base):
    __tablename__ = "medicines"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    category_id = Column(Integer, ForeignKey("medicine_categories.id"))
    description = Column(String(255))
    price = Column(Numeric(10, 2), default=0)
    stock_qty = Column(Integer, default=0)
    photo_url = Column(String(255))

    category = relationship("MedicineCategory", back_populates="medicines")


class Prescription(Base):
    __tablename__ = "prescriptions"

    id = Column(Integer, primary_key=True)
    rx_code = Column(String(20), unique=True, nullable=False)  # e.g. RX-00001
    patient_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=False)
    diagnosis = Column(String(255))
    status = Column(String(20), default="active")  # active/refilled/expired/cancelled
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    patient = relationship("User", foreign_keys=[patient_id])
    doctor = relationship("Doctor")
    items = relationship(
        "PrescriptionItem", back_populates="prescription", cascade="all, delete-orphan",
    )


class PrescriptionItem(Base):
    __tablename__ = "prescription_items"

    id = Column(Integer, primary_key=True)
    prescription_id = Column(Integer, ForeignKey("prescriptions.id"), nullable=False)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False)
    dosage = Column(String(60))       # "1 tablet"
    frequency = Column(String(60))    # "Twice a day"
    duration = Column(String(60))     # "7 days"
    instructions = Column(String(120))

    prescription = relationship("Prescription", back_populates="items")
    medicine = relationship("Medicine")


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    role = Column(String(12))  # user / assistant
    content = Column(Text)
    created_at = Column(DateTime, default=dt.datetime.utcnow)
