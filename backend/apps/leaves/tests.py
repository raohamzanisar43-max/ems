from datetime import date, datetime, timedelta
from importlib import import_module
from unittest import mock

from django.apps import apps
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.attendance import leave_days
from apps.attendance.models import Attendance
from apps.notifications.models import Notification
from apps.users.models import Department, User

from .models import LeaveRequest

URL = "/api/leaves/leaves/"


class LeaveTestCase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sales = Department.objects.get(code="SALES")
        cls.dev = Department.objects.get(code="DEV")
        new = User.objects.create
        cls.hr = new(username="hr", role="HR")
        cls.hr2 = new(username="hr2", role="HR")
        cls.lead = new(username="lead", role="TEAM_LEAD", department=cls.sales)
        # A line manager does not need a special role or the same department.
        cls.manager = new(username="manager", department=cls.dev)
        cls.ali = new(username="ali", department=cls.sales)
        cls.sara = new(username="sara", department=cls.sales, reporting_manager=cls.manager)
        cls.other = new(username="other", department=cls.dev)

    def leave(self, employee, start="2026-01-12", end=None, status="PENDING", leave_type="CASUAL"):
        return LeaveRequest.objects.create(
            employee_id=employee.id, employee_username=employee.username,
            department_id=employee.department_id, leave_type=leave_type, status=status,
            start_date=date.fromisoformat(start), end_date=date.fromisoformat(end or start),
            reviewed_at=None if status == "PENDING" else timezone.now())

    def review(self, user, leave, status="APPROVED"):
        self.client.force_authenticate(user)
        return self.client.post(f"{URL}{leave.id}/review/", {"status": status}, format="json")

    def approve(self, leave):
        """Both approvals, for someone whose line manager is `lead`."""
        for user in (self.lead, self.hr):
            self.assertEqual(self.review(user, leave).status_code, 200)

    def rows(self, user):
        self.client.force_authenticate(user)
        return {row["id"]: row for row in self.client.get(URL).data["results"]}


