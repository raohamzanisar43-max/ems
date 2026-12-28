"""Attendance alerts, run every minute by `send_attendance_alerts`.

- 11:00: everyone who has not checked in.
- Every 15 minutes from 17:45 to 20:00: everyone still checked in.
- Once an employee has worked a full day (never before the office closes): a
  reminder to that employee only.
- Every 15 minutes from 17:30 until they check out (or the day ends): an email
  and a WhatsApp message to each employee still checked in, at the address and
  number in their account.

HR gets the full list each time, by WhatsApp, email and EMS notification.
Each employee and their reporting manager get one EMS alert a day per kind.
AttendanceAlert rows make every step safe to repeat.
"""
import logging
from datetime import time

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.leaves.models import LeaveRequest
from apps.notifications import whatsapp
from apps.notifications.models import Notification
from apps.users.line_managers import managers_of
from apps.users.models import User

from .missing import expected_employees
from .models import Attendance, AttendanceAlert
from .shift import FULL_DAY, is_day_off
from .shift import SHIFT_END as CHECK_OUT_DUE

logger = logging.getLogger(__name__)

CHECK_IN_ALERT = time(11, 0)
FIRST_CHECK_OUT_ALERT = time(17, 45)
LAST_CHECK_OUT_ALERT = time(20, 0)
INTERVAL_MINUTES = 15
MAX_ATTEMPTS = 5
# Long lists are split over several WhatsApp messages.
MAX_NAMES_LENGTH = 700

Kind = AttendanceAlert.Kind


def display_name(user):
    return f"{user.first_name} {user.last_name}".strip() or user.username


def label(user):
    return f"{display_name(user)} ({user.department.name})" if user.department else display_name(user)


def current_slot(now):
    """Start of the 15 minutes `now` falls in."""
    return time(now.hour, now.minute - now.minute % INTERVAL_MINUTES)


def current_check_out_slot(now):
    """The current slot, or None outside HR's alert window."""
    slot = current_slot(now)
    return slot if FIRST_CHECK_OUT_ALERT <= slot <= LAST_CHECK_OUT_ALERT else None


def active_users():
    return (
        User.objects.filter(is_active=True, is_active_employee=True)
        .select_related("department", "reporting_manager")
        .order_by("department__name", "first_name", "username")
    )


def not_checked_in(now):
    today = now.date()
    if is_day_off(today):
        return []
    # A Short row exists before the employee arrives, so it needs a check-in.
    recorded = Attendance.objects.filter(date=today).exclude(
        status=Attendance.Status.SHORT_LEAVE, check_in__isnull=True).values("employee_id")
    # A short leave only excuses people until it ends.
    short_leave_over = Q(leave_type=LeaveRequest.LeaveType.SHORT) & (
        Q(start_time__gt=now.time()) | Q(end_time__lte=now.time()))
    on_leave = LeaveRequest.objects.filter(
        status=LeaveRequest.Status.APPROVED, start_date__lte=today, end_date__gte=today
    ).exclude(short_leave_over).values("employee_id")
    return list(
        expected_employees(active_users())
        .exclude(id__in=recorded)
        .exclude(id__in=on_leave)
    )


def not_checked_out(today):
    still_in = Attendance.objects.filter(
        date=today, check_in__isnull=False, check_out__isnull=True
    ).values("employee_id")
    return list(active_users().filter(id__in=still_in))


def notify_once(today, kind, slot, key, messages):
    """Create EMS notifications ({user_id: message}) unless `key` was already
    handled for this slot."""
    with transaction.atomic():
        _, created = AttendanceAlert.objects.get_or_create(
            date=today, kind=kind, slot=slot, recipient=key,
            defaults={"sent_at": timezone.now()},
        )
        if created:
            Notification.objects.bulk_create(
                Notification(recipient_id=user_id, message=message)
                for user_id, message in messages.items()
            )


def alert_employees(today, kind, pending):
    """One EMS alert a day per kind for each employee and their manager."""
    if kind == Kind.CHECK_IN:
        slot, action, own = CHECK_IN_ALERT, "checked in", "Please check in, or tell HR if you are away."
    else:
        slot, action, own = CHECK_OUT_DUE, "checked out", "Please check out before you leave."
    for user in pending:
        messages = {
            manager_id: f"{label(user)} has not {action} yet today."
            for manager_id in managers_of(user)
        }
        messages[user.id] = f"You have not {action} yet today. {own}"
        notify_once(today, kind, slot, f"user:{user.id}", messages)


