from django.utils import timezone
from rest_framework import viewsets, permissions
from rest_framework.exceptions import ValidationError
from .models import Task
from .serializers import TaskSerializer
from .permissions import CanManageTask
from apps.common.permissions import DepartmentScopedQuerysetMixin


class TaskViewSet(DepartmentScopedQuerysetMixin, viewsets.ModelViewSet):
    queryset = Task.objects.all()
    serializer_class = TaskSerializer
    permission_classes = [permissions.IsAuthenticated, CanManageTask]
    department_field = "department_id"
    owner_field = "assigned_to_id"
    all_permission = "can_manage_tasks_all"

    def _assert_assignee_in_own_department(self, user, assigned_to_id):
        from apps.users.models import User
        assignee = User.objects.filter(id=assigned_to_id).first()
        if assignee is None or not (assignee.id == user.id or user.manages_department(assignee.department_id)):
            raise ValidationError({"assigned_to_id": "You can only assign tasks within the departments you manage."})
        return assignee

    def perform_create(self, serializer):
        user = self.request.user
        extra = {"created_by_id": user.id, "created_by_username": user.username}
        if user.manages_all("can_manage_tasks_all"):
            serializer.save(**extra)
        elif user.is_department_manager:
            # Team leads, the CTO and business heads can assign within the
            # departments they manage only — force the department regardless of what was submitted.
            assignee = self._assert_assignee_in_own_department(user, serializer.validated_data.get("assigned_to_id"))
            serializer.save(department_id=assignee.department_id, **extra)
        else:
            # Employees without task-management rights can only ever create a
            # task assigned to themselves — override whatever was submitted.
            serializer.save(
                assigned_to_id=user.id,
                assigned_to_username=user.username,
                department_id=user.department_id,
                **extra,
            )

    def perform_update(self, serializer):
        user = self.request.user
        instance = serializer.instance
        new_status = serializer.validated_data.get("status", instance.status)
        extra = {}
        if new_status == Task.Status.IN_PROGRESS and instance.status != Task.Status.IN_PROGRESS:
            if not instance.started_at:
                extra["started_at"] = timezone.now()
        if new_status == Task.Status.COMPLETED and instance.status != Task.Status.COMPLETED:
            extra["completed_at"] = timezone.now()
            if not instance.started_at:
                extra["started_at"] = instance.created_at
        if instance.status == Task.Status.COMPLETED and new_status != Task.Status.COMPLETED:
            extra["completed_at"] = None

        if user.manages_all("can_manage_tasks_all"):
            pass  # unrestricted
        elif user.is_department_manager:
            # Same own-department-only rule applies on update/reassignment.
            new_assigned_to_id = serializer.validated_data.get("assigned_to_id", instance.assigned_to_id)
            assignee = self._assert_assignee_in_own_department(user, new_assigned_to_id)
            # A reassigned task moves to the new assignee's department.
            reassigned = assignee.id != instance.assigned_to_id
            extra["department_id"] = assignee.department_id if reassigned else instance.department_id
        else:
            # An employee can change status/progress on their own task, but
            # can't reassign it to someone else.
            extra["assigned_to_id"] = instance.assigned_to_id
            extra["assigned_to_username"] = instance.assigned_to_username
            extra["department_id"] = instance.department_id
        serializer.save(**extra)
