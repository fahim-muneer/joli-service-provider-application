
from django.contrib.auth import get_user_model
from django.db import transaction

from .models import Notification


def create_notification(
    *,
    user,
    notification_type,
    title,
    body,
    booking=None,
):
    """
    Create an in-app notification for a single user.
    """

    return Notification.objects.create(
        user=user,
        booking=booking,
        type=notification_type,
        title=title,
        body=body,
    )


def notify_admins(
    *,
    notification_type,
    title,
    body,
    booking=None,
):
    """
    Notify all active admin users after the current transaction commits.

    The admin list is resolved when the callback runs, so inactive
    accounts are excluded even if their status changes before commit.
    """

    User = get_user_model()

    def create_admin_notifications():
        admin_ids = User.objects.filter(
            role=User.Role.ADMIN,
            is_active=True,
        ).values_list("pk", flat=True)

        notifications = [
            Notification(
                user_id=admin_id,
                booking=booking,
                type=notification_type,
                title=title,
                body=body,
            )
            for admin_id in admin_ids
        ]

        if notifications:
            Notification.objects.bulk_create(notifications)

    transaction.on_commit(create_admin_notifications)
