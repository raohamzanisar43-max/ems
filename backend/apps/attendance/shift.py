"""Office days and hours (local time, see TIME_ZONE in settings)."""
from datetime import time, timedelta

from django.utils import timezone

from .models import Attendance

SHIFT_START = time(9, 30)
SHIFT_END = time(17, 30)
# Employees are marked Late only after this time, unless they still work FULL_DAY.
LATE_AFTER = time(10, 30)
FULL_DAY = timedelta(hours=8)
# Same rule in frontend/src/pages/Attendance.jsx (isWeeklyOff).
SATURDAY, SUNDAY = 5, 6


def is_day_off(day):
    return day.weekday() in (SATURDAY, SUNDAY)


def worked_full_day(check_in, check_out):
    return bool(check_in and check_out and check_out - check_in >= FULL_DAY)


def arrival_status(check_in, check_out=None):
    late = (timezone.localtime(check_in).time() > LATE_AFTER
            and not worked_full_day(check_in, check_out))
    return Attendance.Status.LATE if late else Attendance.Status.PRESENT
