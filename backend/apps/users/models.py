
from django.contrib.auth.models import AbstractUser
from django.db import models


class Department(models.Model):
    """Sales, Marketing, Development, HR, Finance, etc."""
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=20, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


# Access HR/Admin can give to one person (User.extra_permissions) or to everyone
# with a custom role (the CustomRole flags). Each one covers the whole company.
GRANTABLE_PERMISSIONS = (
    "can_see_all_departments",
    "can_manage_employees",
    "can_manage_payroll",
    "can_review_leaves_reports",
    "can_manage_tasks_all",
)


class CustomRole(models.Model):
    """
    HR/Admin-defined roles beyond the built-in system roles.
    """

    name = models.CharField(max_length=100, unique=True)
    code = models.SlugField(max_length=50, unique=True)
    description = models.CharField(max_length=255, blank=True)

    can_see_all_departments = models.BooleanField(default=False)
    can_manage_employees = models.BooleanField(default=False)
    can_manage_payroll = models.BooleanField(default=False)
    can_review_leaves_reports = models.BooleanField(default=False)
    can_manage_tasks_all = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class CompanyProfile(models.Model):
    """Company information shown on the Settings page."""

    name = models.CharField(max_length=150, default="NovuLabs")
    address = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    website = models.URLField(blank=True)
    logo_url = models.URLField(blank=True)

    wifi_restriction_enabled = models.BooleanField(default=False)

    allowed_wifi_ips = models.TextField(
        blank=True,
        default=(
            "182.191.93.131, 192.168.20.210, "
            "192.168.20.1, 26.251.229.52, "
            "127.0.0.1, ::1"
        ),
        help_text="Comma-separated list of allowed office IP addresses",
    )

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class User(AbstractUser):

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        CEO = "CEO", "CEO"
        COO = "COO", "COO"
        CTO = "CTO", "CTO"
        HR = "HR", "HR"
        OPERATION_MANAGER = "OPERATION_MANAGER", "Operation Manager"
        BUSINESS_HEAD = "BUSINESS_HEAD", "Business Head"
        INFORMATION_SECURITY = "INFORMATION_SECURITY", "Information Security"
        PROJECT_MANAGER = "PROJECT_MANAGER", "Project Manager"
        FINANCE = "FINANCE", "Finance"
        TEAM_LEAD = "TEAM_LEAD", "Team Lead"
        EMPLOYEE = "EMPLOYEE", "Employee"

    class EmployeeType(models.TextChoices):
        FULL_TIME = "FULL_TIME", "Full Time"
        PART_TIME = "PART_TIME", "Part Time"
        CONTRACTUAL = "CONTRACTUAL", "Contractual"
        INTERN = "INTERN", "Intern"

    # ---------------------------------------------------------
    # Basic account information
    # ---------------------------------------------------------

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.EMPLOYEE,
    )

    # ---------------------------------------------------------
    # Profile picture
    # ---------------------------------------------------------

    profile_picture = models.ImageField(
        upload_to="employee_profiles/",
        blank=True,
        null=True,
    )

    # ---------------------------------------------------------
    # Employment information
    # ---------------------------------------------------------

    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )

    phone = models.CharField(max_length=20, blank=True)

    date_joined_company = models.DateField(
        null=True,
        blank=True,
    )

    is_active_employee = models.BooleanField(
        default=True,
    )

    employee_type = models.CharField(
        max_length=20,
        choices=EmployeeType.choices,
        default=EmployeeType.FULL_TIME,
    )

    # ---------------------------------------------------------
    # Personal information
    # ---------------------------------------------------------

    personal_email = models.EmailField(
        blank=True,
    )

    cnic = models.CharField(
        "CNIC number",
        max_length=20,
        blank=True,
    )

    residential_address = models.TextField(
        blank=True,
    )

    date_of_birth = models.DateField(
        null=True,
        blank=True,
    )

    # ---------------------------------------------------------
    # Reporting structure
    # ---------------------------------------------------------

    reporting_manager = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="direct_reports",
    )

    # ---------------------------------------------------------
    # Custom role
    # ---------------------------------------------------------

    custom_role = models.ForeignKey(
        CustomRole,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )

    # GRANTABLE_PERMISSIONS given to this person on top of their role.
    extra_permissions = models.JSONField(default=list, blank=True)

    # ---------------------------------------------------------
    # Role helper properties
    # ---------------------------------------------------------

    @property
    def is_admin(self):
        """Full access to everything: Admin and COO."""
        return self.role in (self.Role.ADMIN, self.Role.COO)

    @property
    def is_ceo(self):
        return self.role == self.Role.CEO

    @property
    def is_cto(self):
        return self.role == self.Role.CTO

    @property
    def is_hr(self):
        return self.role == self.Role.HR

    @property
    def is_operation_manager(self):
        """Operation managers see every department's data and manage
        everyone's tasks; other records they change only for themselves (and
        review their direct reports')."""
        return self.role == self.Role.OPERATION_MANAGER

    @property
    def is_business_head(self):
        return self.role == self.Role.BUSINESS_HEAD

    @property
    def is_finance(self):
        return self.role == self.Role.FINANCE

    @property
    def is_team_lead(self):
        return self.role == self.Role.TEAM_LEAD

    # ---------------------------------------------------------
    # Department scope
    # ---------------------------------------------------------

    # Roles tied to fixed departments (by department code), whichever
    # department the person's own account is in.
    ROLE_DEPARTMENT_CODES = {
        Role.CTO: ("DEV",),
        Role.BUSINESS_HEAD: ("SALES", "MARKETING"),
    }

    # Fixed reporting lines, enforced by ReportingLineMixin in serializers.py.
    REPORTS_TO = {
        Role.INFORMATION_SECURITY: Role.OPERATION_MANAGER,
        Role.PROJECT_MANAGER: Role.OPERATION_MANAGER,
        Role.OPERATION_MANAGER: Role.COO,
    }
    # Roles that always belong to Development; their access is an employee's.
    DEVELOPMENT_ROLES = (Role.INFORMATION_SECURITY, Role.PROJECT_MANAGER)

    @property
    def is_department_manager(self):
        """Roles that manage specific departments (visible_department_ids)."""
        return self.is_team_lead or self.is_cto or self.is_business_head

    @property
    def visible_department_ids(self):
        """Departments a limited role can see besides its own records. Empty
        for plain employees; roles that see everything don't use this."""
        codes = self.ROLE_DEPARTMENT_CODES.get(self.role)
        if codes:
            return list(
                Department.objects.filter(code__in=codes)
                .values_list("id", flat=True)
            )
        if self.is_team_lead and self.department_id is not None:
            return [self.department_id]
        return []

    def manages_department(self, department_id):
        return (
            self.is_department_manager
            and department_id in self.visible_department_ids
        )

    # ---------------------------------------------------------
    # Permission properties
    # ---------------------------------------------------------

    def has_grant(self, permission):
        """Given by HR/Admin, personally or through a custom role."""
        return permission in (self.extra_permissions or []) or bool(
            self.custom_role_id and getattr(self.custom_role, permission)
        )

    @property
    def granted_permissions(self):
        return [p for p in GRANTABLE_PERMISSIONS if self.has_grant(p)]

    @property
    def can_manage_all_departments(self):
        """By role; "see all departments" given as a permission is view-only."""
        return self.is_admin or self.is_ceo or self.is_hr

    @property
    def sees_all_by_role(self):
        return self.can_manage_all_departments or self.is_operation_manager

    @property
    def can_see_all_departments(self):
        return self.sees_all_by_role or self.has_grant("can_see_all_departments")

    def manages_all(self, permission):
        """Company-wide, where the can_* properties below are also true for
        those who manage only certain departments."""
        return (
            self.can_manage_all_departments
            or (self.is_operation_manager and permission == "can_manage_tasks_all")
            or self.has_grant(permission)
        )

    @property
    def can_manage_employees(self):
        return (
            self.manages_all("can_manage_employees")
            or self.is_department_manager
        )

    @property
    def can_manage_payroll(self):
        return (
            self.is_finance
            or self.is_hr
            or self.is_admin
            or self.has_grant("can_manage_payroll")
        )

    @property
    def can_review_leaves_reports(self):
        return (
            self.manages_all("can_review_leaves_reports")
            or self.is_department_manager
        )

    @property
    def can_manage_tasks_all(self):
        return (
            self.manages_all("can_manage_tasks_all")
            or self.is_department_manager
        )

    def __str__(self):
        return f"{self.username} ({self.role})"

