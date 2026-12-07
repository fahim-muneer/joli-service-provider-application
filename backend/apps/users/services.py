from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

User = get_user_model()


def _get_locked_customer(customer_id):
    customer = (
        User.objects.select_for_update()
        .filter(pk=customer_id, role=User.Role.CUSTOMER)
        .first()
    )
    if customer is None:
        raise NotFound("Customer not found.")
    return customer


@transaction.atomic
def suspend_customer(*, customer_id, admin, reason):
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": "A suspension reason is required."})

    customer = _get_locked_customer(customer_id)

    if customer.suspended_at is not None:
        raise ValidationError({"detail": "This customer is already suspended."})

    if not customer.is_active:
        raise ValidationError({
            "detail": "This customer account is inactive and cannot be suspended again."
        })

    customer.is_active = False
    customer.suspended_at = timezone.now()
    customer.suspension_reason = reason
    customer.save(update_fields=[
        "is_active",
        "suspended_at",
        "suspension_reason",
        "updated_at",
    ])
    return customer


@transaction.atomic
def reinstate_customer(*, customer_id, admin, note=""):
    customer = _get_locked_customer(customer_id)

    if customer.suspended_at is None:
        raise ValidationError({
            "detail": "This customer is not suspended."
        })

    customer.is_active = True
    customer.suspended_at = None
    customer.suspension_reason = ""
    customer.save(update_fields=[
        "is_active",
        "suspended_at",
        "suspension_reason",
        "updated_at",
    ])
    return customer