class ApprovalTests(LeaveTestCase):
    def test_request_notifies_line_manager_and_hr(self):
        for employee, manager in ((self.ali, self.lead), (self.sara, self.manager)):
            Notification.objects.all().delete()
            self.client.force_authenticate(employee)
            res = self.client.post(URL, {
                "leave_type": "SICK", "start_date": "2026-01-12", "end_date": "2026-01-13"}, format="json")
            self.assertEqual(res.status_code, 201)
            self.assertEqual(
                set(Notification.objects.values_list("recipient_id", flat=True)),
                {manager.id, self.hr.id, self.hr2.id})
            self.assertIn("sick leave (12 Jan 2026 to 13 Jan 2026)", Notification.objects.first().message)

    def test_hr_sees_and_approves_everyone(self):
        for employee in (self.ali, self.sara, self.other, self.lead, self.hr2):
            leave = self.leave(employee)
            self.assertTrue(self.rows(self.hr)[leave.id]["can_review"])
            res = self.review(self.hr, leave)
            self.assertEqual((res.status_code, res.data["approvals"]["hr"]["by"]), (200, "hr"))
            # Only ali and sara have a line manager, who still has to approve.
            waiting = employee in (self.ali, self.sara)
            self.assertEqual(
                (res.data["status"], res.data["waiting_for"]),
                ("PENDING", ["manager"]) if waiting else ("APPROVED", []), employee.username)

    def test_line_manager_approves_only_their_own_people(self):
        ali, sara, other = (self.leave(e) for e in (self.ali, self.sara, self.other))
        self.assertEqual(set(self.rows(self.manager)), {sara.id})
        # sara reports to `manager`, so she is not the Sales team lead's to approve.
        self.assertEqual(set(self.rows(self.lead)), {ali.id})
        self.assertEqual(self.review(self.manager, other).status_code, 404)
        self.assertEqual(self.review(self.lead, sara).status_code, 404)
        self.assertEqual(self.review(self.manager, sara).status_code, 200)
        self.assertEqual(self.review(self.lead, ali, "REJECTED").status_code, 200)

    def test_team_lead_takes_over_from_an_inactive_manager(self):
        User.objects.filter(id=self.manager.id).update(is_active=False)
        leave = self.leave(self.sara)
        self.assertEqual(self.review(self.lead, leave).status_code, 200)

    def test_one_rejection_is_enough(self):
        leave = self.leave(self.ali)
        self.assertEqual(self.review(self.lead, leave, "REJECTED").status_code, 200)
        self.assertEqual(self.review(self.hr, leave).status_code, 400)
        leave.refresh_from_db()
        self.assertEqual((leave.status, leave.reviewed_by_id), ("REJECTED", self.lead.id))
        # Also after the other side approved.
        leave = self.leave(self.ali)
        self.assertEqual(self.review(self.hr, leave).status_code, 200)
        res = self.review(self.lead, leave, "REJECTED")
        self.assertEqual((res.data["status"], res.data["waiting_for"]), ("REJECTED", []))

    def approvals(self, user, leave):
        row = self.rows(user)[leave.id]
        return tuple((row["approvals"][s]["status"], row["approvals"][s]["by"]) for s in ("manager", "hr"))

    def test_hr_and_line_manager_see_each_others_decision(self):
        waiting = ("PENDING", None)
        for first, second, after_first in (
            (self.lead, self.hr, (("APPROVED", "lead"), waiting)),
            (self.hr, self.lead, (waiting, ("APPROVED", "hr"))),
        ):
            leave = self.leave(self.ali)
            for viewer in (self.lead, self.hr, self.ali):
                self.assertEqual(self.approvals(viewer, leave), (waiting, waiting))
            self.assertEqual(self.review(first, leave).status_code, 200)
            for viewer in (self.lead, self.hr, self.ali):
                self.assertEqual(self.approvals(viewer, leave), after_first)
            self.assertFalse(self.rows(first)[leave.id]["can_review"])
            self.assertEqual(self.review(first, leave).status_code, 400)
            row = self.rows(second)[leave.id]
            self.assertEqual((row["status"], row["can_review"], row["can_add_approval"]), ("PENDING", True, False))
            self.assertEqual(row["waiting_for"], ["hr" if second == self.hr else "manager"])
            self.assertEqual(row["approvals"]["manager"]["line_managers"], ["lead"])

            # Approved only now that both have.
            self.assertEqual(self.review(second, leave).data["status"], "APPROVED")
            self.assertEqual(self.approvals(self.ali, leave), (("APPROVED", "lead"), ("APPROVED", "hr")))
            self.assertEqual(self.review(second, leave).status_code, 400)
            leave.refresh_from_db()
            self.assertEqual((leave.status, leave.reviewed_by_id), ("APPROVED", second.id))

    def test_leave_approved_by_one_side_before_both_were_needed(self):
        leave = self.leave(self.ali, status="APPROVED")
        LeaveRequest.objects.filter(id=leave.id).update(hr_status="APPROVED", hr_reviewed_by_id=self.hr.id)
        row = self.rows(self.lead)[leave.id]
        self.assertEqual((row["can_review"], row["can_add_approval"], row["waiting_for"]), (False, True, []))
        self.assertEqual(self.review(self.lead, leave, "REJECTED").status_code, 400)
        self.assertEqual(self.review(self.lead, leave).data["status"], "APPROVED")

    def test_employee_cannot_change_it_after_one_approval(self):
        leave = self.leave(self.ali)
        self.review(self.lead, leave)
        self.client.force_authenticate(self.ali)
        url = f"{URL}{leave.id}/"
        self.assertEqual(self.client.patch(
            url, {"leave_type": "SICK", "end_date": "2026-01-13"}, format="json").status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)

    def test_hr_completes_it_when_the_line_manager_is_gone(self):
        leave = self.leave(self.sara)
        self.review(self.hr, leave)
        User.objects.filter(id__in=(self.manager.id, self.lead.id)).update(is_active=False)
        self.assertTrue(self.rows(self.hr2)[leave.id]["can_review"])
        self.assertEqual(self.review(self.hr2, leave).data["status"], "APPROVED")

    def test_the_only_hr_person_gets_both_approvals_from_the_coo(self):
        coo = User.objects.create(username="coo", role="COO")
        User.objects.filter(id=self.hr2.id).update(is_active=False)
        User.objects.filter(id=self.hr.id).update(reporting_manager=coo)
        self.assertEqual(self.review(coo, self.leave(self.hr)).data["status"], "APPROVED")

    def test_both_review_notes_are_kept(self):
        leave = self.leave(self.ali)
        for user, note in ((self.lead, "ok"), (self.hr, "hand over first")):
            self.client.force_authenticate(user)
            res = self.client.post(
                f"{URL}{leave.id}/review/", {"status": "APPROVED", "review_comment": note}, format="json")
        self.assertEqual(res.data["review_comment"], "ok; hand over first")

    def test_each_side_is_told_what_the_other_decided(self):
        def told():
            rows = Notification.objects.values_list("recipient_id", "message")
            result = {(recipient, message.split(" (")[0]) for recipient, message in rows}
            Notification.objects.all().delete()
            return result

        def employee_told():
            return Notification.objects.filter(recipient_id=self.ali.id).latest("id").message

        leave = self.leave(self.ali)
        self.review(self.lead, leave)
        self.assertIn("approved by @lead. It still needs approval from HR.", employee_told())
        self.assertIn("needs your approval", Notification.objects.get(recipient_id=self.hr.id).message)
        by_lead = "Line manager @lead approved ali's casual leave"
        self.assertEqual(told(), {
            (self.ali.id, "Your casual leave"), (self.hr.id, by_lead), (self.hr2.id, by_lead)})
        self.review(self.hr, leave)
        self.assertIn("approved by @hr and is now fully approved.", employee_told())
        self.assertEqual(told(), {
            (self.ali.id, "Your casual leave"), (self.lead.id, "HR @hr approved ali's casual leave")})

    def test_whose_side_a_reviewer_is_on(self):
        coo = User.objects.create(username="coo", role="COO")
        cto = User.objects.create(username="cto", role="CTO")
        ops = User.objects.create(username="ops", role="OPERATION_MANAGER", reporting_manager=coo)
        clerk = User.objects.create(username="clerk", role="HR", reporting_manager=self.hr)
        no, yes = "PENDING", "APPROVED"
        for reviewer, employee, expected in (
            (coo, self.ali, (no, yes)),
            (coo, ops, (yes, no)),
            (cto, self.other, (yes, no)),
            (self.hr, clerk, (yes, yes)),
        ):
            leave = self.leave(employee)
            self.assertEqual(self.review(reviewer, leave).status_code, 200)
            leave.refresh_from_db()
            self.assertEqual((leave.manager_status, leave.hr_status), expected, reviewer.username)

    def test_leaves_reviewed_before_the_two_sides_existed(self):
        migration = import_module("apps.leaves.migrations.0004_separate_approvals")
        leaves = [
            (self.leave(self.ali, status="APPROVED"), self.lead, ("APPROVED", "PENDING")),
            (self.leave(self.ali, status="REJECTED"), self.hr, ("PENDING", "REJECTED")),
            (self.leave(self.sara), None, ("PENDING", "PENDING")),
        ]
        for leave, reviewer, _ in leaves:
            leave.reviewed_by_id = reviewer and reviewer.id
            leave.save()
        migration.split_decisions(apps, None)
        for leave, reviewer, expected in leaves:
            leave.refresh_from_db()
            self.assertEqual((leave.manager_status, leave.hr_status), expected)
            self.assertIn(reviewer and reviewer.id, (leave.manager_reviewed_by_id, leave.hr_reviewed_by_id))

    def test_nobody_reviews_or_changes_their_own_reviewed_leave(self):
        own = self.leave(self.hr)
        self.assertEqual(self.review(self.hr, own).status_code, 403)
        self.assertEqual(self.review(self.hr2, own).status_code, 200)
        self.client.force_authenticate(self.hr)
        self.assertEqual(
            self.client.patch(f"{URL}{own.id}/", {"reason": "x"}, format="json").status_code, 403)

    def test_status_is_required_and_plain_manager_cannot_edit(self):
        leave = self.leave(self.sara)
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.post(f"{URL}{leave.id}/review/", {}, format="json").status_code, 400)
        self.assertEqual(
            self.client.patch(f"{URL}{leave.id}/", {"reason": "x"}, format="json").status_code, 403)
        self.assertEqual(self.client.delete(f"{URL}{leave.id}/").status_code, 403)

    def test_operation_manager_sees_all_but_approves_none(self):
        ops = User.objects.create(username="ops", role="OPERATION_MANAGER")
        leave = self.leave(self.ali)
        self.assertFalse(self.rows(ops)[leave.id]["can_review"])
        self.assertEqual(self.review(ops, leave).status_code, 403)


