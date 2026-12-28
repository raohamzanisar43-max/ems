"""
Shared permission/queryset scoping used across domain apps.
Rule of thumb across the whole system:
  - CEO / COO / HR / Operation Manager -> see all departments
  - Tasks -> only Admin / COO / Operation Manager see everyone's
  - Leaves -> see LeaveAccess in apps/leaves/views.py
  - CTO            -> see only the Development department's data
  - Business Head  -> see only Sales' and Marketing's data
  - Team Lead      -> see only their own department's data
  - Employee       -> see only their own records
  - Permissions given by HR/Admin (User.has_grant) add to any of these
"""
from django.db.models import Q
from rest_framework import permissions


def is_superadmin(user):
    """Admin or COO."""
    return bool(user and user.is_authenticated and (user.is_superuser or user.is_admin))


def can_see_all_work(user):
    """Everyone's tasks and leaves: the Admin, COO, operation managers and
    people given "see all departments"."""
    return is_superadmin(user) or bool(
        user and user.is_authenticated
        and (user.is_view_only_manager or user.has_grant("can_see_all_departments"))
    )


def own_or_department(qs, user, owner_field, department_field="department_id"):
    """The user's own records, plus those of the departments they can see."""
    return qs.filter(
        Q(**{owner_field: user.id})
        | Q(**{f"{department_field}__in": user.visible_department_ids})
    )


class IsCEOorHR(permissions.BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.can_see_all_departments)


class DepartmentScopedQuerysetMixin:
    """
    Mixin for ViewSets. Filters queryset by department unless the user is the
    super admin or an operation manager, or was given `all_permission`.
    Assumes the model has a `department_id` field.
    """
    department_field = "department_id"
    all_permission = None

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        # The super admin and operation managers see everything; team leads, the CTO and business heads also see their departments; everyone else sees only their own records.
        if can_see_all_work(user) or (self.all_permission and user.has_grant(self.all_permission)):
            return qs
        owner_field = getattr(self, "owner_field", "assigned_to_id")
        return own_or_department(qs, user, owner_field, self.department_field)
