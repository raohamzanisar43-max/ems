from rest_framework import serializers
from .models import DailyReport


class DailyReportSerializer(serializers.ModelSerializer):
    task_title = serializers.SerializerMethodField()
    can_review = serializers.SerializerMethodField()

    class Meta:
        model = DailyReport
        fields = [
            "id", "employee_id", "employee_username", "department_id",
            "report_date", "summary", "task_id", "task_title", "hours_worked",
            "review_status", "reviewed_by_id", "review_comment", "reviewed_at", "created_at", "can_review",
        ]
        read_only_fields = [
            "employee_id", "employee_username", "department_id",
            "review_status", "reviewed_by_id", "review_comment", "reviewed_at", "created_at",
        ]

    def validate_report_date(self, value):
        # employee_id is set by the server, so DRF can't check the
        # one-report-per-day constraint by itself.
        employee_id = self.instance.employee_id if self.instance else self.context["request"].user.id
        duplicates = DailyReport.objects.filter(employee_id=employee_id, report_date=value)
        if self.instance:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError("A report has already been submitted for this date.")
        return value

    def get_can_review(self, obj):
        access = self.context.get("access")
        return bool(
            access and obj.review_status == DailyReport.ReviewStatus.PENDING_REVIEW and access.can_review(obj))

    def get_task_title(self, obj):
        if not obj.task_id:
            return None
        from apps.tasks.models import Task
        t = Task.objects.filter(id=obj.task_id).first()
        return t.title if t else None


class ReviewReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = DailyReport
        fields = ["review_status", "review_comment"]
