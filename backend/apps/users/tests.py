from django.utils import timezone
from rest_framework.test import APITestCase

from apps.attendance.models import Attendance
from apps.chat.models import Conversation, Message
from apps.employees.models import EmployeeProfile
from apps.leaves.models import LeaveRequest
from apps.payroll.models import Payslip
from apps.reports.models import DailyReport
from apps.tasks.models import Task

from .models import CustomRole, Department, User


class OperationManagerAccessTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ops = Department.objects.get(code="OPERATIONS")
        cls.manager = User.objects.create(
            username="ops", role="OPERATION_MANAGER", department=cls.ops)
        cls.staff = []
        today = timezone.localdate()
        for code in ("SALES", "DEV"):
            dept = Department.objects.get(code=code)
            emp = User.objects.create(username=code.lower(), role="EMPLOYEE", department=dept)
            cls.staff.append(emp)
            owner = {"employee_id": emp.id, "employee_username": emp.username, "department_id": dept.id}
            Task.objects.create(
                title=code, assigned_to_id=emp.id, assigned_to_username=emp.username,
                department_id=dept.id, created_by_id=emp.id)
            Attendance.objects.create(date=today, **owner)
            LeaveRequest.objects.create(
                leave_type="CASUAL", start_date=today, end_date=today, reason="x", **owner)
            DailyReport.objects.create(report_date=today, summary="x", hours_worked=8, **owner)

    def setUp(self):
        self.client.force_authenticate(self.manager)

    def ids(self, url, field):
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200, url)
        return {row[field] for row in res.data["results"]}

    def test_sees_records_of_every_department(self):
        staff = {e.id for e in self.staff}
        for url, field in (
            ("/api/auth/employees/", "id"),
            ("/api/tasks/tasks/", "assigned_to_id"),
            ("/api/attendance/attendance/", "employee_id"),
            ("/api/leaves/leaves/", "employee_id"),
            ("/api/reports/reports/", "employee_id"),
        ):
            with self.subTest(url=url):
                self.assertLessEqual(staff, self.ids(url, field))

    def test_other_peoples_records_are_view_only(self):
        emp = self.staff[0]
        chat = Conversation.objects.create(participant_ids=[emp.id, self.staff[1].id])
        message = Message.objects.create(
            conversation=chat, sender_id=emp.id, sender_username=emp.username, text="hi")
        urls = {
            f"/api/leaves/leaves/{LeaveRequest.objects.get(employee_id=emp.id).id}/": {"reason": "y"},
            f"/api/reports/reports/{DailyReport.objects.get(employee_id=emp.id).id}/": {"summary": "y"},
            f"/api/attendance/attendance/{Attendance.objects.get(employee_id=emp.id).id}/": {"status": "LATE"},
            f"/api/chat/conversations/{chat.id}/": {"participant_ids": [self.manager.id]},
            f"/api/chat/messages/{message.id}/": {"text": "y"},
        }
        for url, change in urls.items():
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
                self.assertEqual(self.client.patch(url, change, format="json").status_code, 403)
                self.assertEqual(self.client.delete(url).status_code, 403)
        for url, body in (
            (f"/api/leaves/leaves/{LeaveRequest.objects.get(employee_id=emp.id).id}/review/", {"status": "APPROVED"}),
            (f"/api/reports/reports/{DailyReport.objects.get(employee_id=emp.id).id}/review/", {}),
            ("/api/chat/messages/", {"conversation": chat.id, "text": "y"}),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.post(url, body, format="json").status_code, 403)

    def test_assigns_and_changes_tasks_of_every_department(self):
        people = {p["id"] for p in self.client.get("/api/auth/employees/directory/?for=tasks").data}
        self.assertLessEqual({e.id for e in self.staff}, people)
        first, second = self.staff
        for emp in self.staff:
            res = self.client.post("/api/tasks/tasks/", {
                "title": "t", "assigned_to_id": emp.id, "assigned_to_username": emp.username,
                "department_id": emp.department_id}, format="json")
            self.assertEqual((res.status_code, res.data.get("assigned_to_id")), (201, emp.id))
        url = f"/api/tasks/tasks/{Task.objects.get(assigned_to_id=first.id, title='SALES').id}/"
        res = self.client.patch(url, {
            "assigned_to_id": second.id, "assigned_to_username": second.username}, format="json")
        self.assertEqual((res.status_code, res.data.get("assigned_to_id")), (200, second.id))
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_can_still_work_on_own_records(self):
        today = str(timezone.localdate())
        res = self.client.post("/api/leaves/leaves/", {
            "leave_type": "SICK", "start_date": today, "end_date": today, "reason": "x"}, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(self.client.delete(f"/api/leaves/leaves/{res.data['id']}/").status_code, 204)

    def test_hr_can_still_assign_tasks_and_review_reports(self):
        hr = User.objects.create(username="hr", role="HR")
        self.client.force_authenticate(hr)
        emp = self.staff[0]
        res = self.client.post("/api/tasks/tasks/", {
            "title": "t", "assigned_to_id": emp.id, "assigned_to_username": emp.username,
        }, format="json")
        self.assertEqual((res.status_code, res.data.get("assigned_to_id")), (201, emp.id))
        report = DailyReport.objects.get(employee_id=emp.id)
        self.assertEqual(self.client.post(f"/api/reports/reports/{report.id}/review/").status_code, 200)

    def test_employee_accounts_and_departments_are_read_only(self):
        self.assertEqual(self.client.get("/api/auth/departments/").status_code, 200)
        url = f"/api/auth/employees/{self.staff[0].id}/"
        for res in (
            self.client.patch(url, {"email": "new@example.com"}, format="json"),
            self.client.delete(url),
            self.client.post("/api/auth/employees/", {}, format="json"),
            self.client.post("/api/auth/departments/", {"name": "N", "code": "N"}, format="json"),
        ):
            self.assertEqual(res.status_code, 403)

    def test_does_not_see_other_salaries(self):
        self.assertFalse(self.manager.can_manage_payroll)
        emp = self.staff[0]
        Payslip.objects.create(
            employee_id=emp.id, employee_username=emp.username, month="2026-07-01",
            basic_salary=1, net_pay=1, generated_by_id=emp.id)
        self.assertEqual(self.ids("/api/payroll/payslips/", "employee_id"), set())

    def test_hr_can_give_someone_the_role(self):
        hr = User.objects.create(username="hr", role="HR")
        User.objects.create(username="chief", role="COO")
        self.client.force_authenticate(hr)
        res = self.client.patch(
            f"/api/auth/employees/{self.staff[0].id}/", {"role": "OPERATION_MANAGER"}, format="json")
        self.assertEqual((res.status_code, res.data.get("role")), (200, "OPERATION_MANAGER"))

    def test_plain_employee_still_sees_only_own_records(self):
        emp = self.staff[0]
        self.client.force_authenticate(emp)
        self.assertEqual(self.ids("/api/tasks/tasks/", "assigned_to_id"), {emp.id})
        self.assertEqual(self.ids("/api/leaves/leaves/", "employee_id"), {emp.id})


class DepartmentScopeFixture:
    LISTS = (
        ("/api/auth/employees/", "id"),
        ("/api/employees/profiles/", "user_id"),
        ("/api/tasks/tasks/", "assigned_to_id"),
        ("/api/attendance/attendance/", "employee_id"),
        ("/api/leaves/leaves/", "employee_id"),
        ("/api/reports/reports/", "employee_id"),
    )

    @classmethod
    def setUpTestData(cls):
        cls.dev_dept = Department.objects.get(code="DEV")
        # The CTO's own account is outside Development on purpose.
        cls.cto = User.objects.create(
            username="cto", role="CTO", department=Department.objects.get(code="ADMIN"))
        cls.dev = cls.add_employee("dev", cls.dev_dept)
        cls.sales = cls.add_employee("sales", Department.objects.get(code="SALES"))
        cls.marketing = cls.add_employee("marketing", Department.objects.get(code="MARKETING"))
        cls.nobody = cls.add_employee("nobody", None)
        cls.head = User.objects.create(username="head", role="BUSINESS_HEAD")

    @staticmethod
    def add_employee(name, dept):
        emp = User.objects.create(username=name, role="EMPLOYEE", department=dept)
        today = timezone.localdate()
        dept_id = dept.id if dept else None
        owner = {"employee_id": emp.id, "employee_username": name, "department_id": dept_id}
        EmployeeProfile.objects.create(
            user_id=emp.id, username=name, department_id=dept_id, employee_code=name)
        Task.objects.create(
            title=name, assigned_to_id=emp.id, assigned_to_username=name,
            department_id=dept_id, created_by_id=emp.id)
        Attendance.objects.create(date=today, **owner)
        LeaveRequest.objects.create(
            leave_type="CASUAL", start_date=today, end_date=today, reason="x", **owner)
        DailyReport.objects.create(report_date=today, summary="x", hours_worked=8, **owner)
        return emp

    def ids(self, url, field):
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200, url)
        return {row[field] for row in res.data["results"]} - {self.cto.id, self.head.id}


