from datetime import datetime, timedelta
from unittest import mock

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.leaves.models import LeaveRequest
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

    def check_out_at(self, when):
        with mock.patch("django.utils.timezone.now", return_value=when):
            return self.client.post(URL + "check_out/")

    def test_late_arrival_is_present_after_eight_hours(self):
        self.check_in_at(at(11, 0))
        self.assertEqual(self.check_out_at(at(19, 0)).data["status"], "PRESENT")

    def test_late_arrival_stays_late_before_eight_hours(self):
        self.check_in_at(at(11, 0))
        self.assertEqual(self.check_out_at(at(18, 59)).data["status"], "LATE")
        # Coming back and completing the hours clears it.
        self.check_in_at(at(19, 5))
        self.assertEqual(self.check_out_at(at(19, 10)).data["status"], "PRESENT")

    def test_half_day_is_not_changed_by_long_hours(self):
        self.check_in_at(at(11, 0))
        Attendance.objects.update(status="HALF_DAY")
        self.assertEqual(self.check_out_at(at(19, 30)).data["status"], "HALF_DAY")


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

    def test_tells_the_admins_who_forgot(self):
        from django.core import mail
        self.run_cmd(force=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("boss@example.com", mail.outbox[0].to)
        self.assertNotIn("forgetful@example.com", mail.outbox[0].to)
        self.assertIn("- forgetful", mail.outbox[0].body)
        self.assertNotIn("- done", mail.outbox[0].body)

    def test_sent_once_only(self):
        from django.core import mail
        self.run_cmd(force=True)
        self.run_cmd(force=True)
        self.assertEqual(len(mail.outbox), 1)

    def test_nothing_before_reminder_time(self):
        from django.core import mail
        with mock.patch.dict("os.environ", {"CHECKOUT_REMINDER_TIME": "23:59"}), \
                mock.patch("apps.attendance.management.commands.send_checkout_reminders.timezone.now",
                           return_value=at(9, 0)):
            self.run_cmd()
        self.assertEqual(len(mail.outbox), 0)


class AttendanceAlertTests(APITestCase):
    """2026-01-12 is a Monday."""
    WHATSAPP = {
        "WHATSAPP_PHONE_NUMBER_ID": "1", "WHATSAPP_ACCESS_TOKEN": "t",
        "HR_WHATSAPP_NUMBERS": "0300 0000000",
    }

    @classmethod
    def setUpTestData(cls):
        from apps.users.models import Department
        cls.sales = Department.objects.get(code="SALES")
        cls.dev = Department.objects.get(code="DEV")
        new = User.objects.create
        cls.hr = new(username="hr", role="HR")
        cls.lead = new(username="lead", role="TEAM_LEAD", department=cls.sales)
        cls.other_lead = new(username="otherlead", role="TEAM_LEAD", department=cls.dev)
        cls.ali = new(username="ali", department=cls.sales)
        cls.sara = new(username="sara", department=cls.sales, reporting_manager=cls.other_lead)

    def run_at(self, hour, minute, ok=True, env=None, day=12):
        from . import alerts
        with mock.patch.dict("os.environ", self.WHATSAPP if env is None else env), \
                mock.patch("apps.notifications.whatsapp.send_template", return_value=ok) as send:
            alerts.run(timezone.make_aware(datetime(2026, 1, day, hour, minute)))
        return [call.args for call in send.call_args_list]

    def record(self, *users, **fields):
        for user in users:
            Attendance.objects.create(
                employee_id=user.id, employee_username=user.username, date=at(9, 0).date(),
                **{"check_in": at(9, 0), **fields})

    def messages(self, user):
        from apps.notifications.models import Notification
        return list(Notification.objects.filter(recipient_id=user.id).values_list("message", flat=True))

    def test_missing_check_in_alerts_hr_employee_and_manager_once(self):
        self.record(self.hr, self.lead, self.other_lead)
        self.assertEqual(self.run_at(10, 59), [])
        self.assertEqual(self.messages(self.ali), [])
        (number, (title, count, names)), = self.run_at(11, 0)
        self.assertEqual((number, count), ("923000000000", 2))
        self.assertIn("Not checked in as of 11:00 AM", title)
        self.assertEqual(names, "ali (Sales), sara (Sales)")
        self.assertEqual(self.run_at(11, 1), [])
        self.assertIn("You have not checked in", self.messages(self.ali)[0])
        # ali has no reporting manager: the Sales team lead is told. sara has one.
        self.assertEqual(self.messages(self.lead), ["ali (Sales) has not checked in yet today."])
        self.assertEqual(self.messages(self.other_lead), ["sara (Sales) has not checked in yet today."])
        self.assertEqual(len(self.messages(self.hr)), 1)

    def test_check_in_alert_skips_leave_weekend_executives_and_inactive(self):
        from apps.leaves.models import LeaveRequest
        self.record(self.hr, self.lead, self.other_lead)
        LeaveRequest.objects.create(
            employee_id=self.ali.id, employee_username="ali", leave_type="SICK", status="APPROVED",
            start_date="2026-01-12", end_date="2026-01-13")
        for name, fields in (("boss", {"role": "CEO"}), ("cto", {"role": "CTO"}),
                             ("left", {"is_active_employee": False}), ("off", {"is_active": False})):
            User.objects.create(username=name, **fields)
        self.assertEqual(self.run_at(11, 0)[0][1][2], "sara (Sales)")
        for day_off in (10, 11):
            self.assertEqual(self.run_at(11, 0, day=day_off), [])

    def test_short_leave_excuses_only_until_it_ends(self):
        from apps.leaves.models import LeaveRequest
        self.record(self.hr, self.lead, self.other_lead, self.sara)
        LeaveRequest.objects.create(
            employee_id=self.ali.id, employee_username="ali", leave_type="SHORT", status="APPROVED",
            start_date="2026-01-12", end_date="2026-01-12", start_time="10:00", end_time="12:00")
        self.assertEqual(self.run_at(11, 0), [])
        self.assertEqual(self.messages(self.ali), [])
        # The Short row that approval adds is not a check-in.
        self.record(self.ali, status="SHORT_LEAVE", check_in=None)
        self.assertEqual(self.run_at(12, 0)[0][1][2], "ali (Sales)")

    def test_check_out_goes_to_hr_every_15_minutes_until_eight(self):
        self.record(self.ali, self.sara)
        times = [divmod(m, 60) for m in range(17 * 60 + 30, 21 * 60)]
        sent = [f"{h}:{m:02d}" for h, m in times if self.run_at(h, m)]
        self.assertEqual(sent, ["17:45", "18:00", "18:15", "18:30", "18:45",
                                "19:00", "19:15", "19:30", "19:45", "20:00"])
        # Hours complete at 17:30, still not checked out at 17:45.
        self.assertEqual(len(self.messages(self.ali)), 2)
        self.assertEqual(self.messages(self.lead), ["ali (Sales) has not checked out yet today."])
        self.assertEqual(len(self.messages(self.hr)), 10)

    def test_employee_is_told_once_when_eight_hours_are_complete(self):
        done = "Your 8 working hours are complete. Please check out."
        self.record(self.ali)                            # 9:00, before the office opens
        self.record(self.sara, check_in=at(11, 0))
        self.record(self.lead, check_out=at(17, 20))
        self.run_at(17, 29)
        self.assertEqual(self.messages(self.ali), [])
        self.run_at(17, 30)
        self.run_at(17, 31)
        self.assertEqual(self.messages(self.ali), [done])
        self.run_at(18, 59)
        self.assertNotIn(done, self.messages(self.sara))
        self.run_at(19, 0)
        self.run_at(21, 0)
        self.assertEqual(self.messages(self.sara).count(done), 1)
        # Nobody else gets it, not even their manager.
        for user in (self.lead, self.other_lead, self.hr):
            self.assertNotIn(done, self.messages(user))

    def test_checked_out_people_drop_off_the_list(self):
        self.record(self.ali, self.sara)
        self.assertEqual(self.run_at(17, 45)[0][1][1], 2)
        Attendance.objects.filter(employee_id=self.ali.id).update(check_out=at(17, 50))
        self.assertEqual(self.run_at(18, 0)[0][1][2], "sara (Sales)")
        Attendance.objects.update(check_out=at(18, 5))
        self.assertEqual(self.run_at(18, 15), [])

    def test_hr_is_emailed_and_notified_with_current_names(self):
        from django.core import mail
        User.objects.filter(id=self.hr.id).update(email="hr@example.com")
        User.objects.create(username="hr2", role="HR", personal_email="hr2@example.com")
        User.objects.create(username="hr3", role="HR", email="gone@example.com", is_active=False)
        self.record(self.ali, self.sara)
        self.run_at(17, 45)
        self.run_at(17, 46)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["hr2@example.com", "hr@example.com"])
        self.assertIn("Not checked out as of 05:45 PM", mail.outbox[0].subject)
        self.assertIn("- ali (Sales)\n- sara (Sales)", mail.outbox[0].body)
        Attendance.objects.filter(employee_id=self.ali.id).update(check_out=at(17, 50))
        mail.outbox.clear()
        self.run_at(18, 0)
        self.assertEqual(len(mail.outbox), 2)
        self.assertNotIn("ali", mail.outbox[0].body)
        latest = self.messages(self.hr)[0]
        self.assertIn("sara (Sales)", latest)
        self.assertNotIn("ali", latest)

    def test_failed_email_is_retried_without_blocking_other_channels(self):
        from django.core import mail
        User.objects.filter(id=self.hr.id).update(email="hr@example.com")
        self.record(self.ali)
        with mock.patch("apps.attendance.alerts.send_mail", side_effect=OSError), \
                self.assertLogs("apps.attendance.alerts", "ERROR"):
            self.assertEqual(len(self.run_at(17, 45)), 1)
        self.assertEqual(self.run_at(17, 46), [])
        self.assertEqual(len(mail.outbox), 1)

    def own_reminders(self, *time, **kwargs):
        """Reminders to the employees themselves in one run: (emails, WhatsApp calls)."""
        from django.core import mail
        mail.outbox.clear()
        sent = [call for call in self.run_at(*time, **kwargs) if "employee_template_name" in call]
        return sorted(m.to[0] for m in mail.outbox if m.subject.startswith("Reminder")), sent

    def test_employee_is_reminded_on_their_own_email_and_number_until_check_out(self):
        User.objects.filter(id=self.ali.id).update(
            email="ali@example.com", phone="+9203001111111", first_name="Ali")
        User.objects.filter(id=self.sara.id).update(personal_email="sara@example.com", phone="123")
        self.record(self.ali)
        self.record(self.sara, check_in=at(14, 0))
        to_ali = [("923001111111", ["Ali", "09:00 AM"], "employee_template_name")]
        self.assertEqual(self.own_reminders(17, 29), ([], []))
        # Sara's number is not a real one.
        self.assertEqual(self.own_reminders(17, 30), (["ali@example.com", "sara@example.com"], to_ali))
        self.assertEqual(self.own_reminders(17, 44), ([], []))
        self.assertEqual(self.own_reminders(17, 45), (["ali@example.com", "sara@example.com"], to_ali))
        Attendance.objects.filter(employee_id=self.sara.id).update(check_out=at(17, 50))
        self.assertEqual(self.own_reminders(18, 0), (["ali@example.com"], to_ali))
        self.assertEqual(self.own_reminders(23, 45), (["ali@example.com"], to_ali))
        self.assertEqual(self.own_reminders(0, 0, day=13), ([], []))

    def test_failed_reminder_is_retried(self):
        User.objects.filter(id=self.ali.id).update(phone="03001111111")
        self.record(self.ali)
        self.assertEqual([len(self.own_reminders(17, 45 + i, ok=i == 1)[1]) for i in range(3)], [1, 1, 0])

    def test_failed_whatsapp_is_retried_a_few_times(self):
        self.record(self.ali)
        attempts = [len(self.run_at(17, 45 + i, ok=False)) for i in range(7)]
        self.assertEqual(attempts, [1, 1, 1, 1, 1, 0, 0])
        self.assertEqual(len(self.run_at(18, 0, ok=False)), 1)
        self.assertEqual(len(self.run_at(18, 1)), 1)
        self.assertEqual(len(self.run_at(18, 2)), 0)

    def test_ems_alerts_work_without_whatsapp(self):
        self.record(self.ali)
        blank = {k: "" for k in self.WHATSAPP}
        self.assertEqual(self.run_at(17, 45, env=blank), [])
        self.assertEqual(len(self.messages(self.ali)), 2)

    def test_long_lists_are_split_without_losing_names(self):
        from .alerts import MAX_NAMES_LENGTH, split_names
        names = [f"Employee Number {i} (Marketing)" for i in range(100)]
        chunks = split_names(names)
        self.assertTrue(all(len(c) <= MAX_NAMES_LENGTH for c in chunks))
        self.assertEqual(", ".join(chunks).split(", "), names)