class PaidLeaveTests(LeaveTestCase):
    """12 Jan 2026 is a Monday; 17 and 18 Jan are a weekend."""

    def split(self, leave):
        row = self.rows(self.hr)[leave.id]
        return row["paid_days"], row["unpaid_days"]

    def test_one_paid_day_and_the_rest_unpaid(self):
        self.assertEqual(self.split(self.leave(self.ali)), (1, 0))
        self.assertEqual(self.split(self.leave(self.ali, "2026-01-12", "2026-01-14")), (1, 2))

    def test_second_leave_in_a_month_is_unpaid(self):
        first = self.leave(self.ali, "2026-01-20", status="APPROVED")
        earlier_dates = self.leave(self.ali, "2026-01-05")
        self.assertEqual(self.split(earlier_dates), (0, 1))
        self.approve(earlier_dates)
        # The leave approved first keeps the paid day.
        self.assertEqual(self.split(first), (1, 0))
        self.assertEqual(self.split(earlier_dates), (0, 1))

    def test_every_month_and_employee_has_its_own_day(self):
        self.leave(self.ali, "2026-01-12", status="APPROVED")
        self.assertEqual(self.split(self.leave(self.ali, "2026-02-02")), (1, 0))
        self.assertEqual(self.split(self.leave(self.sara, "2026-01-12")), (1, 0))
        # Friday 30 Jan and Monday 2 Feb: one day in each month.
        self.assertEqual(self.split(self.leave(self.sara, "2026-01-30", "2026-02-02")), (2, 0))

    def test_other_types_are_unpaid(self):
        for leave_type in ("OTHER", "UNPAID"):
            with self.subTest(leave_type=leave_type):
                self.assertEqual(
                    self.split(self.leave(self.ali, status="APPROVED", leave_type=leave_type)), (0, 1))
        # None of those used up the month's paid casual day.
        self.assertEqual(self.split(self.leave(self.ali)), (1, 0))

    def test_yearly_allowances(self):
        # All but one paid day: 12 to 22 Jan is 9 working days, 12 to 26 Jan is 11.
        for leave_type, end, days in (("ANNUAL", "2026-01-22", 9), ("STUDY", "2026-01-22", 9), ("SICK", "2026-01-26", 11)):
            with self.subTest(leave_type=leave_type):
                self.assertEqual(self.split(self.leave(
                    self.ali, "2026-01-12", end, "APPROVED", leave_type)), (days, 0))
                last = self.leave(self.ali, "2026-03-02", "2026-03-04", leave_type=leave_type)
                self.assertEqual(self.split(last), (1, 2))
                row = self.rows(self.lead)[last.id]
                self.assertEqual((row["balance"]["taken"], row["balance"]["remaining"]), (days, 1))
                self.approve(last)
                self.assertEqual(self.split(last), (1, 2))
                self.assertEqual(self.split(
                    self.leave(self.ali, "2026-06-01", leave_type=leave_type)), (0, 1))
                # A new year starts again; 31 Dec still belongs to the old one.
                self.assertEqual(self.split(self.leave(
                    self.ali, "2026-12-31", "2027-01-04", leave_type=leave_type)), (2, 1))
        # Casual leave has its own allowance.
        self.assertEqual(self.split(self.leave(self.ali)), (1, 0))

    def test_casual_leave_is_one_day_once_a_month(self):
        def apply(start, end=None, user=self.ali):
            self.client.force_authenticate(user)
            return self.client.post(URL, {
                "leave_type": "CASUAL", "start_date": start, "end_date": end or start}, format="json")

        self.assertIn("one working day", str(apply("2026-01-12", "2026-01-13").data))
        self.assertEqual(apply("2026-01-17").status_code, 400)  # Saturday
        first = apply("2026-01-12")
        self.assertEqual((first.status_code, first.data["paid_days"]), (201, 1))
        self.assertIn("January 2026 is already used", str(apply("2026-01-30").data))
        # Another month and another employee have their own.
        self.assertEqual(apply("2026-02-02").status_code, 201)
        self.assertEqual(apply("2026-01-30", user=self.sara).status_code, 201)
        # Moving it is fine, but not into a month that is taken.
        self.client.force_authenticate(self.ali)
        for day, status in (("2026-01-14", 200), ("2026-02-10", 400)):
            self.assertEqual(self.client.patch(
                f"{URL}{first.data['id']}/", {"start_date": day, "end_date": day}, format="json").status_code, status)
        # A rejected one can be applied for again.
        self.review(self.hr, LeaveRequest.objects.get(id=first.data["id"]), "REJECTED")
        self.assertEqual(apply("2026-01-30").status_code, 201)

    def test_casual_balance_shows_the_whole_year(self):
        for month in ("01", "02", "03"):
            self.leave(self.ali, f"2026-{month}-12", status="APPROVED")
        self.leave(self.ali, "2025-12-10", status="APPROVED")
        self.client.force_authenticate(self.ali)
        with mock.patch("apps.leaves.views.timezone.localdate", return_value=date(2026, 3, 25)):
            casual = self.client.get(f"{URL}balance/").data["leaves"][0]
        self.assertEqual((casual["taken"], casual["remaining"], casual["taken_this_year"]), (1, 0, 3))

    def test_ten_annual_days_together(self):
        self.client.force_authenticate(self.ali)

        def apply(end, leave_type="ANNUAL"):
            return self.client.post(URL, {
                "leave_type": leave_type, "start_date": "2026-01-12", "end_date": end}, format="json")

        # Monday 12 to Friday 23 Jan is ten working days, Monday 26 the eleventh.
        ten = apply("2026-01-25")
        self.assertEqual((ten.status_code, ten.data["paid_days"], ten.data["unpaid_days"]), (201, 10, 0))
        eleven = apply("2026-01-26")
        self.assertEqual(eleven.status_code, 400)
        self.assertIn("at most 10 annual", str(eleven.data))
        self.assertEqual(self.client.patch(
            f"{URL}{ten.data['id']}/", {"end_date": "2026-01-26"}, format="json").status_code, 400)
        self.assertEqual(apply("2026-01-26", "SICK").status_code, 201)

    def test_rejected_and_weekends_do_not_use_the_paid_day(self):
        self.assertEqual(self.split(self.leave(self.ali, status="REJECTED")), (0, 0))
        self.assertEqual(self.split(self.leave(self.ali, "2026-01-17", "2026-01-18")), (0, 0))
        self.assertEqual(self.split(self.leave(self.ali, "2026-01-16", "2026-01-19")), (1, 1))

    def test_balance(self):
        self.client.force_authenticate(self.ali)
        with mock.patch("apps.leaves.views.timezone.localdate", return_value=date(2026, 1, 25)):
            def balance():
                return {row["leave_type"]: (row["per"], row["allowed"], row["taken"], row["remaining"])
                        for row in self.client.get(f"{URL}balance/").data["leaves"]}

            self.assertEqual(balance(), {
                "CASUAL": ("month", 1, 0, 1), "ANNUAL": ("year", 10, 0, 10), "SICK": ("year", 12, 0, 12),
                "STUDY": ("year", 10, 0, 10)})
            self.leave(self.ali, "2026-01-12", "2026-01-14", status="APPROVED")
            self.leave(self.ali, "2026-03-02", "2026-03-03", status="APPROVED", leave_type="SICK")
            self.leave(self.ali, "2026-04-06", leave_type="SICK")
            self.leave(self.ali, "2025-12-15", status="APPROVED", leave_type="ANNUAL")
            self.leave(self.sara, status="APPROVED", leave_type="ANNUAL")
            # Only their own, approved, and of this month or year.
            self.assertEqual(balance(), {
                "CASUAL": ("month", 1, 3, 0), "ANNUAL": ("year", 10, 0, 10), "SICK": ("year", 12, 2, 10),
                "STUDY": ("year", 10, 0, 10)})
            data = self.client.get(f"{URL}balance/").data
            self.assertEqual((data["short_allowed"], data["short_remaining"]), (3, 3))

    def test_absurdly_long_leave_is_rejected(self):
        self.client.force_authenticate(self.ali)
        res = self.client.post(URL, {
            "leave_type": "SICK", "start_date": "2026-01-12", "end_date": "9999-01-01"}, format="json")
        self.assertEqual(res.status_code, 400)


