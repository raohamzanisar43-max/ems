from django.conf import settings
from django.db import transaction
from rest_framework import viewsets, permissions, status, generics
from rest_framework.response import Response
from rest_framework.decorators import action
from .models import User, Department, CustomRole, CompanyProfile
from .serializers import (
    UserListSerializer, UserCreateSerializer, DepartmentSerializer,
    CustomRoleSerializer, CompanyProfileSerializer, EmployeeDirectorySerializer,
)
from apps.common.permissions import own_or_department
from .signals import send_credentials_email
from apps.attendance.models import Attendance
from apps.tasks.models import Task
from apps.leaves.models import LeaveRequest
from apps.payroll.models import Payslip
from apps.notifications.models import Notification
from apps.reports.models import DailyReport
from apps.chat.models import Conversation, Message
from apps.employees.models import EmployeeProfile


class IsHRorCEO(permissions.BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return u.is_authenticated and (u.is_admin or u.is_hr or u.is_ceo or u.is_cto)


class IsHRorAdmin(permissions.BasePermission):
    """Strictly HR/Admin — unlike IsHRorCEO, CEO/CTO are deliberately excluded.
    Used for Roles/Permissions/Settings, which are HR+Admin-only by design."""
    def has_permission(self, request, view):
        u = request.user
        return u.is_authenticated and (u.is_admin or u.is_hr)


class DepartmentPermission(IsHRorCEO):
    """Everyone who sees several departments can read the list (dashboards and
    filters need it); the CTO can't change it, as some access is tied to
    department codes."""
    def has_permission(self, request, view):
        u = request.user
        if u.is_authenticated and request.method in permissions.SAFE_METHODS and (
            u.can_see_all_departments or u.is_business_head or u.has_grant("can_manage_employees")
        ):
            return True
        if u.is_authenticated and u.is_cto:
            return request.method in permissions.SAFE_METHODS
        return super().has_permission(request, view)


class CanCreateEmployeeAccount(IsHRorAdmin):
    def has_permission(self, request, view):
        return super().has_permission(request, view) or request.user.has_grant("can_manage_employees")


class ManagesAllDepartments(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.can_manage_all_departments


class CanEditEmployeeAccount(permissions.BasePermission):
    """Operation managers, business heads and the CTO have a read-only view of
    employee accounts, unless they were given "manage employees"."""
    def has_permission(self, request, view):
        u = request.user
        if u.is_view_only_manager or u.is_business_head or u.is_cto:
            return u.has_grant("can_manage_employees")
        return True

    def has_object_permission(self, request, view, obj):
        u = request.user
        return (
            u.manages_all("can_manage_employees")
            or obj.id == u.id
            or u.manages_department(obj.department_id)
        )


class DepartmentViewSet(viewsets.ModelViewSet):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    permission_classes = [DepartmentPermission]


class CustomRoleViewSet(viewsets.ModelViewSet):
    """HR/Admin can create custom roles with their own permission flags."""
    queryset = CustomRole.objects.all().order_by("name")
    serializer_class = CustomRoleSerializer
    permission_classes = [IsHRorAdmin]


class CompanyProfileView(generics.RetrieveUpdateAPIView):
    """Singleton company profile, including the office network for attendance.
    HR/Admin/CEO/CTO can read it, only HR/Admin can change it."""
    serializer_class = CompanyProfileSerializer

    def get_permissions(self):
        return [IsHRorCEO() if self.request.method in permissions.SAFE_METHODS else IsHRorAdmin()]

    def get_object(self):
        return CompanyProfile.objects.get_or_create(pk=1)[0]


class UserViewSet(viewsets.ModelViewSet):
    """
    - HR/CEO: see, manage, and delete employees according to permissions.
    - CTO: see the Development department, read-only.
    - Business Head: see the Sales and Marketing departments, read-only.
    - Operation Manager: see every employee, read-only.
    - Team Lead: see + create only within own department (Employee role only).
    - Employee: see only own profile.
    - Given "manage employees": see, edit and add employees, but not delete them
      or change roles and permissions.
    """
    serializer_class = UserListSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.can_see_all_departments or user.has_grant("can_manage_employees"):
            return User.objects.all()
        return own_or_department(User.objects.all(), user, "id")

    def get_serializer_class(self):
        if self.action == "create":
            return UserCreateSerializer
        return UserListSerializer

    def get_permissions(self):
        if self.action == "create":
            return [permissions.IsAuthenticated(), CanCreateEmployeeAccount()]
        if self.action in ("update", "partial_update"):
            return [permissions.IsAuthenticated(), CanEditEmployeeAccount()]
        if self.action == "destroy":
            return [permissions.IsAuthenticated(), ManagesAllDepartments()]
        return super().get_permissions()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        send_credentials_email(user, user._generated_password)
        data = UserListSerializer(user).data
        if settings.DEBUG:
            data["generated_password"] = user._generated_password
        return Response(data, status=status.HTTP_201_CREATED)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.id == request.user.id:
            return Response({"detail": "You can't delete your own account."}, status=status.HTTP_400_BAD_REQUEST)

        # Safeguard: Prevents HR from deleting CEO, COO, CTO, Admin, or higher level accounts
        if instance.role in (User.Role.ADMIN, User.Role.CEO) and request.user.role != User.Role.ADMIN:
            return Response({"detail": "Only System Admins can delete Admin and CEO accounts."}, status=status.HTTP_403_FORBIDDEN)
        if instance.role in (User.Role.COO, User.Role.CTO):
            if not request.user.is_admin:
                return Response({"detail": "Only the Admin or COO can delete COO and CTO accounts."}, status=status.HTTP_403_FORBIDDEN)
        if instance.is_hr and not (request.user.is_admin or request.user.is_ceo):
            return Response({"detail": "You are not authorized to delete HR accounts."}, status=status.HTTP_403_FORBIDDEN)

        employee_id = instance.id

        with transaction.atomic():
            Attendance.objects.filter(employee_id=employee_id).delete()
            Task.objects.filter(assigned_to_id=employee_id).delete()
            LeaveRequest.objects.filter(employee_id=employee_id).delete()
            Payslip.objects.filter(employee_id=employee_id).delete()
            Notification.objects.filter(recipient_id=employee_id).delete()
            DailyReport.objects.filter(employee_id=employee_id).delete()
            Message.objects.filter(sender_id=employee_id).delete()
            conversation_ids = [
                c.id for c in Conversation.objects.only("id", "participant_ids")
                if employee_id in (c.participant_ids or [])
            ]
            Conversation.objects.filter(id__in=conversation_ids).delete()
            EmployeeProfile.objects.filter(user_id=employee_id).delete()
            instance.delete()

        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"])
    def directory(self, request):
        """The people the caller can assign tasks to (?for=tasks) or create
        payslips for (?for=payroll)."""
        user = request.user
        if request.query_params.get("for") == "payroll":
            everyone = user.can_manage_payroll
        else:
            everyone = user.manages_all("can_manage_tasks_all")
        people = User.objects.all() if everyone else own_or_department(User.objects.all(), user, "id")
        people = people.order_by("first_name", "last_name", "username")
        return Response(EmployeeDirectorySerializer(people, many=True).data)

    @action(detail=False, methods=["get"])
    def me(self, request):
        return Response(UserListSerializer(request.user, context={"request": request}).data)