class CtoDevelopmentScopeTests(DepartmentScopeFixture, APITestCase):
    def setUp(self):
        self.client.force_authenticate(self.cto)

    def test_sees_developers_only(self):
        for url, field in self.LISTS:
            with self.subTest(url=url):
                self.assertEqual(self.ids(url, field), {self.dev.id})
        csv = self.client.get("/api/attendance/attendance/export_csv/").content.decode()
        self.assertIn("dev", csv)
        self.assertNotIn("sales", csv)

    def test_sees_nobody_when_development_department_is_missing(self):
        Department.objects.filter(code="DEV").update(code="OLD")
        for url, field in self.LISTS:
            with self.subTest(url=url):
                self.assertEqual(self.ids(url, field), set())

    def test_does_not_see_other_peoples_chats(self):
        Conversation.objects.create(participant_ids=[self.dev.id, self.sales.id])
        self.assertEqual(self.client.get("/api/chat/conversations/").data["count"], 0)

    def test_can_assign_tasks_to_developers_and_self_only(self):
        for emp, expected in ((self.dev, 201), (self.cto, 201), (self.sales, 400), (self.nobody, 400)):
            with self.subTest(emp=emp.username):
                res = self.client.post("/api/tasks/tasks/", {
                    "title": "t", "assigned_to_id": emp.id, "assigned_to_username": emp.username,
                }, format="json")
                self.assertEqual(res.status_code, expected)

    def test_employee_accounts_are_read_only(self):
        url = f"/api/auth/employees/{self.dev.id}/"
        self.assertEqual(self.client.patch(url, {"first_name": "X"}, format="json").status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)

    def test_cannot_change_departments(self):
        url = f"/api/auth/departments/{self.sales.department_id}/"
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.patch(url, {"code": "X"}, format="json").status_code, 403)

    def test_ceo_and_hr_still_see_every_employee(self):
        for role in ("CEO", "HR"):
            with self.subTest(role=role):
                self.client.force_authenticate(User.objects.create(username=role, role=role))
                self.assertLessEqual(
                    {self.dev.id, self.sales.id}, self.ids("/api/auth/employees/", "id"))


