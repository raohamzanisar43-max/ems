from rest_framework.test import APITestCase

# Create your tests here.


class TeamLeadTaskScopeTests(APITestCase):
    def test_lead_sees_department_tasks_but_not_other_departments(self):
        from apps.users.models import Department, User
        from .models import Task
        d1, d2 = Department.objects.create(name="D1", code="D1"), Department.objects.create(name="D2", code="D2")
        lead = User.objects.create_user(username="lead", password="pw", role="TEAM_LEAD", department=d1)
        mine = User.objects.create_user(username="m", password="pw", role="EMPLOYEE", department=d1)
        other = User.objects.create_user(username="o", password="pw", role="EMPLOYEE", department=d2)
        Task.objects.create(created_by_id=lead.id, title="in-dept", assigned_to_id=mine.id, assigned_to_username="m", department_id=d1.id)
        Task.objects.create(created_by_id=lead.id, title="other-dept", assigned_to_id=other.id, assigned_to_username="o", department_id=d2.id)
        self.client.force_authenticate(lead)
        res = self.client.get("/api/tasks/tasks/")
        titles = [t["title"] for t in (res.data.get("results") or res.data)]
        self.assertEqual(titles, ["in-dept"])
