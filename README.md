````markdown
# 🩺 PCMS-HS

## Patient Care Management System - Healthcare Services

A healthcare management platform built with **Streamlit, MySQL (SQLAlchemy), and Groq/LangChain**, featuring role-based dashboards for Patients, Doctors, and Admins, an AI chatbot with real database tool-calling, PaddleOCR-based document extraction, and a voice assistant.

---

## Project Overview

PCMS-HS digitizes the day-to-day operations of a small clinic — patient registration, doctor scheduling, appointment booking, e-prescriptions, pharmacy stock, and medical record management — in one role-based web application.

The system is enhanced with **SmartCare AI**, which can answer questions using authorized database and healthcare-knowledge tools.

---

## Problem Statement

Small clinics often rely on registers, spreadsheets, or disconnected tools to manage patients, doctors, and appointments. This can lead to double-bookings, lost records, and a lack of centralized information.

Patients may also have difficulty checking doctor availability, tracking their health information, or getting quick answers without contacting the clinic.

---

## Objectives

- Provide one system for registration, scheduling, prescriptions, and pharmacy management.
- Enforce role-based access for Patients, Doctors, and Admins.
- Provide database-backed answers through a conversational AI assistant.
- Reduce manual data entry using OCR for documents and medicine-related information.
- Provide voice-based interaction for common queries and workflows.

---

## Key Features

- Secure registration and login with bcrypt password hashing.
- Role-based dashboards for Patients, Doctors, and Admins.
- Doctor scheduling and appointment booking with availability checks.
- Double-booking prevention and appointment status tracking.
- E-prescriptions with PDF generation.
- Medicine catalog and pharmacy stock management.
- Patient vitals and medical record management.
- Medical report upload and text extraction.
- **SmartCare AI** — Groq-powered chatbot with role-scoped tool calling.
- **RAG** for healthcare knowledge queries.
- **PaddleOCR** for image/PDF text extraction and structured information.
- **Voice Assistant** with speech-to-text and text-to-speech.
- Multilingual voice interaction.
- Automated doctor-credential emails through SMTP.
- Database-driven admin analytics.

---

## User Roles

| Role | Capabilities |
|------|--------------|
| **Patient** | Register, book/cancel appointments, view prescriptions and records, browse pharmacy, use SmartCare AI and Voice Assistant |
| **Doctor** | Manage schedule, view and update appointments, write e-prescriptions, view authorized patient information |
| **Admin** | Create doctors, manage specialties and pharmacy stock, manage appointments, maintain records, view clinic-wide analytics |

---

## Technologies Used

| Area | Technology |
|------|------------|
| **Frontend / App** | Streamlit |
| **Database** | MySQL |
| **ORM** | SQLAlchemy |
| **AI / LLM** | Groq + LangChain |
| **RAG** | ChromaDB + sentence-transformers |
| **OCR** | PaddleOCR / PaddlePaddle |
| **PDF Generation** | ReportLab |
| **Voice STT** | Groq Whisper |
| **Voice TTS** | Browser Web Speech API |
| **Authentication** | bcrypt |
| **Analytics** | Plotly |

---

## SmartCare AI

SmartCare AI combines an LLM with role-specific tools and the application's existing data.

### Tool-Calling Flow

```text
User
  ↓
SmartCare AI
  ↓
Role-based Tool Selection
  ↓
Authorized Python Service
  ↓
SQLAlchemy ORM / RAG
  ↓
Real Result
  ↓
AI Response
````

The AI does not directly access the database or generate SQL queries.

Different tools are provided according to the authenticated user's role. Patient-specific tools are bound to the logged-in patient, while administrative tools provide only the information permitted for the Admin role.

For appointment booking, the AI can guide the user through available slots, while the final booking is handled by the application's validated booking workflow.

---

## OCR & Medical Documents

PCMS-HS supports image and PDF extraction using PaddleOCR.

```text
Image / PDF
    ↓
PaddleOCR
    ↓
Extracted Text
    ↓
Structured Information
    ↓
SmartCare AI
    ↓
Explanation / Answer
```

The extracted text can then be used by SmartCare AI for follow-up questions and explanations.

---

## Appointment Management

Patients can:

* Select a specialty and doctor.
* Choose a date.
* View available time slots.
* Book appointments.
* Cancel appointments.
* View appointments using calendar views.

The system validates availability and prevents duplicate bookings.

---

## Pharmacy & E-Prescriptions

The pharmacy module provides:

* Medicine catalog
* Medicine search and categories
* Stock management
* Medicine images
* Prescription management
* Dosage and quantity information
* Prescription advice
* Downloadable PDF prescriptions

Doctors select medicines from the existing catalog when creating prescriptions.

---

## Analytics

The Admin and Doctor dashboards provide database-driven analytics, including:

* Appointments per day
* Appointment status
* Appointments by specialty
* Doctor workload
* Busiest doctors
* Weekly appointment patterns

---

## Security

* Passwords are protected using bcrypt hashing.
* Role-based access controls application features.
* Patient-specific chatbot tools are bound to the authenticated patient.
* Database operations use SQLAlchemy ORM.
* Chatbot tools do not execute raw SQL.
* Sensitive configuration is stored using environment variables.
* `.env` is excluded from Git.
* Appointment conflicts are protected at the database/application level.
* AI does not directly write to the database.

---

## Project Workflow

```text
User logs in
      ↓
Role-based dashboard loads
      ↓
Patient / Doctor / Admin performs an action
      ↓
Action is validated
      ↓
Data is persisted to MySQL
      ↓
SmartCare AI can use authorized tools
      ↓
Real database/RAG result
      ↓
Natural-language response
```

---

## Milestones

### Milestone 1 — Foundation

* Authentication
* Role-based access control
* Core database schema
* Patient, Doctor, and Admin dashboards

### Milestone 2 — Clinic Operations

* Doctor scheduling
* Appointment booking
* Availability checks
* Calendar views
* Analytics

### Milestone 3 — Pharmacy & Records

* Medicine catalog and stock control
* E-prescriptions
* PDF prescription generation
* Medical report uploads
* Medical report text extraction

### Milestone 4 — AI & Intelligent Services

* SmartCare AI chatbot
* Role-scoped tool calling
* RAG-based healthcare knowledge
* PaddleOCR document extraction
* Voice assistant
* Automated doctor-credential emails

---

## Project Structure

```text
Patient_Care_Systems/
│
├── ai/                  # SmartCare AI, RAG and booking logic
├── core/                # Configuration, database and security
├── models/              # SQLAlchemy database models
├── services/            # Application business logic
├── views/               # Streamlit UI and role-based portals
├── assets/              # CSS and medicine images
│
├── app.py               # Main Streamlit application
├── seed_data.py         # Database initialization and sample data
├── requirements.txt     # Python dependencies
├── .env.example         # Environment variable template
├── .gitignore           # Git exclusions
└── README.md            # Project documentation
```

---

## How to Run

### 1. Create the Database

```bash
mysql -u root -p -e "CREATE DATABASE patient_care_db CHARACTER SET utf8mb4;"
```

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

**Linux / macOS**

```bash
source .venv/bin/activate
```

**Windows**

```bash
.venv\Scripts\activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Copy `.env.example` to `.env` and configure the required database and API settings.

**Linux / macOS**

```bash
cp .env.example .env
```

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
```

### 5. Create Tables and Seed Data

```bash
python seed_data.py
```

### 6. Run the Application

```bash
streamlit run app.py
```

---

## Future Scope

* Real-time SMS/push appointment reminders
* Insurance and billing integration
* Native mobile application
* Expanded multilingual voice support
* Telemedicine and video consultation

```
```
