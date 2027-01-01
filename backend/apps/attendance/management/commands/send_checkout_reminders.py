"""Email the admins a summary of who checked in today but never checked out.

Runs every minute (the `scheduler` service in docker-compose.prod.yml) and is
idempotent: nothing is sent before CHECKOUT_REMINDER_TIME (office local time,
default 19:00), and each attendance record is reported at most once
(checkout_reminder_sent_at). The employees themselves and HR are told by
send_attendance_alerts.
"""
import logging
import os
from datetime import datetime, time

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.attendance.alerts import active_users, display_name, email_for
from apps.attendance.models import Attendance
from apps.users.models import User

logger = logging.getLogger(__name__)


def summary_time():
    try:
        return datetime.strptime(os.getenv("CHECKOUT_REMINDER_TIME", ""), "%H:%M").time()
    except ValueError:
        return time(19, 0)


class Command(BaseCommand):
    help = "Email the admins who checked in today but has not checked out."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true",
                            help="Ignore the summary time and send now (still once per record).")

    def handle(self, *args, **options):
        now = timezone.localtime(timezone.now())
        if not options["force"] and now.time() < summary_time():
            self.stdout.write(f"Before {summary_time():%H:%M} — nothing to do.")
            return

        pending = Attendance.objects.filter(
            date=now.date(),
            check_in__isnull=False,
            check_out__isnull=True,
            checkout_reminder_sent_at__isnull=True,
        )
        forgot = list(active_users().filter(id__in=pending.values("employee_id")))
        admins = {email_for(u) for u in User.objects.filter(role=User.Role.ADMIN, is_active=True)} - {""}
        if not forgot or not admins:
            return
        try:
            send_mail(
                subject=f"{len(forgot)} employee(s) did not check out on {now:%d %b %Y}",
                message="These employees checked in but have not checked out:\n\n"
                        + "\n".join(f"- {name}" for name in sorted(map(display_name, forgot))),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=sorted(admins),
            )
        except Exception:
            logger.exception("Admin checkout summary failed")
            return
        pending.filter(employee_id__in=[u.id for u in forgot]).update(checkout_reminder_sent_at=now)
        self.stdout.write(f"Reported {len(forgot)} employee(s) to the admins.")