class MyProfileTests(APITestCase):
    def test_every_user_without_an_employee_code_gets_a_profile(self):
        for name in ("one", "two", "three"):
            with self.subTest(name=name):
                self.client.force_authenticate(User.objects.create(username=name))
                for _ in range(2):
                    self.assertEqual(self.client.get("/api/auth/my-profile/").status_code, 200)
        self.assertEqual(EmployeeProfile.objects.count(), 3)

    def test_first_save_works_before_the_profile_was_opened(self):
        for name in ("one", "two"):
            self.client.force_authenticate(User.objects.create(username=name))
            res = self.client.patch("/api/auth/my-profile/", {"bio": "hi"}, format="json")
            self.assertEqual((res.status_code, res.data["employee_profile"]["bio"]), (200, "hi"))

    def test_blank_code_sent_to_the_api_is_stored_as_null(self):
        self.client.force_authenticate(User.objects.create(username="hr", role="HR"))
        for name in ("one", "two"):
            emp = User.objects.create(username=name)
            res = self.client.post(
                "/api/employees/profiles/", {"user_id": emp.id, "employee_code": ""}, format="json")
            self.assertEqual(res.status_code, 201)
        self.assertEqual(EmployeeProfile.objects.filter(employee_code=None).count(), 2)


class CeoEditTests(APITestCase):
    def test_ceo_can_edit_details_but_not_roles(self):
        emp = User.objects.create(username="emp")
        self.client.force_authenticate(User.objects.create(username="ceo", role="CEO"))
        url = f"/api/auth/employees/{emp.id}/"
        self.assertEqual(self.client.patch(url, {"first_name": "X"}, format="json").status_code, 200)
        self.assertEqual(self.client.patch(url, {"role": "HR"}, format="json").status_code, 400)