class WhatsAppRequestTests(APITestCase):
    def test_request_matches_the_cloud_api_format(self):
        import json
        from apps.notifications import whatsapp
        with mock.patch.dict("os.environ", AttendanceAlertTests.WHATSAPP), \
                mock.patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value.status = 200
            self.assertTrue(whatsapp.send_template("923000000000", ["a\nb", 2, "c"]))
        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertTrue(request.full_url.startswith("https://graph.facebook.com/v"))
        self.assertTrue(request.full_url.endswith("/1/messages"))
        self.assertEqual(request.get_header("Authorization"), "Bearer t")
        template = json.loads(request.data)["template"]
        self.assertEqual(
            [p["text"] for p in template["components"][0]["parameters"]], ["a b", "2", "c"])

    def test_numbers_are_normalized(self):
        from apps.notifications.whatsapp import normalize_number
        for raw in ("0300-0000000", "+9203000000000", "+92 300 0000000", "0092 300 0000000", "3000000000"):
            self.assertEqual(normalize_number(raw), "923000000000")


class WhatsAppSettingsTests(APITestCase):
    URL = "/api/notifications/whatsapp-settings/"
    DETAILS = {"phone_number_id": "123", "access_token": "secret", "hr_numbers": "0300 0000000"}

    def setUp(self):
        from apps.notifications import whatsapp
        env = mock.patch.dict("os.environ", {name: "" for name in whatsapp.ENV_NAMES.values()})
        env.start()
        self.addCleanup(env.stop)
        self.client.force_authenticate(User.objects.create(username="hr", role="HR"))

    def save(self, **data):
        return self.client.patch(self.URL, data, format="json")

    def send_test(self, **urlopen):
        with mock.patch("urllib.request.urlopen", **urlopen) as call:
            return self.client.post(f"{self.URL}test/"), call

    def test_only_hr_and_admin(self):
        for role, expected in (("COO", 200), ("CEO", 403), ("OPERATION_MANAGER", 403), ("EMPLOYEE", 403)):
            self.client.force_authenticate(User.objects.create(username=f"u-{role}", role=role))
            self.assertEqual(self.client.get(self.URL).status_code, expected)
            self.assertEqual(self.save().status_code, expected)
            if expected == 403:
                self.assertEqual(self.client.post(f"{self.URL}test/").status_code, 403)

    def test_saved_details_are_used_and_the_token_stays_hidden(self):
        self.assertFalse(self.client.get(self.URL).data["ready"])
        self.assertEqual(self.client.post(f"{self.URL}test/").status_code, 400)
        res = self.save(**self.DETAILS)
        self.assertNotIn("secret", str(res.data))
        self.assertEqual((res.data["ready"], res.data["hr_numbers"]), (True, "+923000000000"))
        self.assertTrue(self.save(access_token="", phone_number_id="456").data["has_token"])
        res, call = self.send_test()
        self.assertEqual(
            [(r["number"], r["error"]) for r in res.data["results"]], [("+923000000000", None)] * 2)
        self.assertEqual(
            [b"ems_checkout_reminder" in c.args[0].data for c in call.call_args_list], [False, True])
        request = call.call_args.args[0]
        self.assertTrue(request.full_url.endswith("/456/messages"))
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")

    def test_attendance_alert_goes_to_the_saved_number(self):
        from . import alerts
        self.save(**self.DETAILS)
        User.objects.create(username="ali")
        with mock.patch("urllib.request.urlopen") as call:
            alerts.run(timezone.make_aware(datetime(2026, 1, 12, 11, 0)))
        self.assertIn(b"923000000000", call.call_args.args[0].data)
        self.assertIn(b"ali", call.call_args.args[0].data)

    def test_failure_shows_the_reason_without_the_token(self):
        import io
        from urllib.error import HTTPError
        self.save(**self.DETAILS)
        body = io.BytesIO(b'{"error": {"message": "Malformed access token secret"}}')
        res, _ = self.send_test(side_effect=HTTPError("u", 401, "x", {}, body))
        error = res.data["results"][0]["error"]
        self.assertIn("Malformed access token", error)
        self.assertNotIn("secret", error)

    def test_wrong_details_are_refused(self):
        for data in ({"phone_number_id": "+92 300"}, {"hr_numbers": "123"}, {"access_token": "a b"}):
            self.assertEqual(self.save(**data).status_code, 400, data)


