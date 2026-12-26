from datetime import datetime
from unittest import mock

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.users.models import User
from .models import Attendance

URL = "/api/attendance/attendance/"


def at(hour, minute):
    return timezone.make_aware(datetime(2026, 1, 12, hour, minute))


class CheckInStatusTests(APITestCase):
    def setUp(self):
        self.emp = User.objects.create_user(username="emp", password="pw", role="EMPLOYEE")
        self.client.force_authenticate(self.emp)

    def check_in_at(self, when):
        with mock.patch("apps.attendance.views.timezone.now", return_value=when):
            return self.client.post(URL + "check_in/")

    def test_ten_am_is_on_time(self):
        self.assertEqual(self.check_in_at(at(10, 0)).data["status"], "PRESENT")

    def test_ten_thirty_is_still_on_time(self):
        self.assertEqual(self.check_in_at(at(10, 30)).data["status"], "PRESENT")

    def test_after_ten_thirty_is_late(self):
        self.assertEqual(self.check_in_at(at(10, 31)).data["status"], "LATE")


class MarkPresentTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="superAdmin", password="pw", email="a@b.c")
        self.admin.role = "ADMIN"
        self.admin.save()
        self.emp = User.objects.create_user(username="emp", password="pw", role="EMPLOYEE")
        self.payload = {"employee_id": self.emp.id, "reason": "Forgot to check in"}

    def test_admin_can_mark_present_with_audit_trail(self):
        self.client.force_authenticate(self.admin)
        res = self.client.post(URL + "mark_present/", self.payload, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], "PRESENT")
        self.assertTrue(res.data["is_manual"])
        self.assertEqual(res.data["marked_by_username"], "superAdmin")

    def test_admin_can_mark_a_past_day_at_any_time_with_status(self):
        self.client.force_authenticate(self.admin)
        payload = {**self.payload, "date": "2026-01-10", "check_in_time": "14:00", "status": "LATE"}
        res = self.client.post(URL + "mark_present/", payload, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], "LATE")

    def test_future_time_rejected(self):
        self.client.force_authenticate(self.admin)
        payload = {**self.payload, "date": "2999-01-01"}
        self.assertEqual(self.client.post(URL + "mark_present/", payload, format="json").status_code, 400)

    def test_corrects_existing_late_record(self):
        today = timezone.localtime(timezone.now()).date()
        Attendance.objects.create(employee_id=self.emp.id, employee_username="emp", date=today, status="LATE")
        self.client.force_authenticate(self.admin)
        self.client.post(URL + "mark_present/", self.payload, format="json")
        self.assertEqual(Attendance.objects.get(employee_id=self.emp.id).status, "PRESENT")

    def test_reason_required(self):
        self.client.force_authenticate(self.admin)
        res = self.client.post(URL + "mark_present/", {"employee_id": self.emp.id}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_non_admin_forbidden(self):
        self.client.force_authenticate(self.emp)
        res = self.client.post(URL + "mark_present/", self.payload, format="json")
        self.assertEqual(res.status_code, 403)

    def test_other_superadmin_forbidden(self):
        other = User.objects.create_superuser(username="otheradmin", password="pw", email="x@y.z")
        other.role = "ADMIN"
        other.save()
        self.client.force_authenticate(other)
        res = self.client.post(URL + "mark_present/", self.payload, format="json")
        self.assertEqual(res.status_code, 403)


class CsvTimezoneTests(APITestCase):
    def test_csv_shows_check_in_in_office_time(self):
        emp = User.objects.create_user(username="emp", password="pw", role="EMPLOYEE")
        # 05:00 UTC == 10:00 AM in Asia/Karachi (UTC+5)
        when = timezone.make_aware(datetime(2026, 1, 12, 10, 0), timezone.get_current_timezone())
        Attendance.objects.create(employee_id=emp.id, employee_username="emp", date=when.date(), check_in=when, status="PRESENT")
        self.client.force_authenticate(emp)
        res = self.client.get(URL + "export_csv/", {"year": 2026, "month": 1})
        self.assertIn("10:00 AM", res.content.decode())


class CheckoutReminderTests(APITestCase):
    def setUp(self):
        from django.core import mail  # noqa: F401
        self.emp = User.objects.create_user(
            username="forgetful", password="pw", role="EMPLOYEE", email="forgetful@example.com")
        self.done = User.objects.create_user(
            username="done", password="pw", role="EMPLOYEE", email="done@example.com")
        self.admin = User.objects.create_user(
            username="boss", password="pw", role="ADMIN", email="boss@example.com")
        today = timezone.localdate()
        stamp = timezone.now()
        Attendance.objects.create(employee_id=self.emp.id, employee_username="forgetful", date=today, check_in=stamp)
        Attendance.objects.create(employee_id=self.done.id, employee_username="done", date=today,
                                  check_in=stamp, check_out=stamp)

    def run_cmd(self, **kw):
        from django.core.management import call_command
        call_command("send_checkout_reminders", stdout=__import__("io").StringIO(), **kw)

    def test_emails_only_those_who_forgot_and_summarises_to_admin(self):
        from django.core import mail
        self.run_cmd(force=True)
        recipients = {r for m in mail.outbox for r in m.to}
        self.assertIn("forgetful@example.com", recipients)
        self.assertIn("boss@example.com", recipients)
        self.assertNotIn("done@example.com", recipients)

    def test_sent_once_only(self):
        from django.core import mail
        self.run_cmd(force=True)
        first = len(mail.outbox)
        self.run_cmd(force=True)
        self.assertEqual(len(mail.outbox), first)

    def test_nothing_before_reminder_time(self):
        from django.core import mail
        with mock.patch.dict("os.environ", {"CHECKOUT_REMINDER_TIME": "23:59"}), \
                mock.patch("apps.attendance.management.commands.send_checkout_reminders.timezone.now",
                           return_value=at(9, 0)):
            self.run_cmd()
        self.assertEqual(len(mail.outbox), 0)
