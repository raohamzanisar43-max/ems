"""HR's monthly report: what each employee's month looked like, attendance and
leaves together. Counts follow the attendance records, so they match the
Attendance page: days up to today only, approved leave as Leave or Short.
"""
import calendar
from collections import Counter
from datetime import date

from django.utils import timezone

from apps.leaves.models import LeaveRequest
from apps.leaves.paid import PaidLeave, leave_dates
from apps.users.models import User

from .missing import expected_employees, missing_rows
from .models import Attendance

Status = Attendance.Status


def _was_employed(user, last):
    return (timezone.localdate(user.date_joined) <= last
            and (user.date_joined_company is None or user.date_joined_company <= last))


def _leave_entry(leave, paid_leave, first, last):
    paid, unpaid = paid_leave.split(leave)
    return {
        "id": leave.id,
        "leave_type": leave.leave_type,
        "status": leave.status,
        "start_date": leave.start_date,
        "end_date": leave.end_date,
        "start_time": leave.start_time,
        "end_time": leave.end_time,
        "reason": leave.reason,
        # A leave can run into another month; paid and unpaid are for all of it.
        "days_in_month": sum(first <= day <= last for day in leave_dates(leave)),
        "paid_days": paid,
        "unpaid_days": unpaid,
    }


def monthly_report(year, month):
    """One entry per employee, by name. People who have left are included for
    the months in which they have records."""
    first = date(year, month, 1)
    last = first.replace(day=calendar.monthrange(year, month)[1])

    rows = [
        *Attendance.objects.filter(date__range=(first, min(last, timezone.localdate()))),
        *missing_rows(User.objects.all(), first, last),
    ]
    rows.sort(key=lambda row: row.date)
    leaves = list(LeaveRequest.objects.filter(
        start_date__lte=last, end_date__gte=first).order_by("start_date", "id"))

    usernames = {record.employee_id: record.employee_username for record in [*rows, *leaves]}
    people = {user.id: user for user in expected_employees(User.objects.all()) if _was_employed(user, last)}
    people.update(User.objects.select_related("department").in_bulk(usernames.keys() - people.keys()))

    report = {}
    for employee_id in people.keys() | usernames.keys():
        user = people.get(employee_id)  # None once the account is deleted
        username = user.username if user else usernames[employee_id]
        report[employee_id] = {
            "employee_id": employee_id,
            "username": username,
            "name": (user and f"{user.first_name} {user.last_name}".strip()) or username,
            "department_name": user.department.name if user and user.department else "",
            "counts": Counter({status: 0 for status in Status.values}),
            "late": [],
            "absent": [],
            "leaves": [],
        }

    for row in rows:
        entry = report[row.employee_id]
        entry["counts"][row.status] += 1
        if row.status == Status.LATE:
            entry["late"].append({"date": row.date, "check_in": row.check_in})
        elif row.status == Status.ABSENT:
            entry["absent"].append(row.date)

    paid_leaves = {employee_id: PaidLeave(employee_id) for employee_id in {leave.employee_id for leave in leaves}}
    for leave in leaves:
        report[leave.employee_id]["leaves"].append(
            _leave_entry(leave, paid_leaves[leave.employee_id], first, last))

    return sorted(report.values(), key=lambda entry: (entry["name"].lower(), entry["employee_id"]))
