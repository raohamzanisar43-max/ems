"""Who a person's line manager is: their reporting manager or, when none is
set (or that account is inactive), the team leads of their department."""
from django.db.models import F, Q

from .models import User


def managers_of(user):
    """User ids of the line manager(s) of `user`."""
    manager = user.reporting_manager
    if manager and manager.is_active and manager.id != user.id:
        return [manager.id]
    if not user.department_id:
        return []
    return list(
        User.objects.filter(
            role=User.Role.TEAM_LEAD, department_id=user.department_id, is_active=True
        ).exclude(id=user.id).values_list("id", flat=True)
    )


def managed_by(user):
    """The users whose line manager is `user` — the reverse of managers_of."""
    managed = Q(reporting_manager_id=user.id)
    if user.is_team_lead and user.department_id:
        managed |= Q(department_id=user.department_id) & (
            Q(reporting_manager__isnull=True)
            | Q(reporting_manager__is_active=False)
            | Q(reporting_manager_id=F("id"))
        )
    return User.objects.filter(managed).exclude(id=user.id)
