from rest_framework import permissions


class CanManageTask(permissions.BasePermission):
    """
    - CEO/CTO/HR/Team Lead can create+assign tasks (within their scope).
    - Operation Manager can view every task but only change their own.
    - Employee can only update status/progress on tasks assigned to them.
    """
    def has_object_permission(self, request, view, obj):
        user = request.user
        if request.method in permissions.SAFE_METHODS:
            return True  # the queryset already limits what is visible
        return (
            user.manages_all("can_manage_tasks_all")
            or user.manages_department(obj.department_id)
            or obj.assigned_to_id == user.id
        )
