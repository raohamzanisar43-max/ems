import csv
import os
from datetime import datetime

from django.db.models import CharField, F, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce, Concat, NullIf, Trim
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from apps.common.permissions import is_superadmin, own_or_department
from . import leave_days
from .filters import AttendanceFilter
from .missing import missing_rows
from .models import Attendance
from .monthly_report import monthly_report
from .office_network import require_office_network
from .permissions import CanManageAttendance
from .serializers import AttendanceSerializer
from .shift import SHIFT_START, arrival_status, worked_full_day


def can_authorize_attendance(user):
    """Manual attendance authorization is limited to the COO and named accounts
    (ATTENDANCE_AUTHORIZER_USERNAMES, default: superAdmin) — not to every
    admin/superuser, since the shared admin login is used by several people."""
    allowed = {
        u.strip().lower()
        for u in os.getenv("ATTENDANCE_AUTHORIZER_USERNAMES", "superAdmin").split(",")
        if u.strip()
    }
    return user.is_authenticated and (user.role == "COO" or user.username.lower() in allowed)


class AttendanceViewSet(viewsets.ModelViewSet):
    """
    - CEO/HR: see attendance across all departments.
    - CTO: see attendance for the Development department only.
    - Business Head: see attendance for Sales and Marketing only.
    - Team Lead: see attendance for own department only.
    - Employee: see + mark only their own attendance (via check_in/check_out —
      direct create/update/destroy of an attendance record is manager-only).
    """
    serializer_class = AttendanceSerializer
    permission_classes = [permissions.IsAuthenticated, CanManageAttendance]
    filterset_class = AttendanceFilter

    def _annotate_and_order(self, qs):
        """Attach a display-ready department name + employee name (both derived
        via subquery since Attendance only stores raw employee_id/department_id,
        not FKs) and order consistently everywhere: date, then employee name,
        then team/department name — so same-date rows never come back "mixed"."""
        from apps.users.models import Department, User

        department_name_sq = Department.objects.filter(
            pk=OuterRef("department_id")
        ).values("name")[:1]
        full_name_sq = User.objects.filter(pk=OuterRef("employee_id")).annotate(
            full_name=Trim(Concat("first_name", Value(" "), "last_name"))
        ).values("full_name")[:1]

        qs = qs.annotate(
            department_name=Coalesce(
                Subquery(department_name_sq, output_field=CharField()), Value("")
            ),
            employee_full_name=Coalesce(
                Subquery(full_name_sq, output_field=CharField()), Value("")
            ),
        ).annotate(
            employee_display_name=Coalesce(
                NullIf(F("employee_full_name"), Value("")), F("employee_username")
            )
        )
        return qs.order_by("-date", "employee_display_name", "department_name")

    def get_queryset(self):
        user = self.request.user
        # Approved leaves add rows for coming days; those are not attendance yet.
        qs = Attendance.objects.filter(date__lte=timezone.localdate())
        if not self._sees_everyone(user):
            qs = own_or_department(qs, user, "employee_id")
        return self._annotate_and_order(qs)

    @staticmethod
    def _sees_everyone(user):
        return user.can_see_all_departments or user.has_grant("can_manage_employees")

    def _missing_rows(self):
        """With ?missing=, the people without a record, under the same filters
        as the stored rows (already checked by AttendanceFilter)."""
        params = self.request.query_params
        if not params.get("missing"):
            return []
        if not (params.get("date_from") and params.get("date_to")):
            raise ValidationError({"missing": "Give date_from and date_to as well."})
        from apps.users.models import User
        user = self.request.user
        people = User.objects.all()
        if not self._sees_everyone(user):
            people = own_or_department(people, user, "id")
        if params.get("employee_id"):
            people = people.filter(id=params["employee_id"])
        if params.get("department"):
            people = people.filter(department_id=params["department"])
        first, last = (datetime.strptime(params[key], "%Y-%m-%d").date() for key in ("date_from", "date_to"))
        rows = missing_rows(people, first, last)
        search = params.get("search", "").strip().lower()
        return [
            row for row in rows
            if search in row.employee_display_name.lower() or search in row.employee_username.lower()
        ]

    def list(self, request, *args, **kwargs):
        rows = self.filter_queryset(self.get_queryset())
        missing = self._missing_rows()
        if missing:
            rows = sorted([*rows, *missing], key=lambda r: (r.employee_display_name.lower(), r.employee_id))
            rows.sort(key=lambda r: r.date, reverse=True)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    def _resolve_target(self, requester, employee_id):
        from apps.users.models import User
        if employee_id is None:
            raise ValidationError({"employee_id": "employee_id is required."})
        target = User.objects.filter(id=employee_id).first()
        if target is None:
            raise ValidationError({"employee_id": "No employee exists with this employee_id."})
        if requester.is_department_manager and not requester.manages_all("can_manage_employees") and not requester.manages_department(target.department_id):
            raise ValidationError({"employee_id": "You can only manage attendance within your own department."})
        return target

    def perform_create(self, serializer):
        target = self._resolve_target(self.request.user, serializer.validated_data.get("employee_id"))
        row = serializer.save(employee_id=target.id, employee_username=target.username, department_id=target.department_id)
        self._apply_leave(row)

    def perform_update(self, serializer):
        instance = serializer.instance
        new_employee_id = serializer.validated_data.get("employee_id", instance.employee_id)
        if new_employee_id != instance.employee_id:
            target = self._resolve_target(self.request.user, new_employee_id)
            serializer.save(employee_id=target.id, employee_username=target.username, department_id=target.department_id)
        else:
            serializer.save()
        self._apply_leave(serializer.instance)

    @staticmethod
    def _apply_leave(row):
        """An approved leave decides the day's status, not whoever marked it."""
        leave_days.refresh(row.employee_id, [row.date])
        row.refresh_from_db()

    @action(detail=False, methods=["post"])
    def check_in(self, request):
        require_office_network(request)
        user = request.user
        now = timezone.now()
        status_value = arrival_status(now)

        obj, created = Attendance.objects.get_or_create(
            employee_id=user.id,
            date=timezone.localtime(now).date(),
            defaults={
                "employee_username": user.username,
                "department_id": user.department_id,
                "status": status_value,
                "check_in": now,
            },
        )

        if not created and obj.check_in is None:
            # The day was already marked (approved leave, absent) before arrival.
            obj.check_in, obj.check_out, obj.status = now, None, status_value
            obj.save(update_fields=["check_in", "check_out", "status"])
        elif not created:
            # The dashboard toggle is reversible: if the employee checked out
            # earlier today and switches the toggle back ON, reopen the same
            # attendance record instead of creating a second row (the model
            # intentionally has one row per employee/date). Preserve the
            # original check-in timestamp and simply clear check_out.
            if obj.check_out is not None:
                obj.check_out = None
                obj.save(update_fields=["check_out"])
                return Response(AttendanceSerializer(obj).data)

            return Response(
                {
                    "detail": "You have already checked in today.",
                    "data": AttendanceSerializer(obj).data,
                },
                status=400,
            )

        self._apply_leave(obj)
        return Response(AttendanceSerializer(obj).data)

    @action(detail=False, methods=["post"])
    def mark_present(self, request):
        """Super admin and COO only. Mark attendance for an employee at any time of day
        (e.g. they forgot to check in). Creates the day's record or corrects
        an existing one, and records who did it and why. Body: employee_id,
        reason (required), date (optional, YYYY-MM-DD, default today),
        check_in_time (optional HH:MM, default 9:30 shift start; may not be
        in the future), status (optional PRESENT/LATE/HALF_DAY, default
        PRESENT)."""
        admin = request.user
        if not can_authorize_attendance(admin):
            raise PermissionDenied("You are not authorized to manually mark attendance.")

        target = self._resolve_target(admin, request.data.get("employee_id"))
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            raise ValidationError({"reason": "A reason is required to authorize attendance."})

        local_now = timezone.localtime(timezone.now())
        raw_date = request.data.get("date")
        try:
            day = datetime.strptime(raw_date, "%Y-%m-%d").date() if raw_date else local_now.date()
        except (TypeError, ValueError):
            raise ValidationError({"date": "Use the format YYYY-MM-DD."})
        if day > local_now.date():
            raise ValidationError({"date": "Attendance cannot be marked for a future date."})

        raw_time = request.data.get("check_in_time")
        try:
            in_time = datetime.strptime(raw_time, "%H:%M").time() if raw_time else SHIFT_START
        except (TypeError, ValueError):
            raise ValidationError({"check_in_time": "Use the format HH:MM."})
        check_in = timezone.make_aware(datetime.combine(day, in_time))
        if not raw_time and check_in > timezone.now():
            check_in = timezone.now()
        if check_in > timezone.now():
            raise ValidationError({"check_in_time": "Arrival time cannot be in the future."})

        status_value = request.data.get("status") or Attendance.Status.PRESENT
        if status_value not in (Attendance.Status.PRESENT, Attendance.Status.LATE, Attendance.Status.HALF_DAY):
            raise ValidationError({"status": "Status must be PRESENT, LATE or HALF_DAY."})

        obj, _ = Attendance.objects.update_or_create(
            employee_id=target.id,
            date=day,
            defaults={
                "employee_username": target.username,
                "department_id": target.department_id,
                "status": status_value,
                "check_in": check_in,
                "is_manual": True,
                "marked_by_id": admin.id,
                "marked_by_username": admin.username,
                "mark_reason": reason[:500],
                "marked_at": timezone.now(),
            },
        )
        self._apply_leave(obj)
        return Response(AttendanceSerializer(obj).data)

    @action(detail=False, methods=["post"])
    def check_out(self, request):
        require_office_network(request)
        user = request.user
        try:
            obj = Attendance.objects.get(
                employee_id=user.id, date=timezone.localdate(), check_in__isnull=False)
        except Attendance.DoesNotExist:
            return Response({"detail": "No check-in found for today."}, status=400)

        if obj.check_out is not None:
            return Response(
                {
                    "detail": "You have already checked out today.",
                    "data": AttendanceSerializer(obj).data,
                },
                status=400,
            )

        obj.check_out = timezone.now()
        if obj.status == Attendance.Status.LATE and worked_full_day(obj.check_in, obj.check_out):
            obj.status = Attendance.Status.PRESENT
        obj.save()
        return Response(AttendanceSerializer(obj).data)

    @action(detail=False, methods=["get"])
    def monthly_report(self, request):
        """HR, Admin and COO: everyone's month with late and absent days and
        leaves. ?month=YYYY-MM, default the current month."""
        if not (is_superadmin(request.user) or request.user.is_hr):
            raise PermissionDenied("Only HR and Admin can see the monthly report.")
        raw_month = request.query_params.get("month")
        try:
            month = datetime.strptime(raw_month, "%Y-%m") if raw_month else timezone.localdate()
        except ValueError:
            raise ValidationError({"month": "Use the format YYYY-MM."})
        return Response({
            "month": f"{month.year:04d}-{month.month:02d}",
            "employees": monthly_report(month.year, month.month),
        })

    @action(detail=False, methods=["get"])
    def export_csv(self, request):
        """A period's attendance as a CSV download, grouped for readability
        rather than just date-sorted:
          - Team Lead (and anyone else scoped to a single department, or an
            employee downloading only their own rows): one employee's full
            month, in date order, then the next employee — alphabetically.
          - Anyone who can see all departments (CEO/HR/Admin), or several (Business Head): one
            department's employees (each employee's full month together),
            then the next department — alphabetically, department by
            department.
        Defaults to the current calendar month; pass ?year=YYYY&month=M to
        export a different one, or ?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD for
        any range of days (?department=ID and ?search=NAME narrow it down, see
        AttendanceFilter; ?missing=include adds people without a record),
        and ?employee_id=ID to scope the export to
        a single employee (still subject to the normal department/self
        scoping above — a Team Lead can't pass another department's id).
        Check-in/out are local time, split into a clear date + time,
        department is shown by name, and a blank row separates each group
        for readability in Excel/Sheets."""
        user = request.user
        queryset = self.filter_queryset(self.get_queryset())

        today_local = timezone.localtime(timezone.now()).date()
        year = today_local.year
        month = today_local.month
        raw_year = request.query_params.get("year")
        raw_month = request.query_params.get("month")
        if raw_year and raw_year.isdigit():
            year = int(raw_year)
        if raw_month and raw_month.isdigit() and 1 <= int(raw_month) <= 12:
            month = int(raw_month)

        # Already applied by AttendanceFilter, which also rejects invalid dates.
        first, last = request.query_params.get("date_from"), request.query_params.get("date_to")
        single_day = bool(first) and first == last
        if first or last:
            period = first if single_day else f"{first or 'start'}_to_{last or today_local}"
        else:
            queryset = queryset.filter(date__year=year, date__month=month)
            period = f"{year:04d}-{month:02d}"

        raw_employee_id = request.query_params.get("employee_id")
        filename_suffix = ""
        if raw_employee_id and raw_employee_id.isdigit():
            queryset = queryset.filter(employee_id=int(raw_employee_id))
            username = queryset.values_list("employee_username", flat=True).first()
            if username:
                filename_suffix = f"_{username}"

        several_departments = self._sees_everyone(user) or user.is_business_head
        if several_departments:
            queryset = queryset.order_by("department_name", "employee_display_name", "date")

            def group_key(record):
                return (record.department_id, record.employee_id)
        else:
            queryset = queryset.order_by("employee_display_name", "date")

            def group_key(record):
                return record.employee_id

        records = list(queryset)
        missing = self._missing_rows()
        if missing:
            records = sorted([*records, *missing], key=lambda r: (
                r.department_name.lower() if several_departments else "",
                r.employee_display_name.lower(), r.employee_id, r.date))

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        # UTF-8 BOM so Excel reads the file as UTF-8 (otherwise "—" shows as "â€”").
        response.write("﻿")
        response["Content-Disposition"] = (
            f'attachment; filename="attendance_{period}{filename_suffix}.csv"'
        )
        writer = csv.writer(response)
        writer.writerow(
            ["Employee", "Username", "Department", "Date", "Check In (PKT)", "Check Out (PKT)", "Hours", "Location", "Status"]
        )

        sentinel = object()
        previous_key = sentinel
        for record in records:
            key = group_key(record)
            # One day has one row per employee: nothing to group.
            if previous_key is not sentinel and key != previous_key and not single_day:
                writer.writerow([])
            previous_key = key

            check_in_local = timezone.localtime(record.check_in) if record.check_in else None
            check_out_local = timezone.localtime(record.check_out) if record.check_out else None
            hours = ""
            if check_in_local and check_out_local:
                total_minutes = int((check_out_local - check_in_local).total_seconds() // 60)
                if total_minutes >= 0:
                    h, m = divmod(total_minutes, 60)
                    hours = f"{h}h {m:02d}m"

            writer.writerow([
                record.employee_display_name,
                record.employee_username,
                record.department_name or "—",
                # Text like "Thu, 01 Oct 2026" so Excel never shows ######## in a narrow column.
                record.date.strftime("%a, %d %b %Y"),
                check_in_local.strftime("%I:%M %p") if check_in_local else "—",
                check_out_local.strftime("%I:%M %p") if check_out_local else "—",
                hours or "—",
                record.get_location_display() if check_in_local else "—",
                record.status_label,
            ])
        return response