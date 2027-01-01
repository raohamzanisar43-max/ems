import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.functional import cached_property
from rest_framework import viewsets, permissions
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from apps.attendance import leave_days
from apps.common.permissions import can_see_all_work, is_superadmin
from apps.notifications.models import Notification
from apps.users.line_managers import managed_by, managers_of
from apps.users.models import User
from .models import LeaveRequest
from .paid import (
    ALLOWANCES, ANNUAL_MAX_DAYS, SHORT_LEAVE_MIN_MINUTES, SHORT_LEAVES_PER_MONTH, PaidLeave, leave_dates,
    short_leaves_used,
)
from .serializers import LeaveRequestSerializer, ReviewLeaveRequestSerializer

logger = logging.getLogger(__name__)


class LeaveAccess:
    """Whose leaves a user can see and approve.

    - Admin, COO, HR and people given "review leaves & reports": everyone's.
    - Line managers: those of the people who report to them.
    - CTO / Business Head: also those of their departments.
    - Operation Manager and people given "see all departments": see everyone's,
      approve only as a line manager.
    Nobody approves their own.
    """

    def __init__(self, user):
        self.user = user
        self.reviews_all = is_superadmin(user) or user.is_hr or user.has_grant("can_review_leaves_reports")
        self.sees_all = self.reviews_all or can_see_all_work(user)

    @cached_property
    def department_ids(self):
        # Team leads are limited to the people they are the line manager of.
        return [] if self.user.is_team_lead else self.user.visible_department_ids

    @cached_property
    def managed_ids(self):
        return set(managed_by(self.user).values_list("id", flat=True))

    def visible(self, queryset):
        if self.sees_all:
            return queryset
        return queryset.filter(
            Q(employee_id=self.user.id)
            | Q(employee_id__in=self.managed_ids)
            | Q(department_id__in=self.department_ids)
        )

    def can_review(self, leave):
        if leave.employee_id == self.user.id:
            return False
        return (
            self.reviews_all
            or leave.employee_id in self.managed_ids
            or leave.department_id in self.department_ids
        )


def describe(leave):
    dates = f"{leave.start_date:%d %b %Y}"
    if leave.end_date != leave.start_date:
        dates += f" to {leave.end_date:%d %b %Y}"
    if leave.start_time and leave.end_time:
        dates += f", {leave.start_time:%I:%M %p} to {leave.end_time:%I:%M %p}"
    return f"{leave.get_leave_type_display().lower()} leave ({dates})"


class LeaveRequestViewSet(viewsets.ModelViewSet):
    serializer_class = LeaveRequestSerializer
    permission_classes = [permissions.IsAuthenticated]

    @cached_property
    def access(self):
        return LeaveAccess(self.request.user)

    def get_serializer_context(self):
        return {**super().get_serializer_context(), "access": self.access}

    def get_queryset(self):
        return self.access.visible(LeaveRequest.objects.all())

    def perform_create(self, serializer):
        user = self.request.user
        leave = serializer.save(
            employee_id=user.id,
            employee_username=user.username,
            department_id=user.department_id,
        )
        # Either the line manager or HR can approve it, so tell both.
        hr_ids = User.objects.filter(role=User.Role.HR, is_active=True).values_list("id", flat=True)
        approvers = ({*managers_of(user), *hr_ids}) - {user.id}
        name = f"{user.first_name} {user.last_name}".strip() or user.username
        Notification.objects.bulk_create(
            Notification(recipient_id=approver, message=f"{name} applied for {describe(leave)}. Please review it.")
            for approver in approvers
        )

    def _assert_still_editable(self, instance):
        user = self.request.user
        if is_superadmin(user):
            return
        if instance.employee_id != user.id:
            if user.can_review_leaves_reports and self.access.can_review(instance):
                return
            raise PermissionDenied("You can only change your own leave request.")
        if instance.status != LeaveRequest.Status.PENDING:
            raise PermissionDenied("This leave request has already been reviewed and can no longer be changed.")

    def perform_update(self, serializer):
        self._assert_still_editable(serializer.instance)
        old_dates = leave_dates(serializer.instance)
        with transaction.atomic():
            leave = serializer.save()
            if leave.status == LeaveRequest.Status.APPROVED:
                leave_days.refresh(leave.employee_id, old_dates + leave_dates(leave))

    def perform_destroy(self, instance):
        self._assert_still_editable(instance)
        with transaction.atomic():
            instance.delete()
            if instance.status == LeaveRequest.Status.APPROVED:
                leave_days.refresh(instance.employee_id, leave_dates(instance))

    @action(detail=False, methods=["get"])
    def balance(self, request):
        """The caller's own leaves: taken and left, this month or year."""
        today = timezone.localdate()
        paid = PaidLeave(request.user.id)
        return Response({
            "leaves": [paid.balance(leave_type, today) for leave_type in ALLOWANCES],
            "annual_max_days": ANNUAL_MAX_DAYS,
            "short_allowed": SHORT_LEAVES_PER_MONTH,
            "short_remaining": max(0, SHORT_LEAVES_PER_MONTH - short_leaves_used(request.user.id, today)),
            "short_min_minutes": SHORT_LEAVE_MIN_MINUTES,
        })

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        leave_request = self.get_object()
        if leave_request.employee_id == request.user.id:
            raise PermissionDenied("You cannot approve or reject your own leave request.")
        if not self.access.can_review(leave_request):
            raise PermissionDenied("Only this employee's line manager or HR can review their leave.")

        with transaction.atomic():
            # Several people can review the same request: the first decision stands.
            leave_request = LeaveRequest.objects.select_for_update().get(pk=leave_request.pk)
            if leave_request.status != LeaveRequest.Status.PENDING:
                raise ValidationError({"detail": "This leave request has already been reviewed."})
            serializer = ReviewLeaveRequestSerializer(leave_request, data=request.data)
            serializer.is_valid(raise_exception=True)
            updated = serializer.save(
                reviewed_by_id=request.user.id,
                reviewed_at=timezone.now(),
            )
            if updated.status == LeaveRequest.Status.APPROVED:
                leave_days.refresh(updated.employee_id, leave_dates(updated))

        try:
            Notification.objects.create(
                recipient_id=updated.employee_id,
                message=f"Your {describe(updated)} was {updated.status.lower()} by @{request.user.username}.",
            )
        except Exception:
            logger.exception("Could not notify user %s about their leave", updated.employee_id)

        return Response(self.get_serializer(updated).data)
