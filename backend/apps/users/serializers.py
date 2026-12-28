from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from .models import GRANTABLE_PERMISSIONS, User, Department, CustomRole, CompanyProfile


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ["id", "name", "code"]


class CustomRoleSerializer(serializers.ModelSerializer):
    user_count = serializers.SerializerMethodField()

    class Meta:
        model = CustomRole
        fields = [
            "id", "name", "code", "description",
            "can_see_all_departments", "can_manage_employees", "can_manage_payroll",
            "can_review_leaves_reports", "can_manage_tasks_all",
            "created_at", "user_count",
        ]
        read_only_fields = ["code", "created_at"]

    def get_user_count(self, obj):
        return obj.users.count()

    @staticmethod
    def _code_for(name):
        from django.utils.text import slugify
        return slugify(name).upper().replace("-", "_")

    def validate_name(self, value):
        # The code is derived from the name on creation and must be unique too.
        if not self.instance and CustomRole.objects.filter(code=self._code_for(value)).exists():
            raise serializers.ValidationError("A role with a very similar name already exists.")
        return value

    def create(self, validated_data):
        validated_data["code"] = self._code_for(validated_data["name"])
        return super().create(validated_data)


class CompanyProfileSerializer(serializers.ModelSerializer):
    your_ip = serializers.SerializerMethodField()

    class Meta:
        model = CompanyProfile
        fields = [
            "id", "name", "address", "phone", "email", "website", "logo_url",
            "wifi_restriction_enabled", "allowed_wifi_ips", "your_ip", "updated_at",
        ]
        read_only_fields = ["updated_at"]

    def get_your_ip(self, obj):
        from apps.attendance.office_network import client_ip
        return client_ip(self.context["request"])

    def validate_allowed_wifi_ips(self, value):
        from apps.attendance.office_network import parse_network, split_entries
        entries = split_entries(value)
        for entry in entries:
            try:
                parse_network(entry)
            except ValueError:
                raise serializers.ValidationError(f"{entry} is not a valid IP address.")
        return ", ".join(entries)

    def validate(self, data):
        enabled = data.get("wifi_restriction_enabled", getattr(self.instance, "wifi_restriction_enabled", False))
        allowed = data.get("allowed_wifi_ips", getattr(self.instance, "allowed_wifi_ips", ""))
        if enabled and not allowed:
            raise serializers.ValidationError(
                {"allowed_wifi_ips": "Add the office IP address first, otherwise nobody can check in."})
        return data


class ReportingLineMixin:
    """Keeps the fixed reporting lines (User.REPORTS_TO): Information Security
    and Project Manager, always in Development, report to an Operation Manager,
    who reports to the COO."""

    def validate(self, data):
        data = super().validate(data)
        old_role = getattr(self.instance, "role", None)
        role = data.get("role", old_role)
        if role in User.DEVELOPMENT_ROLES:
            data["department"] = Department.objects.filter(code="DEV").first()
        manager_role = User.REPORTS_TO.get(role)
        if manager_role is None:
            return data
        candidates = User.objects.filter(role=manager_role, is_active=True)
        if self.instance:
            candidates = candidates.exclude(id=self.instance.id)
        manager = data.get("reporting_manager", getattr(self.instance, "reporting_manager", None))
        if manager and candidates.filter(id=manager.id).exists():
            return data
        manager = candidates.order_by("id").first()
        if manager:
            data["reporting_manager"] = manager
        elif role != old_role:
            title = User.Role(manager_role).label
            raise serializers.ValidationError(
                {"role": f"This role reports to the {title}. Add the {title}'s account first."})
        return data


class UserListSerializer(ReportingLineMixin, serializers.ModelSerializer):
    """Used when listing and updating employees."""
    department_name = serializers.CharField(source="department.name", read_only=True)
    reporting_manager_name = serializers.SerializerMethodField()
    custom_role_name = serializers.CharField(source="custom_role.name", read_only=True)
    extra_permissions = serializers.ListField(
        child=serializers.ChoiceField(choices=GRANTABLE_PERMISSIONS), required=False)

    class Meta:
        model = User
        fields = [
            "id", "username", "email", "first_name", "last_name",
            "role", "department", "department_name", "phone",
            "date_joined_company", "is_active_employee",
            "employee_type", "personal_email", "cnic", "residential_address",
            "date_of_birth", "reporting_manager", "reporting_manager_name",
            "custom_role", "custom_role_name", "extra_permissions",
        ]
        read_only_fields = []

    def get_reporting_manager_name(self, obj):
        if not obj.reporting_manager_id:
            return None
        mgr = obj.reporting_manager
        return f"{mgr.first_name} {mgr.last_name}".strip() or mgr.username

    def validate_role(self, value):
        request = self.context.get("request")
        if request and not (request.user.is_admin or request.user.is_hr):
            raise serializers.ValidationError("Only HR/Admin can change employee roles.")
        return value

    def validate_custom_role(self, value):
        request = self.context.get("request")
        if request and not (request.user.is_admin or request.user.is_hr):
            raise serializers.ValidationError("Only HR/Admin can assign a custom role.")
        return value

    def validate_extra_permissions(self, value):
        request = self.context.get("request")
        if request and not (request.user.is_admin or request.user.is_hr):
            raise serializers.ValidationError("Only HR/Admin can give permissions.")
        return [p for p in GRANTABLE_PERMISSIONS if p in value]

    def validate_email(self, value):
        # Password reset links go to this address: whoever sets it can take
        # over the account, so "manage employees" alone doesn't allow it.
        request = self.context.get("request")
        if (
            request and self.instance and value != self.instance.email
            and self.instance.id != request.user.id
            and not request.user.can_manage_all_departments
        ):
            raise serializers.ValidationError("Only HR/Admin can change someone's login email.")
        return value

    def validate_department(self, value):
        request = self.context.get("request")
        if request and not request.user.can_manage_employees:
            raise serializers.ValidationError("You are not allowed to change department.")
        return value


class EmployeeDirectorySerializer(serializers.ModelSerializer):
    """Just enough to pick a person, without their personal details."""
    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "role", "department"]


class UserCreateSerializer(ReportingLineMixin, serializers.ModelSerializer):
    """
    Used by HR/Team Lead to create a new employee account.
    """
    password = serializers.CharField(write_only=True)
    department = serializers.PrimaryKeyRelatedField(queryset=Department.objects.all(), required=False, allow_null=True)
    reporting_manager = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)

    class Meta:
        model = User
        fields = [
            "id", "username", "email", "first_name", "last_name",
            "role", "department", "phone", "date_joined_company", "password",
            "employee_type", "personal_email", "cnic", "residential_address",
            "date_of_birth", "reporting_manager", "custom_role",
        ]

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate_role(self, value):
        user = self.context["request"].user
        if value != User.Role.EMPLOYEE and not (user.is_admin or user.is_hr):
            raise serializers.ValidationError("Only HR/Admin can create accounts with this role.")
        return value

    def validate_custom_role(self, value):
        request = self.context.get("request")
        if value is not None and not (request.user.is_admin or request.user.is_hr):
            raise serializers.ValidationError("Only HR/Admin can assign a custom role.")
        return value

    def create(self, validated_data):
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        user._generated_password = password
        return user
