"""Rows for people who did not mark attendance on a working day.

Nothing is stored for such a day, so these are unsaved Attendance objects: Absent
for past days, "Not checked in" for today. Approved leave has its own stored row
(leave_days.py).
"""
from datetime import datetime

from django.utils import timezone

from apps.users.models import User

from .models import Attendance
from .shift import LATE_AFTER, is_day_off

# The shared Admin account is not an employee attendance target. Company
# leadership (CEO, COO, CTO, and other heads) are included like everyone else.
EXEMPT_ROLES = (User.Role.ADMIN,)


def expected_employees(users):
    return (
        users.filter(is_active=True, is_active_employee=True)
        .exclude(role__in=EXEMPT_ROLES)
        .exclude(is_superuser=True)
        .select_related("department")
    )


def _working_days(first, last):
    """Today, and the past days on which anyone at all checked in: there is no
    list of public holidays, and nobody is absent when the office was closed."""
    today = timezone.localdate()
    days = set(Attendance.objects.filter(
        date__range=(first, min(last, today)), check_in__isnull=False
    ).order_by().values_list("date", flat=True).distinct())
    if first <= today <= last:
        days.add(today)
    return [day for day in days if not is_day_off(day)]


def missing_rows(users, first, last):
    """One unsaved row per person in `users` and working day without a record."""
    today = timezone.localdate()
    employees = list(expected_employees(users))
    days = [
        # An account made later in the day was too late to check in.
        (day, timezone.make_aware(datetime.combine(day, LATE_AFTER)))
        for day in _working_days(first, last)
    ]
    recorded = set(Attendance.objects.filter(
        date__range=(first, last)).order_by().values_list("employee_id", "date"))
    rows = []
    for employee in employees:
        name = f"{employee.first_name} {employee.last_name}".strip() or employee.username
        for day, opening in days:
            if (
                (employee.id, day) in recorded
                or employee.date_joined > opening
                or (employee.date_joined_company and employee.date_joined_company > day)
            ):
                continue
            row = Attendance(
                employee_id=employee.id, employee_username=employee.username,
                department_id=employee.department_id, date=day,
                status=Attendance.NOT_CHECKED_IN if day == today else Attendance.Status.ABSENT)
            # The same extras AttendanceViewSet adds to stored rows.
            row.employee_display_name = name
            row.department_name = employee.department.name if employee.department else ""
            rows.append(row)
    return rows
