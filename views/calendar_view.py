"""Compatibility alias for the project-structure naming convention.

The reference `Project Structure.txt` names a dedicated `views/calendar_view.py`
("Shared appointment calendar UI"), but the actual working calendar rendering
(`calendar_grid`, `week_calendar`, `month_calendar`, `calendar_nav`) already
lives in `views/components.py` and is imported directly from there by
`admin_portal.py`, `doctor_portal.py` and `appointments_view.py`. Splitting it
out for real would mean touching every one of those call sites for no
behavioural change.

This module re-exports the same functions under the structure's expected
name/location, so `from views.calendar_view import ...` works too, without a
second copy of the calendar-rendering logic to keep in sync. If you want the
calendar code to *actually* live here going forward, move the functions from
components.py into this file and update the three importers — nothing else
needs to change.
"""
from views.components import (  # noqa: F401
    calendar_grid, calendar_nav, month_calendar, week_calendar,
)