class NotificationTests(APITestCase):
    def test_mark_all_read_touches_only_own(self):
        from apps.notifications.models import Notification
        me, other = (User.objects.create(username=n) for n in ("me", "other"))
        for user in (me, other):
            Notification.objects.create(recipient_id=user.id, message="x")
        self.client.force_authenticate(me)
        self.assertEqual(self.client.post("/api/notifications/notifications/mark_all_read/").status_code, 204)
        self.assertEqual(
            list(Notification.objects.filter(is_read=False).values_list("recipient_id", flat=True)), [other.id])

    def test_leave_review_notifies_the_employee(self):
        from apps.leaves.models import LeaveRequest
        from apps.notifications.models import Notification
        emp = User.objects.create(username="emp")
        leave = LeaveRequest.objects.create(
            employee_id=emp.id, employee_username="emp", leave_type="SICK",
            start_date="2026-01-12", end_date="2026-01-12")
        self.client.force_authenticate(User.objects.create(username="adm", role="ADMIN"))
        self.client.post(f"/api/leaves/leaves/{leave.id}/review/", {"status": "APPROVED"}, format="json")
        self.assertIn("approved", Notification.objects.get(recipient_id=emp.id).message)


class OfficeNetworkTests(APITestCase):
    COMPANY = "/api/auth/company-profile/"

    def setUp(self):
        self.hr = User.objects.create(username="hr", role="HR")
        self.emp = User.objects.create(username="emp")
        self.configure(True, "203.0.113.10, 198.51.100.")

    def configure(self, enabled, ips):
        self.client.force_authenticate(self.hr)
        return self.client.patch(
            self.COMPANY, {"wifi_restriction_enabled": enabled, "allowed_wifi_ips": ips}, format="json")

    def attend(self, action, forwarded):
        self.client.force_authenticate(self.emp)
        return self.client.post(f"{URL}{action}/", HTTP_X_FORWARDED_FOR=forwarded)

    def test_only_the_office_can_check_in_and_out(self):
        refused = self.attend("check_in", "8.8.8.8")
        self.assertEqual(refused.status_code, 403)
        self.assertIn("8.8.8.8", refused.data["detail"])
        self.assertEqual(self.attend("check_in", "203.0.113.10").status_code, 200)
        self.assertEqual(self.attend("check_out", "8.8.8.8").status_code, 403)
        self.assertEqual(self.attend("check_out", "198.51.100.7").status_code, 200)

    def test_a_faked_address_is_refused(self):
        # nginx puts the real address last.
        for faked in ("203.0.113.10, 8.8.8.8", "127.0.0.1, 8.8.8.8", "203.0.113.100", "nonsense"):
            with self.subTest(faked=faked):
                self.assertEqual(self.attend("check_in", faked).status_code, 403)

    def test_the_rest_of_ems_works_from_anywhere(self):
        self.client.force_authenticate(self.emp)
        for url in (URL, "/api/leaves/leaves/", "/api/tasks/tasks/", "/api/reports/reports/",
                    "/api/auth/employees/me/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, HTTP_X_FORWARDED_FOR="8.8.8.8").status_code, 200)

    def test_turned_off_means_anywhere(self):
        self.configure(False, "203.0.113.10")
        self.assertEqual(self.attend("check_in", "8.8.8.8").status_code, 200)

    def test_bad_settings_are_refused(self):
        self.assertEqual(self.configure(True, "").status_code, 400)
        self.assertEqual(self.configure(True, "office").status_code, 400)
        self.assertEqual(self.configure(True, "203.0.113.0/24").status_code, 200)

    def test_only_hr_and_admin_change_it(self):
        for role, read in (("EMPLOYEE", 403), ("CTO", 200), ("CEO", 200)):
            with self.subTest(role=role):
                self.client.force_authenticate(User.objects.create(username=role, role=role))
                self.assertEqual(self.client.get(self.COMPANY).status_code, read)
                self.assertEqual(self.client.patch(
                    self.COMPANY, {"wifi_restriction_enabled": False}, format="json").status_code, 403)


class DateRangeTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        from apps.users.models import Department
        cls.sales = Department.objects.get(code="SALES")
        cls.dev = Department.objects.get(code="DEV")
        cls.hr = User.objects.create(username="hr", role="HR")
        cls.lead = User.objects.create(username="lead", role="TEAM_LEAD", department=cls.sales)
        cls.ali = User.objects.create(username="ali", first_name="Ali", last_name="Khan", department=cls.sales)
        cls.sara = User.objects.create(username="sara", department=cls.dev)
        for employee in (cls.ali, cls.sara):
            for day in (5, 9, 12, 13):
                Attendance.objects.create(
                    employee_id=employee.id, employee_username=employee.username,
                    department_id=employee.department_id, date=f"2026-01-{day:02d}")

    def rows(self, user=None, **params):
        self.client.force_authenticate(user or self.hr)
        res = self.client.get(URL, params)
        self.assertEqual(res.status_code, 200, res.data)
        return [(row["employee_username"], int(row["date"][-2:])) for row in res.data["results"]]

    def csv(self, **params):
        self.client.force_authenticate(self.hr)
        res = self.client.get(URL + "export_csv/", params)
        return res, res.content.decode("utf-8-sig").splitlines()[1:]

    def test_list_shows_only_the_chosen_days(self):
        self.assertEqual(self.rows(date_from="2026-01-13", date_to="2026-01-13"), [("ali", 13), ("sara", 13)])
        self.assertEqual({day for _, day in self.rows(date_from="2026-01-09", date_to="2026-01-12")}, {9, 12})

    def test_department_and_name(self):
        days = {"date_from": "2026-01-12", "date_to": "2026-01-13"}
        self.assertEqual(self.rows(department=self.dev.id, **days), [("sara", 13), ("sara", 12)])
        self.assertEqual(self.rows(search="khan", **days), [("ali", 13), ("ali", 12)])
        # A team lead still only gets their own department.
        self.assertEqual(self.rows(self.lead, **days), [("ali", 13), ("ali", 12)])
        self.assertEqual(self.rows(self.lead, department=self.dev.id, **days), [])

    def test_csv_has_the_same_days(self):
        res, lines = self.csv(date_from="2026-01-12", date_to="2026-01-13")
        self.assertIn('"attendance_2026-01-12_to_2026-01-13.csv"', res["Content-Disposition"])
        self.assertEqual(len([line for line in lines if line]), 4)
        self.assertEqual(lines.count(""), 1)
        res, lines = self.csv(date_from="2026-01-12", date_to="2026-01-12", search="ali")
        self.assertIn('"attendance_2026-01-12.csv"', res["Content-Disposition"])
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("Ali Khan,ali,Sales"))
        self.assertNotIn("", self.csv(date_from="2026-01-12", date_to="2026-01-12")[1])

    def test_csv_by_month_still_works(self):
        res, lines = self.csv(year=2026, month=1)
        self.assertIn('"attendance_2026-01.csv"', res["Content-Disposition"])
        self.assertEqual(len([line for line in lines if line]), 8)

    def test_people_without_a_record_are_listed(self):
        """12 and 13 January 2026 are Monday and Tuesday, 14 is "today"."""
        new = User.objects.create
        omar = new(username="omar", first_name="Omar", department=self.sales)
        new(username="boss", role="CEO")
        new(username="chief-operating-officer", role="COO")
        new(username="operations", role="OPERATION_MANAGER")
        new(username="gone", is_active_employee=False)
        new(username="starter", department=self.dev, date_joined_company="2026-01-13")
        User.objects.update(date_joined=at(9, 0) - timedelta(days=60))
        new(username="late-account", date_joined=at(9, 0) + timedelta(days=30))
        Attendance.objects.filter(date="2026-01-12").update(check_in=at(9, 0))
        Attendance.objects.filter(date="2026-01-13").update(check_in=at(9, 0) + timedelta(days=1))
        Attendance.objects.filter(employee_id=self.ali.id, date="2026-01-13").delete()
        days = {"date_from": "2026-01-08", "date_to": "2026-01-14", "missing": "only"}

        def listed(user=None, **params):
            self.client.force_authenticate(user or self.hr)
            res = self.client.get(URL, {**days, "page_size": 100, **params})
            return {(r["employee_username"], int(r["date"][-2:]), r["status"]) for r in res.data["results"]}

        with mock.patch("django.utils.timezone.now", return_value=at(12, 0) + timedelta(days=2)):
            # Nobody checked in on the 8th, so the office was closed; 10-11 is a weekend.
            everyone = listed()
            self.assertEqual({(name, day) for name, day, status in everyone if status == "ABSENT"}, {
                ("omar", 12), ("omar", 13), ("ali", 13), ("starter", 13), ("hr", 12), ("hr", 13),
                ("lead", 12), ("lead", 13), ("boss", 12), ("boss", 13),
                ("chief-operating-officer", 12), ("chief-operating-officer", 13),
                ("operations", 12), ("operations", 13)})
            self.assertEqual({(name, day) for name, day, status in everyone if status == "NOT_CHECKED_IN"}, {
                (name, 14) for name in ("ali", "sara", "omar", "starter", "hr", "lead", "boss",
                                        "chief-operating-officer", "operations")})
            self.assertEqual({name for name, *_ in listed(self.lead)}, {"ali", "omar", "lead"})
            # An employee sees their own missed days, nobody else's.
            self.assertEqual(listed(self.ali), {("ali", 13, "ABSENT"), ("ali", 14, "NOT_CHECKED_IN")})
            self.assertEqual({name for name, *_ in listed(department=self.dev.id)}, {"sara", "starter"})
            self.assertEqual({name for name, *_ in listed(search="OMA")}, {"omar"})
            self.assertEqual({name for name, *_ in listed(employee_id=omar.id)}, {"omar"})
            self.assertIn(("ali", 12, "PRESENT"), listed(missing="include"))
            self.assertNotIn(("omar", 12, "ABSENT"), listed(missing=""))
            _, lines = self.csv(date_from="2026-01-13", date_to="2026-01-14", missing="include", department=self.sales.id)
            names = [line.split(",")[0] for line in lines if line]
            self.assertEqual(names, ["Ali Khan"] * 2 + ["lead"] * 2 + ["Omar"] * 2)
            self.assertTrue(lines[0].endswith("Absent") and lines[1].endswith("Not checked in"), lines)
            self.assertEqual(self.client.get(URL, {"missing": "only"}).status_code, 400)

    def test_bad_dates_are_refused(self):
        self.client.force_authenticate(self.hr)
        for url in (URL, URL + "export_csv/"):
            self.assertEqual(self.client.get(url, {"date_from": "yesterday"}).status_code, 400)


