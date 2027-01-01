from rest_framework import viewsets, permissions
from rest_framework.exceptions import ValidationError

from apps.common.permissions import own_or_department
from .models import EmployeeProfile
from .serializers import EmployeeProfileSerializer


class CanManageEmployeeProfile(permissions.BasePermission):
    """
    HR/Admin/CEO/CTO or Team Leads can manage employee profiles.

    Normal employees are allowed to view their own profile through the
    profile-settings endpoint, but cannot use this general employee-management
    endpoint to modify another employee.
    """

    def has_permission(self, request, view):
        user = request.user

        if view.action in (
            "create",
            "update",
            "partial_update",
            "destroy",
        ):
            return bool(user.can_manage_employees)

        return True

    def has_object_permission(self, request, view, obj):
        user = request.user

        return (
            request.method in permissions.SAFE_METHODS
            or user.manages_all("can_manage_employees")
            or user.manages_department(obj.department_id)
        )


class EmployeeProfileViewSet(viewsets.ModelViewSet):
    serializer_class = EmployeeProfileSerializer

    permission_classes = [
        permissions.IsAuthenticated,
        CanManageEmployeeProfile,
    ]

    def get_queryset(self):
        user = self.request.user

        queryset = EmployeeProfile.objects.all()

        if user.can_see_all_departments or user.has_grant("can_manage_employees"):
            return queryset

        return own_or_department(queryset, user, "user_id")

    def _target_user(self, user_id):
        from apps.users.models import User

        return User.objects.filter(
            id=user_id
        ).first()

    def perform_create(self, serializer):
        requester = self.request.user

        target = self._target_user(
            serializer.validated_data.get("user_id")
        )

        if target is None:
            raise ValidationError({
                "user_id": "No employee exists with this user_id."
            })

        if requester.is_department_manager and not requester.manages_all("can_manage_employees"):
            if not requester.manages_department(target.department_id):
                raise ValidationError({
                    "user_id": (
                        "You can only create profiles within "
                        "your own department."
                    )
                })

        serializer.save(
            department_id=target.department_id,
            username=target.username,
        )

    def perform_update(self, serializer):
        instance = serializer.instance

        serializer.save(
            department_id=instance.department_id,
            username=instance.username,
            user_id=instance.user_id,
        )