class ShortLeaveTests(LeaveTestCase):
    def setUp(self):
        self.set_now(datetime(2026, 1, 2, 9, 0))

    def set_now(self, now):
        patcher = mock.patch("django.utils.timezone.now", return_value=timezone.make_aware(now))
        patcher.start()
        self.addCleanup(patcher.stop)

    def apply(self, day="2026-01-12", start="10:00", end="12:00", user=None, **extra):
        self.client.force_authenticate(user or self.ali)
        return self.client.post(URL, {
            "leave_type": "SHORT", "start_date": day, "end_date": day,
            "start_time": start, "end_time": end, **extra}, format="json")

    def test_three_a_month_then_refused(self):
        first = self.apply("2026-01-05")
        self.assertEqual(first.status_code, 201)
        for day in ("2026-01-06", "2026-01-07"):
            self.assertEqual(self.apply(day).status_code, 201)
        refused = self.apply("2026-01-08")
        self.assertEqual(refused.status_code, 400)
        self.assertIn("already used", str(refused.data))
        # Another month and another employee have their own three.
        self.assertEqual(self.apply("2026-02-02").status_code, 201)
        self.assertEqual(self.apply("2026-01-08", user=self.other).status_code, 201)
        # Editing one of the three is fine, and a rejected one frees its place.
        self.client.force_authenticate(self.ali)
        self.assertEqual(self.client.patch(
            f"{URL}{first.data['id']}/", {"end_time": "11:00"}, format="json").status_code, 200)
        self.review(self.hr, LeaveRequest.objects.get(id=first.data["id"]), "REJECTED")
        self.assertEqual(self.apply("2026-01-08").status_code, 201)

    def test_bad_times_are_refused(self):
        for start, end in (("12:00", "10:00"), ("10:00", "10:00"), ("10:00", "10:29"),
                           ("09:29", "11:00"), ("16:00", "17:31"), (None, None)):
            with self.subTest(start=start, end=end):
                self.assertEqual(self.apply(start=start, end=end).status_code, 400)
        self.assertEqual(self.apply(end_date="2026-01-13").status_code, 400)
        for day_off in ("2026-01-10", "2026-01-11"):
            self.assertIn("already off", str(self.apply(day_off).data))

    def test_from_half_an_hour_to_as_long_as_needed(self):
        self.assertEqual(self.apply(start="14:00", end="14:30").status_code, 201)
        self.assertEqual(self.apply("2026-01-13", start="09:30", end="17:30").status_code, 201)

    def test_must_be_applied_for_before_it_starts(self):
        self.set_now(datetime(2026, 1, 12, 14, 0))
        self.assertEqual(self.apply(start="14:00", end="15:00").status_code, 400)
        self.assertEqual(self.apply("2026-01-09").status_code, 400)
        leave = self.apply(start="14:01", end="15:00")
        self.assertEqual(leave.status_code, 201)
        url = f"{URL}{leave.data['id']}/"
        self.assertEqual(self.client.patch(url, {"start_time": "13:00"}, format="json").status_code, 400)
        # Other changes are still possible once it has started.
        self.set_now(datetime(2026, 1, 12, 14, 30))
        self.assertEqual(self.client.patch(url, {"reason": "bank"}, format="json").status_code, 200)

    def test_does_not_count_as_a_leave_day(self):
        res = self.apply()
        self.assertEqual((res.data["paid_days"], res.data["unpaid_days"]), (0, 0))
        self.approve(LeaveRequest.objects.get(id=res.data["id"]))
        casual = self.leave(self.ali)
        self.assertEqual(self.rows(self.hr)[casual.id]["paid_days"], 1)

    def test_goes_to_line_manager_with_the_time(self):
        self.apply()
        message = Notification.objects.get(recipient_id=self.lead.id).message
        self.assertIn("short leave (12 Jan 2026, 10:00 AM to 12:00 PM)", message)

    def test_times_are_dropped_from_full_day_leave(self):
        self.client.force_authenticate(self.ali)
        res = self.client.post(URL, {
            "leave_type": "SICK", "start_date": "2026-01-12", "end_date": "2026-01-12",
            "start_time": "10:00", "end_time": "11:00"}, format="json")
        self.assertEqual((res.status_code, res.data["start_time"]), (201, None))


