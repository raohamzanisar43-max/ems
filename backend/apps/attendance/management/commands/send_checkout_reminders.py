"""Email employees who checked in today but never checked out.

Meant to run repeatedly (the `scheduler` service in docker-compose.prod.yml
runs it every few minutes). It is idempotent: nothing is sent before
CHECKOUT_REMINDER_TIME (office local time, default 19:00), and each attendance
record is reminded at most once (checkout_reminder_sent_at).

Besides the employee, a summary of everyone who forgot goes to the admin/HR
accounts that have an email address.
"""
import logging
from datetime import datetime

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.attendance.models import Attendance
from apps.users.models import User

logger = logging.getLogger(__name__)


def _email_for(user):
    return (user.email or user.personal_email or "").strip()


class Command(BaseCommand):
    help = "Email employees who checked in today but have not checked out."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true",
                            help="Ignore the reminder time and send now (still once per record).")

    def handle(self, *args, **options):
        import os
        raw = os.getenv("CHECKOUT_REMINDER_TIME", "19:00")
        try:
            remind_at = datetime.strptime(raw, "%H:%M").time()
        except ValueError:
            remind_at = datetime.strptime("19:00", "%H:%M").time()

        now = timezone.localtime(timezone.now())
        if not options["force"] and now.time() < remind_at:
            self.stdout.write(f"Before {remind_at:%H:%M} — nothing to do.")
            return

        pending = Attendance.objects.filter(
            date=now.date(),
            check_in__isnull=False,
            check_out__isnull=True,
            checkout_reminder_sent_at__isnull=True,
        )
        users = User.objects.in_bulk([a.employee_id for a in pending])

        forgot, sent, no_email = [], 0, 0
        for record in pending:
            user = users.get(record.employee_id)
            if user is None or not user.is_active:
                continue
            name = f"{user.first_name} {user.last_name}".strip() or user.username
            to = _email_for(user)
            if not to:
                # Nobody to email — still mark it handled so the admin summary
                # isn't repeated on every run.
                no_email += 1
                forgot.append(name)
                record.checkout_reminder_sent_at = timezone.now()
                record.save(update_fields=["checkout_reminder_sent_at"])
                continue
            check_in = timezone.localtime(record.check_in).strftime("%I:%M %p")
            try:
                send_mail(
                    subject="Reminder: you have not checked out today",
                    message=(
                        f"Hi {name},\n\n"
                        f"You checked in today at {check_in} but have not checked out yet.\n"
                        "Please log in to EMS and check out so your hours are recorded correctly.\n\n"
                        "This is an automated message."
                    ),
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[to],
                    fail_silently=False,
                )
            except Exception:
                logger.exception("Checkout reminder to %s failed", user.username)
                continue
            forgot.append(name)
            record.checkout_reminder_sent_at = timezone.now()
            record.save(update_fields=["checkout_reminder_sent_at"])
            sent += 1

        if forgot:
            admins = {
                _email_for(u)
                for u in User.objects.filter(role__in=[User.Role.ADMIN, User.Role.HR], is_active=True)
                if _email_for(u)
            }
            if admins:
                try:
                    send_mail(
                        subject=f"{len(forgot)} employee(s) did not check out on {now:%d %b %Y}",
                        message="These employees checked in but have not checked out:\n\n"
                                + "\n".join(f"- {n}" for n in sorted(forgot)),
                        from_email=settings.DEFAULT_FROM_EMAIL,
                        recipient_list=sorted(admins),
                        fail_silently=False,
                    )
                except Exception:
                    logger.exception("Admin checkout summary failed")

        self.stdout.write(f"Reminders sent: {sent}; no email on file: {no_email}.")
