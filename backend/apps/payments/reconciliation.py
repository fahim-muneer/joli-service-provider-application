from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from rest_framework.exceptions import ValidationError

from apps.commissions.models import ProviderEarning
from apps.invoices.models import Invoice
from apps.payments.models import Payment, Refund


REFUNDABLE_PAYMENT_STATUSES = (
    Payment.Status.CAPTURED,
    Payment.Status.PARTIALLY_REFUNDED,
    Payment.Status.REFUNDED,
)

@transaction.atomic
def reconcile_payment_refund_status(*, payment_id):
    """
    Derive a captured payment's status from its successful refunds.
    """

    payment = (
        Payment.objects
        .select_for_update()
        .get(pk=payment_id)
    )

    if payment.status not in REFUNDABLE_PAYMENT_STATUSES:
        return payment

    refunded_total = (
        Refund.objects
        .filter(
            payment_id=payment.pk,
            status=Refund.Status.SUCCEEDED,
        )
        .aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )

    if refunded_total > payment.amount:
        raise ValidationError(
            "Successful refunds exceed the payment amount."
        )

    if refunded_total == Decimal("0.00"):
        new_status = Payment.Status.CAPTURED
    elif refunded_total == payment.amount:
        new_status = Payment.Status.REFUNDED
    else:
        new_status = Payment.Status.PARTIALLY_REFUNDED

    if payment.status != new_status:
        payment.status = new_status
        payment.save(update_fields=["status", "updated_at"])

    return payment


@transaction.atomic
def reconcile_invoice_payment(*, invoice_id):
    """
    Recalculate invoice payment progress from captured transactions
    and successful refunds, then synchronize provider earning status.
    """

    invoice = (
        Invoice.objects
        .select_for_update()
        .get(pk=invoice_id)
    )

    if invoice.status != Invoice.Status.ISSUED:
        return invoice

    captured_total = (
        Payment.objects
        .filter(
            booking_id=invoice.booking_id,
            status__in=REFUNDABLE_PAYMENT_STATUSES,
        )
        .aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )

    refunded_total = (
        Refund.objects
        .filter(
            payment__booking_id=invoice.booking_id,
            status=Refund.Status.SUCCEEDED,
        )
        .aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )

    net_received = max(
        captured_total - refunded_total,
        Decimal("0.00"),
    )

    if net_received >= invoice.total_amount:
        payment_status = Invoice.PaymentStatus.PAID
        paid_at = invoice.paid_at or timezone.now()

    elif net_received > Decimal("0.00"):
        payment_status = Invoice.PaymentStatus.PARTIALLY_PAID
        paid_at = None

    else:
        payment_status = Invoice.PaymentStatus.UNPAID
        paid_at = None

    if (
        invoice.payment_status != payment_status
        or invoice.paid_at != paid_at
    ):
        invoice.payment_status = payment_status
        invoice.paid_at = paid_at
        invoice.save(
            update_fields=[
                "payment_status",
                "paid_at",
                "updated_at",
            ]
        )

    # Synchronize the provider's earning with the invoice payment status.
    earning = (
        ProviderEarning.objects
        .select_for_update()
        .filter(invoice_id=invoice.pk)
        .first()
    )

    if earning:
        if (
            payment_status == Invoice.PaymentStatus.PAID
            and earning.status == ProviderEarning.Status.PENDING
        ):
            earning.status = ProviderEarning.Status.AVAILABLE
            earning.available_at = timezone.now()
            earning.save(
                update_fields=[
                    "status",
                    "available_at",
                    "updated_at",
                ]
            )

        elif (
            payment_status != Invoice.PaymentStatus.PAID
            and earning.status == ProviderEarning.Status.AVAILABLE
            and earning.paid_amount == Decimal("0.00")
        ):
            earning.status = ProviderEarning.Status.PENDING
            earning.available_at = None
            earning.save(
                update_fields=[
                    "status",
                    "available_at",
                    "updated_at",
                ]
            )

    return invoice