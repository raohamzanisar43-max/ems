from datetime import datetime, timedelta

from django.utils import timezone
from rest_framework import serializers
from apps.attendance.shift import SHIFT_END, SHIFT_START, is_day_off
from apps.users.line_managers import managers_of
from apps.users.models import User
from .models import LeaveRequest
from .paid import (
    ANNUAL_MAX_DAYS, SHORT_LEAVE_MIN_MINUTES, SHORT_LEAVES_PER_MONTH, PaidLeave, has_casual_leave,
    leave_dates, short_leaves_used,
)


class LeaveRequestSerializer(serializers.ModelSerializer):
    paid_days = serializers.SerializerMethodField()
    unpaid_days = serializers.SerializerMethodField()
    reviewed_by_username = serializers.SerializerMethodField()
    can_review = serializers.SerializerMethodField()
    can_add_approval = serializers.SerializerMethodField()
    approvals = serializers.SerializerMethodField()
    waiting_for = serializers.SerializerMethodField()
    balance = serializers.SerializerMethodField()

    class Meta:
        model = LeaveRequest
        fields = [
            "id", "employee_id", "employee_username", "department_id",
            "leave_type", "start_date", "end_date", "start_time", "end_time", "reason",
            "status", "reviewed_by_id", "review_comment", "reviewed_at", "created_at",
            "paid_days", "unpaid_days", "reviewed_by_username", "can_review", "can_add_approval",
            "approvals", "waiting_for", "balance",
        ]
        read_only_fields = [
            "employee_id", "employee_username", "department_id",
            "status", "reviewed_by_id", "review_comment", "reviewed_at", "created_at",
        ]

    def _paid_leave(self, obj):
        # One lookup per employee, shared by every row of a list.
        cache = self.context.setdefault("paid_leave", {})
        if obj.employee_id not in cache:
            cache[obj.employee_id] = PaidLeave(obj.employee_id)
        return cache[obj.employee_id]

    def get_paid_days(self, obj):
        return self._paid_leave(obj).split(obj)[0]

    def get_unpaid_days(self, obj):
        return self._paid_leave(obj).split(obj)[1]

    def get_balance(self, obj):
        """What the employee has taken and has left of this type, for the approver."""
        return self._paid_leave(obj).balance(obj.leave_type, obj.start_date)

    def _username(self, user_id):
        if not user_id:
            return None
        cache = self.context.setdefault("reviewers", {})
        if user_id not in cache:
            cache[user_id] = User.objects.filter(id=user_id).values_list("username", flat=True).first()
        return cache[user_id]

    def _line_managers(self, employee_id):
        cache = self.context.setdefault("line_managers", {})
        if employee_id not in cache:
            employee = User.objects.select_related("reporting_manager").filter(id=employee_id).first()
            cache[employee_id] = [self._username(i) for i in managers_of(employee)] if employee else []
        return cache[employee_id]

    def get_reviewed_by_username(self, obj):
        return self._username(obj.reviewed_by_id)

    def get_approvals(self, obj):
        """What the line manager and HR each decided, so both can see it."""
        return {
            "manager": {
                "status": obj.manager_status,
                "by": self._username(obj.manager_reviewed_by_id),
                "at": obj.manager_reviewed_at,
                "line_managers": self._line_managers(obj.employee_id),
            },
            "hr": {
                "status": obj.hr_status,
                "by": self._username(obj.hr_reviewed_by_id),
                "at": obj.hr_reviewed_at,
            },
        }

    def get_waiting_for(self, obj):
        """The sides, "manager" and "hr", whose approval is still missing."""
        from .views import waiting_for
        return waiting_for(obj)

    def get_can_review(self, obj):
        access = self.context.get("access")
        return bool(access and obj.status == LeaveRequest.Status.PENDING and access.open_sides(obj))

    def get_can_add_approval(self, obj):
        """Approved by the other side only, from before both were needed."""
        access = self.context.get("access")
        return bool(access and access.open_sides(obj) and obj.status == LeaveRequest.Status.APPROVED)

    def validate(self, data):
        start = data.get("start_date", getattr(self.instance, "start_date", None))
        end = data.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError("end_date cannot be before start_date")
        if start and end and end - start > timedelta(days=366):
            raise serializers.ValidationError("A leave request cannot be longer than one year.")
        leave_type = data.get("leave_type", getattr(self.instance, "leave_type", None))
        if leave_type == LeaveRequest.LeaveType.SHORT:
            self._validate_short(data, start, end)
        else:
            data["start_time"] = data["end_time"] = None
            if data.keys() & {"leave_type", "start_date", "end_date"}:
                self._validate_length(leave_type, leave_dates(LeaveRequest(start_date=start, end_date=end)))
        return data

    def _validate_length(self, leave_type, dates):
        if leave_type == LeaveRequest.LeaveType.ANNUAL and len(dates) > ANNUAL_MAX_DAYS:
            raise serializers.ValidationError(
                f"You can take at most {ANNUAL_MAX_DAYS} annual leave days together.")
        if leave_type != LeaveRequest.LeaveType.CASUAL:
            return
        if len(dates) != 1:
            raise serializers.ValidationError(
                "Casual leave is one working day at a time. For more days, apply for annual leave.")
        employee_id = self.instance.employee_id if self.instance else self.context["request"].user.id
        if has_casual_leave(employee_id, dates[0], self.instance.id if self.instance else None):
            raise serializers.ValidationError(
                f"The casual leave for {dates[0]:%B %Y} is already used. You get one each month.")

    def _validate_short(self, data, start, end):
        if start != end:
            raise serializers.ValidationError("A short leave must be on a single day.")
        start_time = data.get("start_time", getattr(self.instance, "start_time", None))
        end_time = data.get("end_time", getattr(self.instance, "end_time", None))
        if not start_time or not end_time:
            raise serializers.ValidationError("Enter the start and end time of the short leave.")
        if is_day_off(start):
            raise serializers.ValidationError("Saturday and Sunday are already off.")
        if start_time < SHIFT_START or end_time > SHIFT_END:
            raise serializers.ValidationError(
                f"A short leave must be within office hours, {SHIFT_START:%I:%M %p} to {SHIFT_END:%I:%M %p}.")
        length = datetime.combine(start, end_time) - datetime.combine(start, start_time)
        if length <= timedelta(0):
            raise serializers.ValidationError("The end time must be after the start time.")
        if length < timedelta(minutes=SHORT_LEAVE_MIN_MINUTES):
            raise serializers.ValidationError(
                f"A short leave must be at least {SHORT_LEAVE_MIN_MINUTES} minutes.")
        old = self.instance
        moved = (old is None or old.leave_type != LeaveRequest.LeaveType.SHORT
                 or (old.start_date, old.start_time) != (start, start_time))
        if moved and timezone.make_aware(datetime.combine(start, start_time)) <= timezone.now():
            raise serializers.ValidationError("Apply for a short leave before it starts.")
        employee_id = self.instance.employee_id if self.instance else self.context["request"].user.id
        used = short_leaves_used(employee_id, start, self.instance.id if self.instance else None)
        if used >= SHORT_LEAVES_PER_MONTH:
            raise serializers.ValidationError(
                f"All {SHORT_LEAVES_PER_MONTH} short leaves for {start:%B %Y} are already used.")


class ReviewLeaveRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeaveRequest
        fields = ["status", "review_comment"]
        extra_kwargs = {"status": {"required": True}}

    def validate_status(self, value):
        if value not in (LeaveRequest.Status.APPROVED, LeaveRequest.Status.REJECTED):
            raise serializers.ValidationError("status must be APPROVED or REJECTED")
        return value