class DuplicateRecordTests(APITestCase):
    """Submitting the same thing twice is a 400 with a reason, not a crash."""
    def assert_second_rejected(self, url, first, second=None):
        self.assertEqual(self.client.post(url, first, format="json").status_code, 201)
        self.assertEqual(self.client.post(url, second or first, format="json").status_code, 400)

    def setUp(self):
        self.hr = User.objects.create(username="hr", role="HR")
        self.client.force_authenticate(self.hr)

    def test_daily_report(self):
        url = "/api/reports/reports/"
        self.assert_second_rejected(url, {"report_date": "2026-01-05", "summary": "x", "hours_worked": 8})
        report = DailyReport.objects.get()
        res = self.client.patch(f"{url}{report.id}/", {"report_date": "2026-01-05", "summary": "y"}, format="json")
        self.assertEqual(res.status_code, 200)

    def test_payslip(self):
        self.assert_second_rejected("/api/payroll/payslips/", {
            "employee_id": self.hr.id, "employee_username": "hr", "month": "2026-01-01", "basic_salary": 10})

    def test_attendance(self):
        self.assert_second_rejected("/api/attendance/attendance/", {
            "employee_id": self.hr.id, "date": "2026-01-05", "status": "PRESENT"})

    def test_custom_role(self):
        self.assert_second_rejected("/api/auth/roles/", {"name": "Shift Lead"}, {"name": "shift-lead"})


class BusinessHeadScopeTests(DepartmentScopeFixture, APITestCase):
    def setUp(self):
        self.client.force_authenticate(self.head)

    def test_sees_sales_and_marketing_only(self):
        for url, field in self.LISTS:
            with self.subTest(url=url):
                self.assertEqual(self.ids(url, field), {self.sales.id, self.marketing.id})
        csv = self.client.get("/api/attendance/attendance/export_csv/").content.decode()
        self.assertIn("sales", csv)
        self.assertIn("marketing", csv)
        self.assertNotIn("dev", csv)

    def review(self, app, model, emp):
        record = model.objects.get(employee_id=emp.id)
        return self.client.post(
            f"/api/{app}/{app}/{record.id}/review/", {"status": "APPROVED"}, format="json").status_code

    def test_reviews_leaves_and_reports_of_own_departments_only(self):
        for emp, expected in ((self.sales, 200), (self.marketing, 200), (self.dev, 404)):
            with self.subTest(emp=emp.username):
                self.assertEqual(self.review("leaves", LeaveRequest, emp), expected)
                self.assertEqual(self.review("reports", DailyReport, emp), expected)
        self.assertEqual(
            set(LeaveRequest.objects.filter(manager_status="APPROVED").values_list("employee_id", flat=True)),
            {self.sales.id, self.marketing.id})

    def test_cannot_approve_own_leave(self):
        today = timezone.localdate()
        LeaveRequest.objects.create(
            employee_id=self.head.id, employee_username="head", leave_type="SICK",
            start_date=today, end_date=today)
        self.assertEqual(self.review("leaves", LeaveRequest, self.head), 403)

    def test_assigns_and_moves_tasks_within_own_departments_only(self):
        url = "/api/tasks/tasks/"
        for emp, expected in ((self.sales, 201), (self.marketing, 201), (self.dev, 400), (self.nobody, 400)):
            with self.subTest(emp=emp.username):
                res = self.client.post(url, {
                    "title": "t", "assigned_to_id": emp.id, "assigned_to_username": emp.username}, format="json")
                self.assertEqual(res.status_code, expected)
        task = Task.objects.get(assigned_to_id=self.sales.id, title="sales")
        for emp, expected in ((self.marketing, 200), (self.dev, 400)):
            res = self.client.patch(f"{url}{task.id}/", {
                "assigned_to_id": emp.id, "assigned_to_username": emp.username}, format="json")
            self.assertEqual(res.status_code, expected)
        task.refresh_from_db()
        self.assertEqual(task.department_id, self.marketing.department_id)

    def test_corrects_attendance_of_own_departments_only(self):
        for emp, expected in ((self.sales, 200), (self.dev, 404)):
            record = Attendance.objects.get(employee_id=emp.id)
            res = self.client.patch(
                f"/api/attendance/attendance/{record.id}/", {"status": "LATE"}, format="json")
            self.assertEqual(res.status_code, expected)

    def test_employee_accounts_stay_read_only(self):
        url = f"/api/auth/employees/{self.sales.id}/"
        self.assertEqual(self.client.patch(url, {"first_name": "y"}, format="json").status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)

    def test_no_access_to_chats_or_salaries_of_others(self):
        Conversation.objects.create(participant_ids=[self.sales.id, self.marketing.id])
        Payslip.objects.create(
            employee_id=self.sales.id, employee_username="sales", month="2026-07-01",
            basic_salary=1, net_pay=1, generated_by_id=self.sales.id)
        for url in ("/api/chat/conversations/", "/api/payroll/payslips/"):
            self.assertEqual(self.client.get(url).data["count"], 0)


