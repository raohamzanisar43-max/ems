from django.utils import timezone
from django.utils.functional import cached_property
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from apps.common.permissions import own_or_department
from apps.users.line_managers import managed_by
from .models import DailyReport
from .serializers import DailyReportSerializer, ReviewReportSerializer


class ReportAccess:
    """Whose reports a user can review: everyone's, those of the departments
    they manage, or those of the people who report to them."""

    def __init__(self, user):
        self.user = user
        self.reviews_all = user.manages_all("can_review_leaves_reports")

    @cached_property
    def department_ids(self):
        return self.user.visible_department_ids

    @cached_property
    def managed_ids(self):
        return set(managed_by(self.user).values_list("id", flat=True))

    def manages(self, report):
        return self.reviews_all or report.department_id in self.department_ids

    def can_review(self, report):
        return self.manages(report) or report.employee_id in self.managed_ids


class DailyReportViewSet(viewsets.ModelViewSet):
    serializer_class = DailyReportSerializer
    permission_classes = [permissions.IsAuthenticated]

    @cached_property
    def access(self):
        return ReportAccess(self.request.user)

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "access": self.access}

    def get_queryset(self):
        user = self.request.user
        qs = DailyReport.objects.all()
        if user.can_see_all_departments or self.access.reviews_all:
            return qs
        return own_or_department(qs, user, "employee_id")

    def perform_create(self, serializer):
        user = self.request.user
        serializer.save(
            employee_id=user.id,
            employee_username=user.username,
            department_id=user.department_id,
        )

    def _assert_still_editable(self, instance):
        user = self.request.user
        if self.access.manages(instance):
            return
        if instance.employee_id != user.id:
            raise PermissionDenied("You can only change your own report.")
        if instance.review_status != DailyReport.ReviewStatus.PENDING_REVIEW:
            raise PermissionDenied("This report has already been reviewed and can no longer be changed.")

    def perform_update(self, serializer):
        self._assert_still_editable(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        self._assert_still_editable(instance)
        instance.delete()

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        report = self.get_object()
        if not self.access.can_review(report):
            raise PermissionDenied("You can only review the reports of people who report to you.")
        serializer = ReviewReportSerializer(report, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save(
            review_status=DailyReport.ReviewStatus.REVIEWED,
            reviewed_by_id=request.user.id,
            reviewed_at=timezone.now(),
        )
        return Response(self.get_serializer(report).data)
