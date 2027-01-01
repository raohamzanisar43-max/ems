"""Paid leave allowances: 1 casual day per calendar month, 10 annual, 12 sick and
10 study days per calendar year (ALLOWANCES). Unused days do not carry over. Days beyond
the allowance, and every other type of full-day leave, are unpaid.

Casual leave is taken one day at a time, once a month.

Short leave (part of one day) is separate: SHORT_LEAVES_PER_MONTH requests of
at least SHORT_LEAVE_MIN_MINUTES each, for as long as the employee asks. It
never counts as a leave day, paid or unpaid.

Nothing is stored. Approved leaves claim the allowance in the order they
were approved; a pending request shows what it would get if approved now.
Saturdays and Sundays are not leave days.
"""
import calendar
from collections import Counter
from datetime import timedelta

from apps.attendance.shift import is_day_off

from .models import LeaveRequest

LeaveType = LeaveRequest.LeaveType

# Leave type: (paid days, per)
ALLOWANCES = {
    LeaveType.CASUAL: (1, "month"),
    LeaveType.ANNUAL: (10, "year"),
    LeaveType.SICK: (12, "year"),
    LeaveType.STUDY: (10, "year"),
}
# Working days in one annual leave request.
ANNUAL_MAX_DAYS = 10
SHORT_LEAVES_PER_MONTH = 3
SHORT_LEAVE_MIN_MINUTES = 30


def leave_dates(leave):
    """Every date of the leave, days off excluded."""
    length = (leave.end_date - leave.start_date).days + 1
    dates = (leave.start_date + timedelta(days=n) for n in range(length))
    return [day for day in dates if not is_day_off(day)]


def _period(leave_type, day):
    """What an allowance is counted over: (type, year) or (type, year, month)."""
    if ALLOWANCES[leave_type][1] == "year":
        return leave_type, day.year
    return leave_type, day.year, day.month


def has_casual_leave(employee_id, date, exclude_id=None):
    """Whether that month's casual leave is taken; a pending one holds its place too."""
    last_day = calendar.monthrange(date.year, date.month)[1]
    return LeaveRequest.objects.filter(
        employee_id=employee_id,
        leave_type=LeaveType.CASUAL,
        start_date__lte=date.replace(day=last_day),
        end_date__gte=date.replace(day=1),
    ).exclude(status=LeaveRequest.Status.REJECTED).exclude(id=exclude_id).exists()


def short_leaves_used(employee_id, date, exclude_id=None):
    """Short leaves in that month; pending ones hold their place too."""
    return LeaveRequest.objects.filter(
        employee_id=employee_id,
        leave_type=LeaveType.SHORT,
        start_date__year=date.year,
        start_date__month=date.month,
    ).exclude(status=LeaveRequest.Status.REJECTED).exclude(id=exclude_id).count()


class PaidLeave:
    """Paid/unpaid split and balances for one employee's leaves."""

    def __init__(self, employee_id):
        self.taken = Counter()  # every approved day, also beyond the allowance
        self.used = Counter()  # the paid ones
        self.paid_days = {}
        approved = LeaveRequest.objects.filter(
            employee_id=employee_id, status=LeaveRequest.Status.APPROVED
        ).order_by("reviewed_at", "id")
        for leave in approved:
            claimed = self._available(leave)
            self.taken.update(self._days(leave))
            self.used.update(claimed)
            self.paid_days[leave.id] = sum(claimed.values())

    @staticmethod
    def _days(leave):
        """Counter {period: days of this leave}; empty for types without allowance."""
        if leave.leave_type not in ALLOWANCES:
            return Counter()
        return Counter(_period(leave.leave_type, day) for day in leave_dates(leave))

    def _available(self, leave):
        return Counter({
            period: min(days, ALLOWANCES[leave.leave_type][0] - self.used[period])
            for period, days in self._days(leave).items()
        })

    def split(self, leave):
        """(paid days, unpaid days) of this leave; rejected and
        short leaves have neither."""
        if (leave.status == LeaveRequest.Status.REJECTED
                or leave.leave_type == LeaveType.SHORT):
            return 0, 0
        paid = self.paid_days.get(leave.id)
        if paid is None:
            paid = sum(self._available(leave).values())
        return paid, len(leave_dates(leave)) - paid

    def balance(self, leave_type, date):
        """Approved days so far and paid days left in the month or year of `date`."""
        if leave_type not in ALLOWANCES:
            return None
        allowed, per = ALLOWANCES[leave_type]
        period = _period(leave_type, date)
        return {
            "leave_type": leave_type, "per": per, "allowed": allowed,
            "taken": self.taken[period], "remaining": allowed - self.used[period],
            "taken_this_year": sum(
                days for key, days in self.taken.items() if key[:2] == (leave_type, date.year)),
        }