class OperationsReportRoleTests(DepartmentScopeFixture, APITestCase):
    """Information Security and Project Manager: Development, under the Operation Manager."""
    ROLES = ("INFORMATION_SECURITY", "PROJECT_MANAGER")
    URL = "/api/auth/employees/"

    def setUp(self):
        self.hr = User.objects.create(username="hr", role="HR")
        self.ops = User.objects.create(username="ops", role="OPERATION_MANAGER")
        self.client.force_authenticate(self.hr)

    def create(self, role, **fields):
        return self.client.post(self.URL, {
            "username": role.lower(), "email": f"{role.lower()}@example.com", "role": role,
            "password": "a-Long-pass-9", **fields}, format="json")

    def test_department_and_manager_are_set(self):
        sales = Department.objects.get(code="SALES")
        for role in self.ROLES:
            with self.subTest(role=role):
                res = self.create(role, department=sales.id, reporting_manager=self.hr.id)
                self.assertEqual(res.status_code, 201, res.data)
                self.assertEqual((res.data["department"], res.data["reporting_manager"]),
                                 (self.dev_dept.id, self.ops.id))

    def test_changing_an_existing_employee(self):
        url = f"{self.URL}{self.sales.id}/"
        res = self.client.patch(url, {"role": "PROJECT_MANAGER"}, format="json")
        self.assertEqual((res.data["department"], res.data["reporting_manager"]), (self.dev_dept.id, self.ops.id))
        # A second operation manager may be chosen, anyone else may not.
        other = User.objects.create(username="ops2", role="OPERATION_MANAGER")
        for manager, expected in ((other, other), (self.hr, self.ops)):
            res = self.client.patch(url, {"reporting_manager": manager.id}, format="json")
            self.assertEqual(res.data["reporting_manager"], expected.id)

    def test_needs_an_operation_manager(self):
        self.ops.delete()
        res = self.create("PROJECT_MANAGER")
        self.assertEqual(res.status_code, 400)
        self.assertIn("Operation Manager", str(res.data["role"]))

    def test_operation_manager_sees_everything_and_approves_leave(self):
        for role in self.ROLES:
            with self.subTest(role=role):
                emp = self.add_employee(role.lower(), self.dev_dept)
                self.client.force_authenticate(self.hr)
                self.client.patch(f"{self.URL}{emp.id}/", {"role": role}, format="json")
                self.client.force_authenticate(self.ops)
                for url, field in self.LISTS:
                    self.assertIn(emp.id, self.ids(f"{url}?page_size=100", field), url)
                leave = LeaveRequest.objects.get(employee_id=emp.id)
                res = self.client.post(f"/api/leaves/leaves/{leave.id}/review/", {"status": "APPROVED"}, format="json")
                self.assertEqual(res.status_code, 200)

    def test_operation_manager_reviews_only_their_reports(self):
        emp = self.add_employee("pm", self.dev_dept)
        User.objects.filter(id=emp.id).update(role="PROJECT_MANAGER", reporting_manager=self.ops)
        self.client.force_authenticate(self.ops)
        rows = {row["employee_id"]: row for row in self.client.get("/api/reports/reports/").data["results"]}
        for employee, status in ((emp, 200), (self.sales, 403)):
            self.assertEqual(rows[employee.id]["can_review"], status == 200)
            self.assertEqual(self.client.post(
                f"/api/reports/reports/{rows[employee.id]['id']}/review/", {}, format="json").status_code, status)

    def test_operation_manager_reports_to_the_coo(self):
        body = {"username": "ops3", "reporting_manager": self.hr.id}
        res = self.create("OPERATION_MANAGER", **body)
        self.assertEqual(res.status_code, 400)
        self.assertIn("COO", str(res.data["role"]))
        coo = User.objects.create(username="coo", role="COO")
        res = self.create("OPERATION_MANAGER", **body)
        self.assertEqual((res.status_code, res.data["reporting_manager"]), (201, coo.id))
        # The COO approves the operation manager's leave, and everyone else's.
        today = timezone.localdate()
        for employee_id, status in ((res.data["id"], 200), (self.sales.id, 200)):
            leave = LeaveRequest.objects.create(
                employee_id=employee_id, employee_username="x", leave_type="SICK", start_date=today, end_date=today)
            self.client.force_authenticate(coo)
            self.assertEqual(self.client.post(
                f"/api/leaves/leaves/{leave.id}/review/", {"status": "APPROVED"}, format="json").status_code, status)

    def test_they_only_see_their_own_records(self):
        for role in self.ROLES:
            with self.subTest(role=role):
                emp = self.add_employee(role.lower(), self.dev_dept)
                User.objects.filter(id=emp.id).update(role=role, reporting_manager=self.ops)
                self.client.force_authenticate(User.objects.get(id=emp.id))
                for url, field in self.LISTS:
                    self.assertEqual(self.ids(url, field), {emp.id}, url)


