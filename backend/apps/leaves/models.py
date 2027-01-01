from django.db import models


class LeaveRequest(models.Model):
    class LeaveType(models.TextChoices):
        SICK = "SICK", "Sick"
        CASUAL = "CASUAL", "Casual"
        SHORT = "SHORT", "Short"
        ANNUAL = "ANNUAL", "Annual"
        STUDY = "STUDY", "Study"
        UNPAID = "UNPAID", "Unpaid"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    employee_id = models.IntegerField()
    employee_username = models.CharField(max_length=150)
    department_id = models.IntegerField(null=True, blank=True)

    leave_type = models.CharField(max_length=20, choices=LeaveType.choices, default=LeaveType.CASUAL)
    start_date = models.DateField()
    end_date = models.DateField()
    # Only for SHORT leave: a few hours on a single day.
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    reason = models.TextField(blank=True)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    reviewed_by_id = models.IntegerField(null=True, blank=True)
    review_comment = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    # What the line manager and HR each decided. `status` becomes APPROVED once
    # both have approved, and REJECTED as soon as one rejects.
    manager_status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    manager_reviewed_by_id = models.IntegerField(null=True, blank=True)
    manager_reviewed_at = models.DateTimeField(null=True, blank=True)
    hr_status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    hr_reviewed_by_id = models.IntegerField(null=True, blank=True)
    hr_reviewed_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.employee_username} - {self.start_date} to {self.end_date} ({self.status})"
