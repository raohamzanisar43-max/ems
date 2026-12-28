from django.db.models import Q
from django_filters import rest_framework as filters

from .models import Attendance


class AttendanceFilter(filters.FilterSet):
    """For the list and the CSV: a range of days, a department, an employee's name."""
    date_from = filters.DateFilter("date", "gte", input_formats=["%Y-%m-%d"])
    date_to = filters.DateFilter("date", "lte", input_formats=["%Y-%m-%d"])
    employee_id = filters.NumberFilter("employee_id")
    department = filters.NumberFilter("department_id")
    search = filters.CharFilter(method="filter_search")

    # Also list people without a record (missing.py): "include" them, or "only"
    # those and stored absences. Applied by AttendanceViewSet; needs both dates.
    missing = filters.ChoiceFilter(
        method="filter_missing", choices=[("include", "include"), ("only", "only")])

    class Meta:
        model = Attendance
        fields = []

    def filter_missing(self, queryset, name, value):
        return queryset.filter(status=Attendance.Status.ABSENT) if value == "only" else queryset

    def filter_search(self, queryset, name, value):
        # employee_display_name is added by AttendanceViewSet.get_queryset.
        return queryset.filter(
            Q(employee_display_name__icontains=value) | Q(employee_username__icontains=value))