class CooFullAccessTests(DepartmentScopeFixture, APITestCase):
    def setUp(self):
        self.coo = User.objects.create(username="coo", role="COO")
        self.client.force_authenticate(self.coo)

    def test_sees_everything(self):
        everyone = {self.dev.id, self.sales.id, self.marketing.id, self.nobody.id}
        for url, field in self.LISTS:
            with self.subTest(url=url):
                self.assertLessEqual(everyone, self.ids(url, field))
        chat = Conversation.objects.create(participant_ids=[self.dev.id, self.sales.id])
        self.assertEqual(self.client.get(f"/api/chat/conversations/{chat.id}/").status_code, 200)

    def test_changes_everything(self):
        emp = self.sales
        task, report, leave, row = (
            Task.objects.get(assigned_to_id=emp.id), DailyReport.objects.get(employee_id=emp.id),
            LeaveRequest.objects.get(employee_id=emp.id), Attendance.objects.get(employee_id=emp.id))
        for method, url, body, expected in (
            ("post", "/api/tasks/tasks/", {"title": "t", "assigned_to_id": emp.id, "assigned_to_username": "sales"}, 201),
            ("patch", f"/api/tasks/tasks/{task.id}/", {"status": "COMPLETED"}, 200),
            ("post", f"/api/reports/reports/{report.id}/review/", {}, 200),
            ("post", f"/api/leaves/leaves/{leave.id}/review/", {"status": "REJECTED"}, 200),
            ("patch", f"/api/attendance/attendance/{row.id}/", {"status": "LATE"}, 200),
            ("post", "/api/attendance/attendance/mark_present/",
             {"employee_id": emp.id, "reason": "forgot", "date": "2026-01-12"}, 200),
            ("patch", f"/api/auth/employees/{emp.id}/", {"role": "TEAM_LEAD"}, 200),
            ("post", "/api/auth/employees/", {
                "username": "new", "email": "new@example.com", "role": "EMPLOYEE", "password": "a-Long-pass-9"}, 201),
            ("post", "/api/auth/departments/", {"name": "New", "code": "NEW"}, 201),
            ("post", "/api/auth/roles/", {"name": "Auditor"}, 201),
            ("patch", "/api/auth/company-profile/", {"name": "NovuLabs"}, 200),
            ("post", "/api/payroll/payslips/", {
                "employee_id": emp.id, "employee_username": "sales", "month": "2026-07-01",
                "basic_salary": 1, "net_pay": 1}, 201),
        ):
            with self.subTest(url=url):
                res = getattr(self.client, method)(url, body, format="json")
                self.assertEqual(res.status_code, expected, res.data)
        self.assertEqual(self.ids("/api/payroll/payslips/", "employee_id"), {emp.id})

    def test_deleting_accounts(self):
        new = User.objects.create
        admin, ceo, hr = (new(username=r, role=r) for r in ("ADMIN", "CEO", "HR"))
        for target, expected in ((self.sales, 204), (hr, 204), (self.cto, 204), (ceo, 403), (admin, 403), (self.coo, 400)):
            with self.subTest(target=target.username):
                self.assertEqual(self.client.delete(f"/api/auth/employees/{target.id}/").status_code, expected)
        self.client.force_authenticate(new(username="hr2", role="HR"))
        self.assertEqual(self.client.delete(f"/api/auth/employees/{self.coo.id}/").status_code, 403)


