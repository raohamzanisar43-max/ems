from datetime import timedelta

from django.db import migrations, models


def show_approved_leaves(apps, schema_editor):
    """Leaves approved before this release: mark their days as Leave."""
    Attendance = apps.get_model("attendance", "Attendance")
    LeaveRequest = apps.get_model("leaves", "LeaveRequest")
    for leave in LeaveRequest.objects.filter(status="APPROVED").exclude(leave_type="SHORT"):
        # Older requests had no length limit.
        length = min((leave.end_date - leave.start_date).days + 1, 367)
        days = [leave.start_date + timedelta(days=n) for n in range(length)]
        Attendance.objects.filter(
            employee_id=leave.employee_id, date__range=(leave.start_date, leave.end_date),
            status="ABSENT", check_in__isnull=True,
        ).update(status="LEAVE")
        Attendance.objects.bulk_create([
            Attendance(
                employee_id=leave.employee_id, employee_username=leave.employee_username,
                department_id=leave.department_id, date=day, status="LEAVE")
            for day in days if day.weekday() < 5  # Monday to Friday
        ], ignore_conflicts=True)


class Migration(migrations.Migration):

    dependencies = [
        ("attendance", "0006_attendance_alert"),
        ("leaves", "0002_short_leave"),
    ]

    operations = [
        migrations.AlterField(
            model_name="attendance",
            name="status",
            field=models.CharField(choices=[("PRESENT", "Present"), ("ABSENT", "Absent"), ("LATE", "Late"), ("HALF_DAY", "Half Day"), ("SHORT_LEAVE", "Short"), ("LEAVE", "Leave")], default="PRESENT", max_length=20),
        ),
        migrations.RunPython(show_approved_leaves, migrations.RunPython.noop),
    ]
