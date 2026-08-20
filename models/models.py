"""ORM models for PCMS-HS."""
import datetime as dt

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey, Integer, LargeBinary,
    Numeric, String, Text, Time, UniqueConstraint,
)
from sqlalchemy.dialects.mysql import LONGTEXT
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
    role = Column(String(20), nullable=False, default=ROLE_PATIENT, index=True)
    gender = Column(String(20))
    dob = Column(Date)
    phone = Column(String(30))
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    # Brute-force login protection (Phase: Security/Authentication) — real
    # gap this fixes: login_user() previously allowed unlimited password
    # attempts with zero throttling, on a healthcare application handling
    # sensitive patient data. failed_login_attempts resets to 0 on any
    # successful login; locked_until is set only after repeated failures
    # (see services.auth_service.login_user) and is short (15 minutes) so
    # a legitimate user who forgot their password isn't locked out for
    # long, while still meaningfully slowing a real brute-force attempt.
    failed_login_attempts = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)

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
    qualification = Column(String(120))     # e.g. "MBBS, MD (Cardiology)"
    registration_no = Column(String(60))    # e.g. medical council registration number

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
    scheduled_date = Column(Date, nullable=False, index=True)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time)
    status = Column(String(20), default="booked", index=True)  # booked/completed/cancelled/no_show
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
    strength = Column(String(40))                  # e.g. "500 mg"
    form = Column(String(20), default="tablet")     # tablet/capsule/syrup/cream/injection/drops
    price = Column(Numeric(10, 2), default=0)
    stock_qty = Column(Integer, default=0)
    photo_url = Column(String(255))        # legacy: external/static path, kept for back-compat
    photo_data = Column(LargeBinary)        # real uploaded photo, stored + downscaled in DB
    photo_mime = Column(String(50))

    category = relationship("MedicineCategory", back_populates="medicines")


class Prescription(Base):
    __tablename__ = "prescriptions"

    id = Column(Integer, primary_key=True)
    rx_code = Column(String(20), unique=True, nullable=False)  # e.g. RX-00001
    patient_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    doctor_id = Column(Integer, ForeignKey("doctors.id"), nullable=False)
    diagnosis = Column(String(255))
    advice = Column(Text)                 # diet / follow-up / warnings shown on the report
    valid_until = Column(Date)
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
    qty = Column(Integer, default=0)  # total units dispensed
    instructions = Column(String(120))

    prescription = relationship("Prescription", back_populates="items")
    medicine = relationship("Medicine")


class MedicalReport(Base):
    """A previous medical report/document a patient uploads (PDF or image).
    Text is extracted (PDF text layer or OCR) and optionally summarized by the
    LLM into plain language — both stored so the view / chatbot can reuse them
    without re-processing the file every time."""

    __tablename__ = "medical_reports"

    id = Column(Integer, primary_key=True)
    patient_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    file_name = Column(String(255), nullable=False)
    mime_type = Column(String(80))
    file_data = Column(LargeBinary)          # the raw uploaded file
    extracted_text = Column(Text)            # OCR / PDF text extraction output
    ai_summary = Column(Text)                # plain-language LLM summary
    uploaded_at = Column(DateTime, default=dt.datetime.utcnow)

    patient = relationship("User", foreign_keys=[patient_id])


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    role = Column(String(12))  # user / assistant
    # LONGTEXT, not the generic Text() (which MySQL caps at 65,535 bytes /
    # ~64KB) — real bug this fixes: an OCR result message now embeds the
    # uploaded photo as a base64 data: URI (see
    # services/ocr_service.py's to_medicine_cards) so the image keeps
    # showing on reload, and a single downsized JPEG thumbnail's base64
    # form alone routinely exceeds 64KB, causing a hard
    # "Data too long for column 'content'" crash on every image upload.
    # LONGTEXT raises that ceiling to ~4GB, comfortably covering any
    # realistic message. If you already have an existing database, run
    # `python migrate_widen_chat_content.py` to apply this to a database
    # created before this fix (Base.metadata.create_all() only creates
    # brand-new tables — it never alters an existing column's type).
    content = Column(LONGTEXT)
    created_at = Column(DateTime, default=dt.datetime.utcnow)
