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
    Nobody approves their own. The line manager and HR each decide for their
    own side (`sides`), and a leave is approved once both have (`waiting_for`).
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

    @cached_property
    def hr_ids(self):
        return set(hr_ids())

    def visible(self, queryset):
        if self.sees_all:
            return queryset
        return queryset.filter(
            Q(employee_id=self.user.id)
            | Q(employee_id__in=self.managed_ids)
            | Q(department_id__in=self.department_ids)
        )

    def sides(self, leave):
        """Whose decision this user's review is: "manager", "hr", both (HR
        staff reviewing their own team) or neither."""
        if leave.employee_id == self.user.id:
            return []
        manages = leave.employee_id in self.managed_ids or leave.department_id in self.department_ids
        sides = ["manager"] if manages else []
        # Admin and COO decide on HR's side, except for people they manage;
        # for those too when there is nobody else in HR to do it.
        other_hr = self.hr_ids - {leave.employee_id}
        if self.user.is_hr or (self.reviews_all and not (manages and other_hr)):
            sides.append("hr")
        return sides

    def open_sides(self, leave):
        sides = self.sides(leave)
        undecided = [side for side in sides if getattr(leave, f"{side}_status") == LeaveRequest.Status.PENDING]
        if (not undecided and "hr" in sides and leave.status == LeaveRequest.Status.PENDING
                and not waiting_for(leave)):
            # The line manager it was waiting for is gone: HR can complete it.
            return ["hr"]
        return undecided

    def can_review(self, leave):
        return bool(self.sides(leave))


def waiting_for(leave):
    """The sides that still have to approve a pending leave. An employee
    without a line manager only needs HR."""
    if leave.status != LeaveRequest.Status.PENDING:
        return []
    sides = []
    if leave.manager_status == LeaveRequest.Status.PENDING:
        employee = User.objects.select_related("reporting_manager").filter(id=leave.employee_id).first()
        if employee and managers_of(employee):
            sides.append("manager")
    if leave.hr_status == LeaveRequest.Status.PENDING:
        sides.append("hr")
    return sides


def hr_ids():
    return User.objects.filter(role=User.Role.HR, is_active=True).values_list("id", flat=True)


SIDE_NAMES = {"manager": "line manager", "hr": "HR"}


def tell_employee(leave, sides, reviewer):
    """What was decided, and whose approval is still missing."""
    message = f"Your {describe(leave)} was {getattr(leave, f'{sides[0]}_status').lower()} by @{reviewer.username}"
    waiting = waiting_for(leave)
    if waiting:
        message += f". It still needs approval from {' and '.join(SIDE_NAMES[side] for side in waiting)}"
    elif leave.status == LeaveRequest.Status.APPROVED and leave.manager_status == leave.hr_status:
        message += " and is now fully approved"
    Notification.objects.create(recipient_id=leave.employee_id, message=f"{message}.")


def tell_other_side(leave, sides, reviewer):
    """Let HR know what the line manager decided, and the other way round."""
    employee = User.objects.select_related("reporting_manager").filter(id=leave.employee_id).first()
    if employee is None or len(sides) == 2:
        return
    if sides == ["manager"]:
        who, other, recipients = "Line manager", "hr", hr_ids()
    else:
        who = "HR" if reviewer.is_hr else reviewer.get_role_display()
        other, recipients = "manager", managers_of(employee)
    decision = getattr(leave, f"{sides[0]}_status").lower()
    name = f"{employee.first_name} {employee.last_name}".strip() or employee.username
    message = f"{who} @{reviewer.username} {decision} {name}'s {describe(leave)}."
    if other in waiting_for(leave):
        message += " It still needs your approval."
    Notification.objects.bulk_create(
        Notification(recipient_id=recipient, message=message)
        for recipient in {*recipients} - {reviewer.id, employee.id}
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
        # Both the line manager and HR have to approve it.
        approvers = ({*managers_of(user), *hr_ids()}) - {user.id}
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
        # Also after one approval: it was given for these dates.
        if {instance.status, instance.manager_status, instance.hr_status} != {LeaveRequest.Status.PENDING}:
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
            # Several people can review the same request. It is approved once
            # both sides have approved; one rejection is enough to reject it.
            leave = LeaveRequest.objects.select_for_update().get(pk=leave_request.pk)
            pending = leave.status == LeaveRequest.Status.PENDING
            sides = self.access.open_sides(leave)
            if not sides or leave.status == LeaveRequest.Status.REJECTED:
                raise ValidationError({"detail": "This leave request has already been reviewed."})
            serializer = ReviewLeaveRequestSerializer(leave, data=request.data)
            serializer.is_valid(raise_exception=True)
            decision, now = serializer.validated_data["status"], timezone.now()
            # Approved by one side only, from before both were needed.
            if not pending and decision != LeaveRequest.Status.APPROVED:
                raise ValidationError({"detail": "This leave is already approved and can no longer be rejected."})
            for side in sides:
                setattr(leave, f"{side}_status", decision)
                setattr(leave, f"{side}_reviewed_by_id", request.user.id)
                setattr(leave, f"{side}_reviewed_at", now)
            note = serializer.validated_data.get("review_comment", "").strip()
            leave.review_comment = "; ".join(filter(None, [leave.review_comment, note]))
            if pending and (decision == LeaveRequest.Status.REJECTED or not waiting_for(leave)):
                leave.status, leave.reviewed_by_id, leave.reviewed_at = decision, request.user.id, now
            leave.save()
            if pending and leave.status == LeaveRequest.Status.APPROVED:
                leave_days.refresh(leave.employee_id, leave_dates(leave))

        try:
            if pending:
                tell_employee(leave, sides, request.user)
            tell_other_side(leave, sides, request.user)
        except Exception:
            logger.exception("Could not send the notifications about the leave of user %s", leave.employee_id)

        return Response(self.get_serializer(leave).data)