class GivenPermissionTests(DepartmentScopeFixture, APITestCase):
    """HR/Admin can give anyone extra access, which works across the company."""
    PEOPLE = "/api/auth/employees/"
    TASKS = "/api/tasks/tasks/"

    def setUp(self):
        self.hr = User.objects.create(username="hr", role="HR")
        self.user = self.add_employee("helper", self.dev_dept)
        self.everyone = {self.sales.id, self.marketing.id, self.dev.id, self.nobody.id, self.user.id}

    def give(self, *permissions, to=None, by=None):
        to = to or self.user
        self.client.force_authenticate(by or self.hr)
        res = self.client.patch(f"{self.PEOPLE}{to.id}/", {"extra_permissions": permissions}, format="json")
        self.client.force_authenticate(User.objects.get(id=to.id))
        return res

    def seen(self, url, field):
        return self.ids(f"{url}?page_size=100", field)

    def record(self, model, emp):
        return model.objects.get(**{"assigned_to_id" if model is Task else "employee_id": emp.id})

    def review(self, app, model, emp):
        return self.client.post(
            f"/api/{app}/{app}/{self.record(model, emp).id}/review/", {"status": "APPROVED"}, format="json").status_code

    def test_only_hr_and_admin_can_give(self):
        for role, expected in (("ADMIN", 200), ("COO", 200), ("CEO", 400), ("OPERATION_MANAGER", 403)):
            with self.subTest(role=role):
                by = User.objects.create(username=f"by-{role}", role=role)
                self.assertEqual(self.give("can_manage_payroll", by=by).status_code, expected)
        self.assertEqual(self.give("can_manage_payroll", by=self.user).status_code, 400)  # to themselves
        self.assertEqual(self.give("can_do_anything").status_code, 400)

    def test_see_all_is_view_only_and_can_be_taken_back(self):
        self.give("can_see_all_departments")
        for url, field in self.LISTS:
            self.assertLessEqual({self.sales.id, self.dev.id}, self.seen(url, field), url)
        self.assertEqual(self.client.get("/api/auth/departments/").status_code, 200)
        self.assertEqual(self.client.patch(
            f"{self.PEOPLE}{self.sales.id}/", {"first_name": "x"}, format="json").status_code, 403)
        for path, model, data in (
            (self.TASKS, Task, {"title": "x"}),
            ("/api/attendance/attendance/", Attendance, {"status": "LATE"}),
        ):
            url = f"{path}{self.record(model, self.sales).id}/"
            self.assertEqual(self.client.patch(url, data, format="json").status_code, 403, url)
            self.assertEqual(self.client.delete(url).status_code, 403, url)
        self.assertEqual(self.review("leaves", LeaveRequest, self.sales), 403)
        self.assertEqual(self.review("reports", DailyReport, self.sales), 403)
        Conversation.objects.create(participant_ids=[self.sales.id, self.marketing.id])
        self.assertEqual(self.client.get("/api/chat/conversations/").data["count"], 0)

        self.give()
        for url, field in self.LISTS:
            self.assertEqual(self.seen(url, field), {self.user.id}, url)

    def test_department_manager_who_sees_all_still_manages_own_departments_only(self):
        self.give("can_see_all_departments", to=self.head)
        for model, url, data in (
            (Task, self.TASKS, {"title": "x"}),
            (Attendance, "/api/attendance/attendance/", {"status": "LATE"}),
            (DailyReport, "/api/reports/reports/", {"summary": "x"}),
        ):
            for emp, expected in ((self.sales, 200), (self.dev, 403)):
                with self.subTest(url=url, emp=emp.username):
                    res = self.client.patch(f"{url}{self.record(model, emp).id}/", data, format="json")
                    self.assertEqual(res.status_code, expected)
        self.assertEqual(self.review("reports", DailyReport, self.dev), 403)
        self.assertEqual(self.review("reports", DailyReport, self.sales), 200)

    def test_manage_employees(self):
        self.give("can_manage_employees")
        self.assertLessEqual(self.everyone, self.seen(self.PEOPLE, "id"))
        self.assertLessEqual(self.everyone - {self.nobody.id}, self.seen("/api/attendance/attendance/", "employee_id"))
        self.assertEqual(self.seen(self.TASKS, "assigned_to_id"), {self.user.id})
        url = f"{self.PEOPLE}{self.hr.id}/"
        for data, expected in (
            ({"phone": "1", "email": self.hr.email}, 200), ({"email": "mine@example.com"}, 400),
            ({"role": "EMPLOYEE"}, 400), ({"custom_role": None}, 400), ({"extra_permissions": []}, 400),
        ):
            with self.subTest(data=data):
                self.assertEqual(self.client.patch(url, data, format="json").status_code, expected)
        self.assertEqual(self.client.delete(url).status_code, 403)
        for role, expected in (("ADMIN", 400), ("EMPLOYEE", 201)):
            res = self.client.post(self.PEOPLE, {
                "username": f"new-{role}", "email": f"{role}@example.com", "role": role,
                "password": "a-Long-pass-9"}, format="json")
            self.assertEqual(res.status_code, expected)

    def test_manage_payroll(self):
        payslip = {"employee_id": self.sales.id, "employee_username": "sales", "month": "2026-07-01", "basic_salary": 1}
        url = "/api/payroll/payslips/"
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.post(url, payslip, format="json").status_code, 403)
        self.give("can_manage_payroll")
        self.assertEqual(self.client.post(url, payslip, format="json").status_code, 201)
        self.assertEqual(self.seen(url, "employee_id"), {self.sales.id})
        self.assertEqual(self.seen(self.PEOPLE, "id"), {self.user.id})

    def test_review_leaves_and_reports(self):
        self.give("can_review_leaves_reports")
        for emp in (self.sales, self.dev):
            self.assertEqual(self.review("leaves", LeaveRequest, emp), 200)
            self.assertEqual(self.review("reports", DailyReport, emp), 200)
        self.assertEqual(self.review("leaves", LeaveRequest, self.user), 403)  # own leave

    def test_manage_all_tasks(self):
        self.give("can_manage_tasks_all")
        self.assertLessEqual({self.sales.id, self.dev.id}, self.seen(self.TASKS, "assigned_to_id"))
        res = self.client.post(self.TASKS, {
            "title": "t", "assigned_to_id": self.sales.id, "assigned_to_username": "sales"}, format="json")
        self.assertEqual((res.status_code, res.data["assigned_to_id"]), (201, self.sales.id))
        url = f"{self.TASKS}{self.record(Task, self.dev).id}/"
        self.assertEqual(self.client.patch(url, {"title": "x"}, format="json").status_code, 200)
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_custom_role_gives_the_same(self):
        self.user.custom_role = CustomRole.objects.create(name="Payer", code="PAYER", can_manage_payroll=True)
        self.user.save()
        Payslip.objects.create(
            employee_id=self.sales.id, employee_username="sales", month="2026-07-01",
            basic_salary=1, net_pay=1, generated_by_id=self.sales.id)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.seen("/api/payroll/payslips/", "employee_id"), {self.sales.id})

    def test_directory_lists_who_can_be_picked(self):
        def picked(purpose):
            people = self.client.get(f"{self.PEOPLE}directory/?for={purpose}").data
            self.assertNotIn("cnic", people[0])
            return {p["id"] for p in people}

        self.give("can_manage_payroll")
        self.assertLessEqual(self.everyone, picked("payroll"))
        self.assertEqual(picked("tasks"), {self.user.id})
        self.give("can_see_all_departments", to=self.head)
        self.assertNotIn(self.dev.id, picked("tasks"))
        self.assertIn(self.sales.id, picked("tasks"))

    def test_profile_tells_the_app(self):
        self.give("can_manage_payroll")
        data = self.client.get("/api/auth/my-profile/").data["user"]
        self.assertEqual(data["granted_permissions"], ["can_manage_payroll"])
        self.assertEqual((data["can_manage_payroll"], data["can_manage_employees"]), (True, False))
