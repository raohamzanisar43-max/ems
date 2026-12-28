"""Shows approved leave in the attendance records.

- Full-day leave: the day is Leave, or Present if the employee came in anyway.
- Short leave: the day is Short, whatever time the employee arrived. A half day
  stays a half day.

`refresh` recomputes the given days from the approved leaves, so it is safe to
repeat. Call it whenever a leave or an attendance record changes.
"""
from django.db import transaction

from apps.leaves.models import LeaveRequest
from apps.users.models import User

from .models import Attendance
from .shift import arrival_status, is_day_off

Status = Attendance.Status
# Statuses that exist only because of an approved leave.
FROM_LEAVE = (Status.LEAVE, Status.SHORT_LEAVE)


def _status_after_check_in(row, full, short):
    if short:
        return row.status if row.status == Status.HALF_DAY else Status.SHORT_LEAVE
    if full:
        return Status.PRESENT if row.status in (*FROM_LEAVE, Status.LATE) else row.status
    return arrival_status(row.check_in, row.check_out) if row.status in FROM_LEAVE else row.status


@transaction.atomic
def refresh(employee_id, days):
    days = {day for day in days if not is_day_off(day)}
    employee = User.objects.filter(id=employee_id).first()
    if not days or employee is None:
        return
    first, last = min(days), max(days)
    leaves = list(LeaveRequest.objects.filter(
        employee_id=employee_id, status=LeaveRequest.Status.APPROVED,
        start_date__lte=last, end_date__gte=first))
    rows = {row.date: row for row in Attendance.objects.select_for_update().filter(
        employee_id=employee_id, date__range=(first, last))}

    new = []
    for day in days:
        is_short = {leave.leave_type == LeaveRequest.LeaveType.SHORT
                    for leave in leaves if leave.start_date <= day <= leave.end_date}
        full, short = False in is_short, True in is_short
        row = rows.get(day)
        if row and row.check_in:
            status = _status_after_check_in(row, full, short)
        elif full or short:
            status = Status.LEAVE if full else Status.SHORT_LEAVE
        else:
            if row and row.status in FROM_LEAVE:
                row.delete()
            continue
        if row is None:
            new.append(Attendance(
                employee_id=employee_id, employee_username=employee.username,
                department_id=employee.department_id, date=day, status=status))
        elif row.status != status:
            row.status = status
            row.save(update_fields=["status"])
    # A check-in at this very moment may have created the row already.
    Attendance.objects.bulk_create(new, ignore_conflicts=True)