class MonthlyReportTests(APITestCase):
    """12 to 14 January 2026 are Monday to Wednesday; "today" is the 14th."""

    @classmethod
    def setUpTestData(cls):
        new = User.objects.create
        cls.hr = new(username="hr", role="HR")
        cls.ali = new(username="ali", first_name="Ali", last_name="Khan")
        cls.sara = new(username="sara")
        cls.left = new(username="left", is_active_employee=False)
        new(username="newcomer", date_joined_company="2026-02-02")
        User.objects.update(date_joined=at(9, 0) - timedelta(days=60))
        new(username="later-account", date_joined=at(9, 0) + timedelta(days=60))

        def mark(user, day, status, hour=9):
            Attendance.objects.create(
                employee_id=user.id, employee_username=user.username, status=status, date=f"2026-01-{day}",
                check_in=None if status == "LEAVE" else at(hour, 0) + timedelta(days=day - 12))

        mark(cls.ali, 12, "LATE", hour=11)
        mark(cls.ali, 13, "PRESENT")
        mark(cls.ali, 14, "LEAVE")
        mark(cls.ali, 15, "LEAVE")  # approved for tomorrow: not taken yet
        mark(cls.sara, 13, "PRESENT")
        mark(cls.left, 12, "PRESENT")

        def leave(user, start, end, status="APPROVED", leave_type="ANNUAL"):
            LeaveRequest.objects.create(
                employee_id=user.id, employee_username=user.username, leave_type=leave_type,
                start_date=start, end_date=end, status=status, reviewed_at=at(9, 0))

        leave(cls.ali, "2026-01-14", "2026-01-15")
        leave(cls.ali, "2026-01-29", "2026-02-03", leave_type="UNPAID")
        leave(cls.ali, "2026-02-10", "2026-02-10")
        leave(cls.sara, "2026-01-20", "2026-01-20", status="REJECTED")

    def report(self, user=None, **params):
        self.client.force_authenticate(user or self.hr)
        with mock.patch("django.utils.timezone.now", return_value=at(12, 0) + timedelta(days=2)):
            return self.client.get(URL + "monthly_report/", params)

    def employees(self, **params):
        res = self.report(**params)
        self.assertEqual(res.status_code, 200, res.data)
        return {entry["username"]: entry for entry in res.data["employees"]}

    def test_late_absent_and_leave_days(self):
        ali = self.employees(month="2026-01")["ali"]
        self.assertEqual(ali["name"], "Ali Khan")
        self.assertEqual(ali["counts"], {
            "PRESENT": 1, "LATE": 1, "LEAVE": 1, "ABSENT": 0, "HALF_DAY": 0, "SHORT_LEAVE": 0})
        self.assertEqual([(str(late["date"]), late["check_in"]) for late in ali["late"]], [("2026-01-12", at(11, 0))])

        sara = self.employees(month="2026-01")["sara"]
        self.assertEqual([str(day) for day in sara["absent"]], ["2026-01-12"])
        self.assertEqual(sara["counts"]["NOT_CHECKED_IN"], 1)

    def test_leaves_of_the_month(self):
        employees = self.employees(month="2026-01")
        annual, unpaid = employees["ali"]["leaves"]
        self.assertEqual((annual["days_in_month"], annual["paid_days"], annual["unpaid_days"]), (2, 2, 0))
        # 29 and 30 January; 2 and 3 February belong to the next month.
        self.assertEqual((unpaid["days_in_month"], unpaid["paid_days"], unpaid["unpaid_days"]), (2, 0, 4))
        self.assertEqual([leave["status"] for leave in employees["sara"]["leaves"]], ["REJECTED"])

    def test_who_is_listed(self):
        self.assertEqual(set(self.employees(month="2026-01")), {"hr", "ali", "sara", "left"})
        self.assertEqual(set(self.employees(month="2026-02")), {"hr", "ali", "sara", "newcomer"})

    def test_deleted_account_keeps_its_records(self):
        User.objects.filter(id=self.left.id).delete()
        self.assertEqual(self.employees(month="2026-01")["left"]["counts"]["PRESENT"], 1)

    def test_current_month_by_default(self):
        self.assertEqual(self.report().data["month"], "2026-01")
        self.assertEqual(self.report(month="2026-13").status_code, 400)

    def test_only_hr_admin_and_coo(self):
        for role, status in (("ADMIN", 200), ("COO", 200), ("TEAM_LEAD", 403), ("CEO", 403), ("EMPLOYEE", 403)):
            user = User.objects.create(username=f"user-{role}", role=role)
            self.assertEqual(self.report(user).status_code, status, role)