def alert_hours_complete(now):
    """Tell each employee, once a day, that their working hours are complete."""
    if now.time() < CHECK_OUT_DUE:
        return
    complete = Attendance.objects.filter(
        date=now.date(), check_in__lte=now - FULL_DAY, check_out__isnull=True
    ).values("employee_id")
    hours = FULL_DAY.seconds // 3600
    for user in active_users().filter(id__in=complete):
        notify_once(now.date(), Kind.CHECK_OUT, CHECK_OUT_DUE, f"hours:{user.id}", {
            user.id: f"Your {hours} working hours are complete. Please check out."})


def email_for(user):
    return (user.email or user.personal_email or "").strip()


def remind_to_check_out(now):
    """An email and a WhatsApp message to each employee's own address and
    number, every slot until they check out."""
    if now.time() < CHECK_OUT_DUE:
        return
    slot = current_slot(now)
    arrivals = dict(Attendance.objects.filter(
        date=now.date(), check_in__isnull=False, check_out__isnull=True
    ).values_list("employee_id", "check_in"))
    whatsapp_ready = whatsapp.is_configured()
    for user in active_users().filter(id__in=arrivals):
        name = display_name(user)
        arrived = f"{timezone.localtime(arrivals[user.id]):%I:%M %p}"
        address = email_for(user)
        number = whatsapp.normalize_number(user.phone)
        if address:
            deliver(now.date(), Kind.CHECK_OUT, slot, f"own-email:{user.id}", lambda: send_plain_email(
                address, "Reminder: you have not checked out today",
                f"Hi {name},\n\n"
                f"You checked in today at {arrived} but have not checked out yet.\n"
                "Please log in to EMS and check out so your hours are recorded correctly.\n\n"
                "This is an automated message from EMS."))
        if whatsapp_ready and whatsapp.is_complete(number):
            deliver(now.date(), Kind.CHECK_OUT, slot, f"own-whatsapp:{user.id}",
                    lambda: whatsapp.send_template(number, [name, arrived], "employee_template_name"))


def split_names(names):
    chunks = [""]
    for name in names:
        joined = f"{chunks[-1]}, {name}" if chunks[-1] else name
        if chunks[-1] and len(joined) > MAX_NAMES_LENGTH:
            chunks.append(name)
        else:
            chunks[-1] = joined
    return chunks


def deliver(today, kind, slot, recipient, send):
    """Call `send` until it returns True, once per run and MAX_ATTEMPTS at most."""
    alert, _ = AttendanceAlert.objects.get_or_create(
        date=today, kind=kind, slot=slot, recipient=recipient)
    if alert.sent_at or alert.attempts >= MAX_ATTEMPTS:
        return
    AttendanceAlert.objects.filter(pk=alert.pk).update(attempts=F("attempts") + 1)
    if send():
        AttendanceAlert.objects.filter(pk=alert.pk).update(sent_at=timezone.now())


def send_whatsapp(number, title, names):
    return all(
        whatsapp.send_template(number, [title, len(names), chunk])
        for chunk in split_names(names)
    )


def send_plain_email(address, subject, message):
    try:
        send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [address])
    except Exception:
        logger.exception("Attendance email failed: %s", subject)
        return False
    return True


def send_email(address, title, names):
    return send_plain_email(
        address, f"{title}: {len(names)} employee(s)",
        f"{title}:\n\n" + "\n".join(f"- {name}" for name in names)
        + "\n\nThis is an automated message from EMS.")


def alert_hr(now, kind, slot, pending):
    """The full list to HR for this slot: EMS notification, email, WhatsApp."""
    today = now.date()
    action = "Not checked in" if kind == Kind.CHECK_IN else "Not checked out"
    title = f"{action} as of {now:%I:%M %p, %d %b %Y}"
    names = [label(user) for user in pending]
    hr_users = list(User.objects.filter(role=User.Role.HR, is_active=True))

    notify_once(today, kind, slot, "hr", {
        hr.id: f"{title} ({len(names)}): {', '.join(names)}" for hr in hr_users})
    for hr in hr_users:
        address = email_for(hr)
        if address:
            deliver(today, kind, slot, f"email:{hr.id}",
                    lambda: send_email(address, title, names))
    if whatsapp.is_configured():
        for number in whatsapp.hr_numbers():
            deliver(today, kind, slot, f"whatsapp:{number}",
                    lambda: send_whatsapp(number, title, names))


def run(now=None):
    now = timezone.localtime(now)
    alert_hours_complete(now)
    alert_missing(now)
    remind_to_check_out(now)


def alert_missing(now):
    today = now.date()
    if CHECK_IN_ALERT <= now.time() < CHECK_OUT_DUE:
        kind, slot, pending = Kind.CHECK_IN, CHECK_IN_ALERT, not_checked_in(now)
    else:
        slot = current_check_out_slot(now)
        if slot is None:
            return
        kind, pending = Kind.CHECK_OUT, not_checked_out(today)
    if pending:
        alert_employees(today, kind, pending)
        alert_hr(now, kind, slot, pending)