class AttendanceTests(LeaveTestCase):
    """Approved leave shows in attendance. 12 Jan 2026 is a Monday."""

    def status(self, day=12, user=None):
        row = Attendance.objects.filter(employee_id=(user or self.ali).id, date=date(2026, 1, day)).first()
        return row and row.status

    def record(self, status, check_in=(11, 0), day=12):
        return Attendance.objects.create(
            employee_id=self.ali.id, employee_username="ali", date=date(2026, 1, day), status=status,
            check_in=check_in and timezone.make_aware(datetime(2026, 1, day, *check_in)))

    def attend(self, action, hour, minute=0):
        self.client.force_authenticate(self.ali)
        now = timezone.make_aware(datetime(2026, 1, 12, hour, minute))
        with mock.patch("django.utils.timezone.now", return_value=now):
            return self.client.post(f"/api/attendance/attendance/{action}/")

    def short(self, **kwargs):
        leave = self.leave(self.ali, leave_type="SHORT", **kwargs)
        LeaveRequest.objects.filter(id=leave.id).update(start_time="14:00", end_time="15:00")
        return leave

    def test_approved_leave_shows_as_leave(self):
        self.record("ABSENT", check_in=None)
        leave = self.leave(self.ali, "2026-01-09", "2026-01-13", leave_type="SICK")
        self.assertEqual(self.status(), "ABSENT")
        self.review(self.lead, leave)
        self.assertEqual([self.status(12), self.status(13)], ["ABSENT", None])  # HR has not approved yet
        self.review(self.hr, leave)
        self.assertEqual([self.status(d) for d in (8, 9, 10, 11, 12, 13, 14)],
                         [None, "LEAVE", None, None, "LEAVE", "LEAVE", None])

    def test_rejected_leave_changes_nothing(self):
        self.record("ABSENT", check_in=None)
        self.review(self.hr, self.leave(self.ali, "2026-01-12", "2026-01-13"), "REJECTED")
        self.assertEqual([self.status(12), self.status(13)], ["ABSENT", None])

    def test_coming_in_on_a_leave_day_is_present(self):
        self.approve(self.leave(self.ali))
        self.assertEqual(self.attend("check_out", 9).status_code, 400)
        res = self.attend("check_in", 11)
        self.assertEqual((res.status_code, res.data["status"]), (200, "PRESENT"))
        self.assertIsNotNone(res.data["check_in"])

    def test_short_leave_is_never_late_or_absent(self):
        self.approve(self.short())
        self.assertEqual(self.status(), "SHORT_LEAVE")
        res = self.attend("check_in", 11)
        self.assertEqual((res.status_code, res.data["status"]), (200, "SHORT_LEAVE"))
        self.assertEqual(self.attend("check_in", 12).status_code, 400)
        self.assertEqual(self.attend("check_out", 17, 30).data["status"], "SHORT_LEAVE")

    def test_short_leave_approved_after_a_late_check_in(self):
        self.assertEqual(self.attend("check_in", 11).data["status"], "LATE")
        leave = self.short()
        self.assertEqual(self.status(), "LATE")
        self.approve(leave)
        self.assertEqual(self.status(), "SHORT_LEAVE")

    def test_half_day_stays_half_day(self):
        self.record("HALF_DAY")
        self.approve(self.short())
        self.assertEqual(self.status(), "HALF_DAY")

    def test_marking_absent_on_an_approved_leave_shows_leave(self):
        self.approve(self.leave(self.ali))
        row = Attendance.objects.get(employee_id=self.ali.id)
        self.client.force_authenticate(self.hr)
        res = self.client.patch(f"/api/attendance/attendance/{row.id}/", {"status": "ABSENT"}, format="json")
        self.assertEqual((res.status_code, res.data["status"]), (200, "LEAVE"))

    def test_changing_or_deleting_an_approved_leave(self):
        admin = User.objects.create(username="boss", role="ADMIN", is_superuser=True)
        full = self.leave(self.ali, "2026-01-12", "2026-01-13", leave_type="SICK")
        self.approve(full)
        self.client.force_authenticate(admin)
        res = self.client.patch(f"{URL}{full.id}/", {"start_date": "2026-01-13", "end_date": "2026-01-14"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual([self.status(d) for d in (12, 13, 14)], [None, "LEAVE", "LEAVE"])
        self.assertEqual(self.client.delete(f"{URL}{full.id}/").status_code, 204)
        self.assertEqual(Attendance.objects.count(), 0)
        # Without the short leave an 11:00 arrival is late again.
        self.record("LATE")
        short = self.short()
        self.approve(short)
        self.client.force_authenticate(admin)
        self.client.delete(f"{URL}{short.id}/")
        self.assertEqual(self.status(), "LATE")
        # ...unless the full eight hours were worked.
        Attendance.objects.update(
            status="SHORT_LEAVE", check_out=timezone.make_aware(datetime(2026, 1, 12, 19, 0)))
        leave_days.refresh(self.ali.id, [date(2026, 1, 12)])
        self.assertEqual(self.status(), "PRESENT")

    def test_coming_leave_is_not_listed_as_attendance_yet(self):
        today = timezone.localdate()
        for days in (0, 3):
            Attendance.objects.create(employee_id=self.ali.id, employee_username="ali",
                                      date=today + timedelta(days=days), status="LEAVE")
        self.client.force_authenticate(self.ali)
        rows = self.client.get("/api/attendance/attendance/").data["results"]
        self.assertEqual([row["date"] for row in rows], [today.isoformat()])
