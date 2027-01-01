from django.db import models


class Attendance(models.Model):
    class Status(models.TextChoices):
        PRESENT = "PRESENT", "Present"
        ABSENT = "ABSENT", "Absent"
        LATE = "LATE", "Late"
        HALF_DAY = "HALF_DAY", "Half Day"
        # Set from approved leaves, see leave_days.py.
        SHORT_LEAVE = "SHORT_LEAVE", "Short"
        LEAVE = "LEAVE", "Leave"

    # Only on the unsaved rows from missing.py.
    NOT_CHECKED_IN = "NOT_CHECKED_IN"

    class Location(models.TextChoices):
        OFFICE = "OFFICE", "Office (HQ)"
        REMOTE = "REMOTE", "Remote"

    employee_id = models.IntegerField()
    employee_username = models.CharField(max_length=150)
    department_id = models.IntegerField(null=True, blank=True)

    date = models.DateField()
    check_in = models.DateTimeField(null=True, blank=True)
    check_out = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PRESENT)
    # Defaults to OFFICE since check-in already requires office Wi-Fi (see
    # office_network.py) when that restriction is on — this field just makes
    # that fact visible in the table/CSV rather than changing check-in behavior.
    location = models.CharField(max_length=20, choices=Location.choices, default=Location.OFFICE)

    # Audit trail for attendance authorized manually by a super admin (employee
    # arrived on time but forgot to check in).
    is_manual = models.BooleanField(default=False)
    marked_by_id = models.IntegerField(null=True, blank=True)
    marked_by_username = models.CharField(max_length=150, blank=True, default="")
    mark_reason = models.CharField(max_length=500, blank=True, default="")
    marked_at = models.DateTimeField(null=True, blank=True)

    # Set once the "you forgot to check out" email has gone out, so the
    # scheduler never emails the same person twice for the same day.
    checkout_reminder_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ["employee_id", "date"]
        ordering = ["-date"]

    def __str__(self):
        return f"{self.employee_username} - {self.date} ({self.status})"

    @property
    def status_label(self):
        return "Not checked in" if self.status == self.NOT_CHECKED_IN else self.get_status_display()


class AttendanceAlert(models.Model):
    """One alert that was (or is being) sent, so none goes out twice."""
    class Kind(models.TextChoices):
        CHECK_IN = "CHECK_IN", "Not checked in"
        CHECK_OUT = "CHECK_OUT", "Not checked out"

    date = models.DateField()
    kind = models.CharField(max_length=10, choices=Kind.choices)
    slot = models.TimeField()
    # "user:<id>", "hours:<id>" and "hr" for EMS alerts, "email:<user id>" and
    # "whatsapp:<number>" for HR, "own-email:<id>" and "own-whatsapp:<id>" for the employee.
    recipient = models.CharField(max_length=60)
    attempts = models.PositiveSmallIntegerField(default=0)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ["date", "kind", "slot", "recipient"]

    def __str__(self):
        return f"{self.kind} {self.date} {self.slot} -> {self.recipient}"
