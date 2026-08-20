"""Compatibility alias for the project-structure naming convention.

The reference `Project Structure.txt` names this file `medication_service.py`,
but every view and the real `ai/smartcare_agent.py` you're already running
imports `services.pharmacy_service` directly (that's the module name your
actual working code — including the chatbot's tool calls — was built
against). Renaming the real module would mean also hand-editing every import
across admin_portal.py, doctor_portal.py, pharmacy_view.py, prescribe_view.py
and smartcare_agent.py, which risks silently breaking something that already
works.

This file exists purely so `medication_service.py` is a valid, working import
path too — for structure-naming compliance — without duplicating any logic or
risking the two copies drifting out of sync. Everything is re-exported
directly from pharmacy_service; add new medication logic there, not here.
"""
from services.pharmacy_service import *  # noqa: F401,F403
from services.pharmacy_service import (  # noqa: F401
    FORM_CHOICES, add_category, add_medicine, adjust_stock, delete_medicine,
    get_medicine, list_categories, list_medicines, low_stock_count,
    medicine_photo_bytes, remove_photo, set_photo, update_medicine,
    update_stock,
)
