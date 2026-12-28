import logging
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import IntegrityError, transaction
from django.db.models import Max, Sum
from django.utils import timezone

from rest_framework.exceptions import NotFound, ValidationError

from apps.bookings.models import Booking
from apps.commissions.models import ProviderEarning
from apps.invoices.models import Invoice
from apps.notifications.models import Notification
from apps.notifications.services import notify_admins
from apps.payments.reconciliation import (
    reconcile_invoice_payment,
    reconcile_payment_refund_status,
)

from .gateway import (
    create_order,
    create_refund,
    fetch_refund,
    fetch_payment,
    verify_payment_signature,
    RazorpayGatewayError,
)

from .models import (
    BookingPaymentPlan,
    Payment,
    PaymentAttempt,
    PaymentPolicy,
    Refund,
    WebhookEvent,
)

logger = logging.getLogger(__name__)

# A payment left PROCESSING longer than this had its order creation interrupted.
PROCESSING_TIMEOUT = timedelta(minutes=2)
PAYMENT_MODES = ("cash", "online")


def get_payment_policy(*, service):
    """Return the active service policy, falling back to the global policy."""

    policy = PaymentPolicy.objects.filter(
        service=service,
        is_active=True,
    ).first()

    if policy:
        return policy

    policy = PaymentPolicy.objects.filter(
        is_global=True,
        is_active=True,
    ).first()

    if not policy:
        raise ValidationError({
            "payment": (
                "Payment policy is not configured. "
                "Please contact support."
            )
        })

    return policy


def create_booking_payment_plan(*, booking, payment_mode):
    """Create a payment-plan snapshot and its initial payment transaction."""

    if payment_mode not in PAYMENT_MODES:
        raise ValidationError({
            "payment_mode": "Choose either cash or online."
        })

    policy = get_payment_policy(service=booking.service)

    if payment_mode == "cash" and not policy.allow_cash:
        raise ValidationError({
            "payment_mode": (
                "Cash payment is not available for this service."
            )
        })

    total = Decimal(booking.estimated_total).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )

    # Cash is always payable after service, regardless of the
    # configured online payment policy.
    if payment_mode == "cash":
        mode = PaymentPolicy.Mode.POST_SERVICE
        percentage = Decimal("0.00")
        advance = Decimal("0.00")

    elif policy.mode == PaymentPolicy.Mode.POST_SERVICE:
        mode = PaymentPolicy.Mode.POST_SERVICE
        percentage = Decimal("0.00")
        advance = Decimal("0.00")

    elif policy.mode == PaymentPolicy.Mode.ADVANCE:
        mode = PaymentPolicy.Mode.ADVANCE
        percentage = Decimal(policy.advance_percentage)

        advance = (
            total * percentage / Decimal("100")
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )

    elif policy.mode == PaymentPolicy.Mode.FULL_UPFRONT:
        mode = PaymentPolicy.Mode.FULL_UPFRONT
        percentage = Decimal("100.00")
        advance = total

    else:
        raise ValidationError({
            "payment": "The configured payment policy is invalid."
        })

    balance = total - advance

    plan = BookingPaymentPlan.objects.create(
        booking=booking,
        policy=policy,
        mode=mode,
        advance_percentage=percentage,
        estimated_amount=total,
        required_advance=advance,
        estimated_balance=balance,
        currency=booking.currency,
        cash_allowed=policy.allow_cash,
    )

    # Cash and post-service bookings do not need an initial transaction.
    if advance <= Decimal("0.00"):
        return plan

    purpose = (
        Payment.Purpose.FULL
        if mode == PaymentPolicy.Mode.FULL_UPFRONT
        else Payment.Purpose.ADVANCE
    )

    Payment.objects.create(
        booking=booking,
        plan=plan,
        purpose=purpose,
        method=Payment.Method.RAZORPAY,
        amount=advance,
        currency=booking.currency,
        status=Payment.Status.PENDING,
    )

    return plan

@transaction.atomic
def create_invoice_balance_payment(
    *,
    invoice_id,
    customer,
    method,
):
    """
    Create or reuse a payment for the outstanding invoice balance.

    The amount is calculated exclusively from the issued invoice
    and recorded payments. Client-supplied amounts are never used.
    """

    invoice = (
        Invoice.objects
        .select_for_update()
        .select_related("booking", "customer")
        .filter(
            pk=invoice_id,
            customer=customer,
        )
        .first()
    )

    # Do not reveal whether another customer's invoice exists.
    if invoice is None:
        raise NotFound({
            "invoice": "Invoice not found."
        })

    if invoice.status != Invoice.Status.ISSUED:
        raise ValidationError({
            "invoice": "Only issued invoices can be paid."
        })

    if method not in Payment.Method.values:
        raise ValidationError({
            "method": "Select a valid payment method."
        })

    plan = (
        BookingPaymentPlan.objects
        .filter(booking_id=invoice.booking_id)
        .first()
    )

    if plan is None:
        raise ValidationError({
            "payment": (
                "No payment plan exists for this booking. "
                "Please contact support."
            )
        })

    if method == Payment.Method.CASH and not plan.cash_allowed:
        raise ValidationError({
            "method": "Cash payment is not available for this booking."
        })

    if plan.currency != invoice.currency:
        raise ValidationError({
            "currency": "The payment plan and invoice currencies differ."
        })

    captured_statuses = (
        Payment.Status.CAPTURED,
        Payment.Status.PARTIALLY_REFUNDED,
        Payment.Status.REFUNDED,
    )

    captured_total = (
        Payment.objects
        .filter(
            booking_id=invoice.booking_id,
            status__in=captured_statuses,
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

    outstanding = max(
        invoice.total_amount - net_received,
        Decimal("0.00"),
    ).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )

    if outstanding <= Decimal("0.00"):
        raise ValidationError({
            "invoice": "This invoice has no outstanding balance."
        })

    open_statuses = (
        Payment.Status.PENDING,
        Payment.Status.PROCESSING,
        Payment.Status.AUTHORIZED,
    )

    # An advance/full payment that is already paid but not yet captured is
    # still counted as outstanding above. Asking for it again would charge
    # the customer twice, so wait until it is captured or fails.
    if (
        Payment.objects
        .filter(
            booking_id=invoice.booking_id,
            purpose__in=(Payment.Purpose.ADVANCE, Payment.Purpose.FULL),
            status__in=(
                Payment.Status.PROCESSING,
                Payment.Status.AUTHORIZED,
            ),
        )
        .exists()
    ):
        raise ValidationError({
            "payment": (
                "An earlier payment is still being confirmed. "
                "Please try again in a few minutes."
            )
        })

    existing_payments = list(
        Payment.objects
        .filter(
            booking_id=invoice.booking_id,
            purpose=Payment.Purpose.BALANCE,
            status__in=open_statuses,
        )
        .order_by("-created_at", "-id")[:2]
    )

    if len(existing_payments) > 1:
        raise ValidationError({
            "payment": (
                "Multiple pending balance payments exist. "
                "Please contact support before making another payment."
            )
        })

    if existing_payments:
        existing = existing_payments[0]

        if existing.amount != outstanding:
            raise ValidationError({
                "payment": (
                    "An existing balance payment has a different amount. "
                    "Please contact support before retrying."
                )
            })

        if existing.method != method:
            raise ValidationError({
                "payment": (
                    "A balance payment using another payment method "
                    "is already pending."
                )
            })

        return existing, False

    payment = Payment.objects.create(
        booking_id=invoice.booking_id,
        plan=plan,
        purpose=Payment.Purpose.BALANCE,
        method=method,
        amount=outstanding,
        currency=invoice.currency,
        status=Payment.Status.PENDING,
        created_by=customer,
        metadata={
            "invoice_id": invoice.pk,
            "payment_stage": "remaining_balance",
        },
    )

    return payment, True


def create_razorpay_order(*, payment):
    """
    Create or reuse a Razorpay order for a customer's pending payment.

    The amount is always read from the database, never from frontend input.
    """

    with transaction.atomic():
        payment = (
            Payment.objects
            .select_for_update()
            .select_related("booking")
            .get(pk=payment.pk)
        )

        if payment.method != Payment.Method.RAZORPAY:
            raise ValidationError({
                "payment": "This payment is not an online payment."
            })

        if (
            payment.status == Payment.Status.PENDING
            and payment.gateway_order_id
        ):
            return {
                "id": payment.gateway_order_id,
                "amount": int(Decimal(payment.amount) * 100),
                "currency": payment.currency,
            }

        stale_processing = (
            payment.status == Payment.Status.PROCESSING
            and not payment.gateway_order_id
            and timezone.now() - payment.updated_at > PROCESSING_TIMEOUT
        )

        if payment.status == Payment.Status.PROCESSING and not stale_processing:
            raise ValidationError({
                "payment": (
                    "Payment order creation is already in progress."
                )
            })

        if stale_processing:
            payment.status = Payment.Status.PENDING

        if payment.status != Payment.Status.PENDING:
            raise ValidationError({
                "payment": "This payment cannot be processed."
            })

        if payment.currency != "INR":
            raise ValidationError({
                "currency": "Only INR payments are currently supported."
            })

        amount_paise = int(
            Decimal(payment.amount) * Decimal("100")
        )

        if amount_paise <= 0:
            raise ValidationError({
                "amount": "Payment amount must be greater than zero."
            })

        previous_attempt = PaymentAttempt.objects.filter(
            payment=payment
        ).aggregate(last_number=Max("attempt_number"))

        attempt_number = (
            previous_attempt["last_number"] or 0
        ) + 1

        attempt = PaymentAttempt.objects.create(
            payment=payment,
            attempt_number=attempt_number,
            status=PaymentAttempt.Status.CREATED,
        )

        payment.status = Payment.Status.PROCESSING
        payment.failure_reason = ""

        payment.save(
            update_fields=[
                "status",
                "failure_reason",
                "updated_at",
            ]
        )

    # Make the external gateway request outside the database transaction.
    try:
        order = create_order(
            amount_paise=amount_paise,
            currency=payment.currency,
            receipt=f"joli-payment-{payment.pk}",
            notes={
                "payment_id": str(payment.pk),
                "booking_id": str(payment.booking_id),
            },
        )

    except Exception as exc:
        with transaction.atomic():
            locked_payment = (
                Payment.objects
                .select_for_update()
                .get(pk=payment.pk)
            )

            locked_attempt = (
                PaymentAttempt.objects
                .select_for_update()
                .get(pk=attempt.pk)
            )

            locked_attempt.status = PaymentAttempt.Status.FAILED
            locked_attempt.failure_reason = (
                "Razorpay order creation failed."
            )

            locked_attempt.save(
                update_fields=[
                    "status",
                    "failure_reason",
                    "updated_at",
                ]
            )

            locked_payment.status = Payment.Status.PENDING
            locked_payment.failure_reason = (
                "Unable to create the online payment order."
            )

            locked_payment.save(
                update_fields=[
                    "status",
                    "failure_reason",
                    "updated_at",
                ]
            )

        if isinstance(exc, RazorpayGatewayError):
            raise ValidationError({
                "payment": str(exc)
            }) from exc

        raise ValidationError({
            "payment": "Unable to create the online payment order."
        }) from exc

    with transaction.atomic():
        locked_payment = (
            Payment.objects
            .select_for_update()
            .get(pk=payment.pk)
        )

        locked_attempt = (
            PaymentAttempt.objects
            .select_for_update()
            .get(pk=attempt.pk)
        )

        locked_attempt.gateway_order_id = order["id"]
        locked_attempt.gateway_response = order

        locked_attempt.save(
            update_fields=[
                "gateway_order_id",
                "gateway_response",
                "updated_at",
            ]
        )

        locked_payment.gateway_order_id = order["id"]
        locked_payment.status = Payment.Status.PENDING

        locked_payment.save(
            update_fields=[
                "gateway_order_id",
                "status",
                "updated_at",
            ]
        )

    return {
        "id": order["id"],
        "amount": amount_paise,
        "currency": payment.currency,
    }


def verify_razorpay_payment(
    *,
    payment,
    razorpay_order_id,
    razorpay_payment_id,
    razorpay_signature,
):
    """
    Verify Checkout and confirm capture against Razorpay's API.

    A valid Checkout signature alone does not prove that payment
    was captured. Only Razorpay's fetched captured status does.
    """

    # Validate the local payment before making gateway requests.
    locked_payment = Payment.objects.get(pk=payment.pk)

    if locked_payment.method != Payment.Method.RAZORPAY:
        raise ValidationError({
            "payment": "This is not a Razorpay payment."
        })

    if locked_payment.gateway_order_id != razorpay_order_id:
        raise ValidationError({
            "order_id": "The Razorpay order does not match."
        })

    if locked_payment.gateway_payment_id and (
        locked_payment.gateway_payment_id != razorpay_payment_id
    ):
        raise ValidationError({
            "payment_id": "A different gateway payment is already linked."
        })

    if locked_payment.status not in (
        Payment.Status.PENDING,
        Payment.Status.PROCESSING,
        Payment.Status.AUTHORIZED,
        Payment.Status.CAPTURED,
        Payment.Status.PARTIALLY_REFUNDED,
        Payment.Status.REFUNDED,
    ):
        raise ValidationError({
            "payment": "This payment cannot be verified."
        })

    attempt_exists = PaymentAttempt.objects.filter(
        gateway_order_id=locked_payment.gateway_order_id
    ).exists()

    if not attempt_exists:
        raise ValidationError({
            "payment": "Payment attempt could not be found."
        })

    # Verify Checkout signature.
    try:
        verify_payment_signature(
            order_id=locked_payment.gateway_order_id,
            payment_id=razorpay_payment_id,
            signature=razorpay_signature,
        )
    except RazorpayGatewayError as exc:
        raise ValidationError({
            "signature": str(exc)
        }) from exc

    # Ask Razorpay for the actual payment status.
    try:
        gateway_payment = fetch_payment(razorpay_payment_id)
    except RazorpayGatewayError as exc:
        raise ValidationError({
            "payment": str(exc)
        }) from exc

    expected_amount_paise = int(
        (locked_payment.amount * Decimal("100")).quantize(
            Decimal("1")
        )
    )

    # Validate the gateway response before trusting its status.
    if gateway_payment.get("id") != razorpay_payment_id:
        raise ValidationError({
            "payment_id": "Razorpay returned a different payment ID."
        })

    if gateway_payment.get("order_id") != locked_payment.gateway_order_id:
        raise ValidationError({
            "order_id": "Razorpay payment belongs to a different order."
        })

    if gateway_payment.get("amount") != expected_amount_paise:
        raise ValidationError({
            "amount": "Razorpay payment amount does not match."
        })

    if gateway_payment.get("currency") != locked_payment.currency:
        raise ValidationError({
            "currency": "Razorpay payment currency does not match."
        })

    gateway_status = gateway_payment.get("status")

    if gateway_status not in ("authorized", "captured"):
        raise ValidationError({
            "payment": (
                "Razorpay has not confirmed a successful payment. "
                f"Current gateway status: {gateway_status or 'unknown'}."
            )
        })

    # Persist the verified result. A concurrent webhook may already
    # have captured or refunded this payment, so never downgrade it.
    with transaction.atomic():
        current_payment = (
            Payment.objects
            .select_for_update()
            .get(pk=payment.pk)
        )

        if (
            current_payment.gateway_payment_id
            and current_payment.gateway_payment_id != razorpay_payment_id
        ):
            raise ValidationError({
                "payment_id": "A different gateway payment is already linked."
            })

        attempt = (
            PaymentAttempt.objects
            .select_for_update()
            .filter(
                gateway_order_id=current_payment.gateway_order_id
            )
            .first()
        )

        if not attempt:
            raise ValidationError({
                "payment": "Payment attempt could not be found."
            })

        was_not_previously_captured = current_payment.status not in (
            Payment.Status.CAPTURED,
            Payment.Status.PARTIALLY_REFUNDED,
            Payment.Status.REFUNDED,
        )

        current_payment.gateway_payment_id = razorpay_payment_id
        attempt.gateway_payment_id = razorpay_payment_id

        if gateway_status == "captured":
            if current_payment.status not in (
                Payment.Status.PARTIALLY_REFUNDED,
                Payment.Status.REFUNDED,
            ):
                current_payment.status = Payment.Status.CAPTURED
                current_payment.captured_at = (
                    current_payment.captured_at or timezone.now()
                )
                current_payment.failure_reason = ""

            attempt.status = PaymentAttempt.Status.CAPTURED

        elif current_payment.status not in (
            Payment.Status.CAPTURED,
            Payment.Status.PARTIALLY_REFUNDED,
            Payment.Status.REFUNDED,
        ):
            current_payment.status = Payment.Status.AUTHORIZED
            attempt.status = PaymentAttempt.Status.AUTHORIZED

        current_payment.save()
        attempt.save(
            update_fields=[
                "gateway_payment_id",
                "status",
                "updated_at",
            ]
        )

        if (
            gateway_status == "captured"
            and was_not_previously_captured
            and current_payment.status == Payment.Status.CAPTURED
        ):
            notify_admins(
                notification_type=Notification.Type.ADMIN_PAYMENT_RECEIVED,
                title="Payment received",
                body=(
                    f"Payment of {current_payment.currency} "
                    f"{current_payment.amount} received for booking "
                    f"{current_payment.booking.reference} "
                    f"via Razorpay."
                ),
                booking=current_payment.booking,
            )

    current_payment.refresh_from_db()

    # Reuse the existing accounting and booking reconciliation.
    if gateway_status == "captured":
        reconcile_payment_refund_status(
            payment_id=current_payment.pk
        )

        invoice_id = (
            Invoice.objects
            .filter(booking_id=current_payment.booking_id)
            .values_list("pk", flat=True)
            .first()
        )

        if invoice_id:
            reconcile_invoice_payment(invoice_id=invoice_id)

        if current_payment.status == Payment.Status.CAPTURED:
            _dispatch_booking_after_payment(current_payment)

        current_payment.refresh_from_db()

    return current_payment


def _dispatch_booking_after_payment(payment):
    """
    Offer the booking to providers once its advance/full payment is captured.

    Runs in a savepoint so a dispatch problem can never roll back the
    payment capture itself. dispatch_booking_to_providers() is idempotent.
    """

    if payment.purpose not in (
        Payment.Purpose.ADVANCE,
        Payment.Purpose.FULL,
    ):
        return

    # Imported here: apps.bookings.services imports this module.
    from apps.bookings.services import dispatch_booking_to_providers

    try:
        with transaction.atomic():
            dispatch_booking_to_providers(
                booking_id=payment.booking_id,
            )
    except Exception:
        logger.exception(
            "Could not dispatch booking %s after payment %s.",
            payment.booking_id,
            payment.pk,
        )


def process_razorpay_webhook(*, event_id, event_type, payload):
    """
    Process a verified Razorpay webhook idempotently.

    The event row is saved in its own transaction first, so a failure
    while applying it never erases the audit trail. A failed event keeps
    its error message and is retried when Razorpay re-delivers it.

    Events for orders Joli does not know are acknowledged and ignored,
    so Razorpay does not retry them for a day.
    """

    with transaction.atomic():
        event, created = (
            WebhookEvent.objects
            .select_for_update()
            .get_or_create(
                event_id=event_id,
                defaults={
                    "event_type": event_type,
                    "payload": payload,
                    "signature_verified": True,
                },
            )
        )

        if not created and event.processed:
            return "duplicate"

    try:
        with transaction.atomic():
            result = _apply_webhook_event(event_id=event.event_id)
    except ValidationError as exc:
        WebhookEvent.objects.filter(pk=event.pk).update(
            processing_error=str(exc.detail)[:2000],
        )
        raise

    return result


@transaction.atomic
def _apply_webhook_event(*, event_id):
    event = (
        WebhookEvent.objects
        .select_for_update()
        .get(event_id=event_id)
    )

    if event.processed:
        return "duplicate"

    stored_payload = event.payload
    stored_event_type = event.event_type
    result = "processed"

    payment_entity = (
        stored_payload
        .get("payload", {})
        .get("payment", {})
        .get("entity", {})
    )

    refund_entity = (
        stored_payload
        .get("payload", {})
        .get("refund", {})
        .get("entity", {})
    )

    if stored_event_type in {
        "refund.created",
        "refund.processed",
        "refund.failed",
    }:
        gateway_refund_id = refund_entity.get("id")
        gateway_payment_id = refund_entity.get("payment_id")
        gateway_amount = refund_entity.get("amount")
        gateway_currency = refund_entity.get("currency")
        gateway_status = refund_entity.get("status")

        expected_status = {
            "refund.created": "pending",
            "refund.processed": "processed",
            "refund.failed": "failed",
        }[stored_event_type]

        if (
            not gateway_refund_id
            or not gateway_payment_id
            or gateway_amount is None
            or not gateway_currency
            or gateway_status != expected_status
        ):
            raise ValidationError(
                "Razorpay refund webhook has missing or inconsistent data."
            )

        refund_notes = refund_entity.get("notes") or {}
        if not isinstance(refund_notes, dict):
            refund_notes = {}

        joli_refund_id = refund_notes.get("joli_refund_id")

        refund_query = Refund.objects.select_related("payment")

        refund = None

        if joli_refund_id:
            refund = (
                refund_query
                .filter(pk=joli_refund_id)
                .first()
            )

        if refund is None:
            refund = (
                refund_query
                .filter(gateway_refund_id=gateway_refund_id)
                .first()
            )

        if refund is None:
            logger.warning(
                "Razorpay refund webhook %s: no matching Joli refund.",
                event.event_id,
            )
            result = "ignored"

        else:
            if refund.payment.gateway_payment_id != gateway_payment_id:
                raise ValidationError(
                    "Razorpay refund payment ID does not match Joli."
                )

            expected_amount = int(
                refund.amount * Decimal("100")
            )

            if gateway_amount != expected_amount:
                raise ValidationError(
                    "Razorpay refund amount does not match Joli."
                )

            if gateway_currency != refund.currency:
                raise ValidationError(
                    "Razorpay refund currency does not match Joli."
                )

            if (
                refund.gateway_refund_id
                and refund.gateway_refund_id != gateway_refund_id
            ):
                raise ValidationError(
                    "A different Razorpay refund ID is already linked."
                )

            if refund.status not in (
                Refund.Status.SUCCEEDED,
                Refund.Status.FAILED,
                Refund.Status.CANCELLED,
            ):
                refund.gateway_refund_id = gateway_refund_id
                refund.gateway_response = refund_entity

                if gateway_status == "pending":
                    refund.status = Refund.Status.PROCESSING
                    refund.save(update_fields=[
                        "gateway_refund_id",
                        "gateway_response",
                        "status",
                        "updated_at",
                    ])

                elif gateway_status == "processed":
                    mark_refund_succeeded(
                        refund_id=refund.pk,
                        gateway_refund_id=gateway_refund_id,
                        gateway_response=refund_entity,
                    )

                elif gateway_status == "failed":
                    mark_refund_failed(
                        refund_id=refund.pk,
                        gateway_response=refund_entity,
                    )

    elif stored_event_type in {
        "payment.captured",
        "payment.authorized",
        "payment.failed",
    }:
        order_id = payment_entity.get("order_id")
        gateway_payment_id = payment_entity.get("id")

        if not order_id or not gateway_payment_id:
            raise ValidationError(
                "Webhook is missing the payment or order ID."
            )

        payment = (
            Payment.objects
            .select_for_update()
            .filter(
                gateway_order_id=order_id,
                method=Payment.Method.RAZORPAY,
            )
            .first()
        )

        if not payment:
            # Not one of ours (or an order from before a reset).
            # Acknowledge it so Razorpay stops retrying.
            logger.warning(
                "Razorpay webhook %s: no Joli payment for order %s.",
                event.event_id,
                order_id,
            )
            event.processed = True
            event.processing_error = (
                "No matching Joli payment for this Razorpay order."
            )
            event.processed_at = timezone.now()
            event.save(update_fields=[
                "processed",
                "processing_error",
                "processed_at",
            ])
            return "ignored"

        expected_amount = int(
            Decimal(payment.amount) * Decimal("100")
        )

        if payment_entity.get("amount") != expected_amount:
            raise ValidationError(
                "Razorpay payment amount does not match "
                "the Joli payment."
            )

        if payment_entity.get("currency") != payment.currency:
            raise ValidationError(
                "Razorpay payment currency does not match "
                "the Joli payment."
            )

        if (
            payment.gateway_payment_id
            and payment.gateway_payment_id != gateway_payment_id
            and stored_event_type != "payment.failed"
        ):
            raise ValidationError(
                "A different Razorpay payment is already linked."
            )

        attempt = (
            PaymentAttempt.objects
            .select_for_update()
            .filter(
                payment=payment,
                gateway_order_id=order_id,
            )
            .first()
        )

        if not attempt:
            raise ValidationError(
                "The Razorpay payment attempt could not be found."
            )

        if stored_event_type == "payment.captured":
            was_not_previously_captured = payment.status not in (
                Payment.Status.CAPTURED,
                Payment.Status.PARTIALLY_REFUNDED,
                Payment.Status.REFUNDED,
            )

            attempt.gateway_payment_id = gateway_payment_id
            attempt.status = PaymentAttempt.Status.CAPTURED
            attempt.save(
                update_fields=[
                    "gateway_payment_id",
                    "status",
                    "updated_at",
                ]
            )

            # Do not downgrade an existing refund status.
            if payment.status not in (
                Payment.Status.PARTIALLY_REFUNDED,
                Payment.Status.REFUNDED,
            ):
                payment.gateway_payment_id = gateway_payment_id
                payment.status = Payment.Status.CAPTURED
                payment.captured_at = (
                    payment.captured_at or timezone.now()
                )
                payment.failure_reason = ""

                payment.save(
                    update_fields=[
                        "gateway_payment_id",
                        "status",
                        "captured_at",
                        "failure_reason",
                        "updated_at",
                    ]
                )

            # Protects against status drift if a refund was recorded
            # before this late capture webhook arrived.
            reconcile_payment_refund_status(payment_id=payment.pk)
            payment.refresh_from_db()

            # An advance received before invoice creation is reconciled
            # when the invoice is created.
            invoice_id = (
                Invoice.objects
                .filter(booking_id=payment.booking_id)
                .values_list("pk", flat=True)
                .first()
            )

            if invoice_id:
                reconcile_invoice_payment(invoice_id=invoice_id)

            # Booking waits for its advance: now offer it to providers.
            _dispatch_booking_after_payment(payment)

            if (
                was_not_previously_captured
                and payment.status == Payment.Status.CAPTURED
            ):
                notify_admins(
                    notification_type=(
                        Notification.Type.ADMIN_PAYMENT_RECEIVED
                    ),
                    title="Payment received",
                    body=(
                        f"Payment of {payment.currency} {payment.amount} "
                        f"received for booking {payment.booking.reference} "
                        f"via Razorpay."
                    ),
                    booking=payment.booking,
                )

        elif stored_event_type == "payment.authorized":
            if payment.status in (
                Payment.Status.PENDING,
                Payment.Status.PROCESSING,
                Payment.Status.AUTHORIZED,
            ):
                payment.gateway_payment_id = gateway_payment_id
                payment.status = Payment.Status.AUTHORIZED

                payment.save(
                    update_fields=[
                        "gateway_payment_id",
                        "status",
                        "updated_at",
                    ]
                )

                attempt.gateway_payment_id = gateway_payment_id
                attempt.status = PaymentAttempt.Status.AUTHORIZED

                attempt.save(
                    update_fields=[
                        "gateway_payment_id",
                        "status",
                        "updated_at",
                    ]
                )

        elif stored_event_type == "payment.failed":
            # Razorpay lets the customer retry on the SAME order, so the
            # order id is kept. If a retry succeeds, its payment.captured
            # webhook must still find this payment.
            if payment.status in (
                Payment.Status.PENDING,
                Payment.Status.PROCESSING,
                Payment.Status.AUTHORIZED,
            ):
                attempt.status = PaymentAttempt.Status.FAILED
                attempt.failure_reason = "Razorpay payment failed."

                attempt.save(
                    update_fields=[
                        "status",
                        "failure_reason",
                        "updated_at",
                    ]
                )

                payment.status = Payment.Status.PENDING
                payment.gateway_payment_id = None
                payment.failure_reason = "Razorpay payment failed."

                payment.save(
                    update_fields=[
                        "status",
                        "gateway_payment_id",
                        "failure_reason",
                        "updated_at",
                    ]
                )

    else:
        logger.info(
            "Razorpay webhook %s of type %s is not handled.",
            event.event_id,
            stored_event_type,
        )

    event.signature_verified = True
    event.processed = True
    event.processing_error = ""
    event.processed_at = timezone.now()

    event.save(
        update_fields=[
            "signature_verified",
            "processed",
            "processing_error",
            "processed_at",
        ]
    )

    return result


def confirm_cash_payment(
    *,
    payment_id,
    admin_user,
    receipt_reference="",
):
    """
    Confirm that Joli's admin has physically received a cash payment.

    The operation is atomic and can only capture a pending cash payment.
    """

    with transaction.atomic():
        payment = (
            Payment.objects
            .select_for_update()
            .select_related("booking")
            .get(pk=payment_id)
        )

        if payment.method != Payment.Method.CASH:
            raise ValidationError({
                "payment": (
                    "Only cash payments can be confirmed here."
                )
            })

        if payment.status == Payment.Status.CAPTURED:
            raise ValidationError({
                "payment": (
                    "This cash payment has already been confirmed."
                )
            })

        if payment.status != Payment.Status.PENDING:
            raise ValidationError({
                "payment": (
                    "Only pending cash payments can be confirmed."
                )
            })

        now = timezone.now()

        payment.status = Payment.Status.CAPTURED
        payment.cash_confirmed_by = admin_user
        payment.cash_confirmed_at = now
        payment.cash_receipt_reference = receipt_reference.strip()
        payment.captured_at = now

        payment.save(
            update_fields=[
                "status",
                "cash_confirmed_by",
                "cash_confirmed_at",
                "cash_receipt_reference",
                "captured_at",
                "updated_at",
            ]
        )

        # Reconcile the invoice if it has already been issued.
        invoice_id = (
            Invoice.objects
            .filter(booking_id=payment.booking_id)
            .values_list("id", flat=True)
            .first()
        )

        if invoice_id:
            reconcile_invoice_payment(
                invoice_id=invoice_id
            )

        notify_admins(
            notification_type=Notification.Type.ADMIN_PAYMENT_RECEIVED,
            title="Cash payment received",
            body=(
                f"Cash payment of {payment.currency} {payment.amount} "
                f"confirmed for booking {payment.booking.reference}."
            ),
            booking=payment.booking,
        )

        return payment


def validate_refund_allocations_for_invoice(
    *,
    booking_id,
    service_amount,
    tax_amount,
):
    """
    Ensure existing refund reservations fit within the final invoice.
    Called before an invoice and provider earning are created.
    """

    reserved = Refund.objects.filter(
        payment__booking_id=booking_id,
        status__in=[
            Refund.Status.REQUESTED,
            Refund.Status.PROCESSING,
            Refund.Status.SUCCEEDED,
        ],
    ).aggregate(
        service_total=Sum("service_amount"),
        tax_total=Sum("tax_amount"),
    )

    reserved_service = (
        reserved["service_total"] or Decimal("0.00")
    )
    reserved_tax = (
        reserved["tax_total"] or Decimal("0.00")
    )

    if reserved_service > service_amount:
        raise ValidationError({
            "service_amount": (
                "Existing refund reservations exceed the "
                "approved invoice service amount."
            )
        })

    if reserved_tax > tax_amount:
        raise ValidationError({
            "tax_amount": (
                "Existing refund reservations exceed the "
                "approved invoice tax amount."
            )
        })


def create_admin_refund_request(
    *,
    payment_id,
    admin_user,
    idempotency_key,
    service_amount,
    tax_amount,
    reason,
):
    """
    Reserve a refund against a captured payment.

    This function does not send money or change provider earnings.
    """

    total_amount = service_amount + tax_amount

    def get_existing_request():
        existing = Refund.objects.filter(
            idempotency_key=idempotency_key
        ).first()

        if not existing:
            return None

        same_request = (
            existing.payment_id == payment_id
            and existing.service_amount == service_amount
            and existing.tax_amount == tax_amount
            and existing.reason == reason
        )

        if not same_request:
            raise ValidationError({
                "idempotency_key": (
                    "This key has already been used for a different refund request."
                )
            })

        return existing

    try:
        with transaction.atomic():
            # Check for a previous request before validating current payment
            # status. A retry must return its original result.
            existing = get_existing_request()
            if existing:
                return existing, False

            initial_payment = (
                Payment.objects
                .only("id", "booking_id")
                .filter(pk=payment_id)
                .first()
            )

            if initial_payment is None:
                raise NotFound("Payment not found.")

            # Serialize all refund requests for this booking.
            booking = Booking.objects.select_for_update().get(
                pk=initial_payment.booking_id
            )

            payment = (
                Payment.objects
                .select_for_update()
                .filter(pk=payment_id, booking_id=booking.pk)
                .first()
            )

            if payment is None:
                raise NotFound("Payment not found.")

            # Check again after acquiring the booking lock.
            existing = get_existing_request()
            if existing:
                return existing, False

            if payment.status not in (
                Payment.Status.CAPTURED,
                Payment.Status.PARTIALLY_REFUNDED,
            ):
                raise ValidationError({
                    "payment": "Only captured payments can be refunded."
                })

            reserving_statuses = [
                Refund.Status.REQUESTED,
                Refund.Status.PROCESSING,
                Refund.Status.SUCCEEDED,
            ]

            payment_refunds = Refund.objects.filter(
                payment=payment,
                status__in=reserving_statuses,
            ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")

            payment_remaining = payment.amount - payment_refunds

            if total_amount > payment_remaining:
                raise ValidationError({
                    "amount": (
                        f"Refund exceeds the remaining refundable payment "
                        f"amount ({payment_remaining})."
                    )
                })

            # Validate the service/tax allocation against the invoice,
            # if one has already been issued.
            invoice = (
                Invoice.objects.select_for_update()
                .filter(booking_id=booking.pk)
                .first()
            )

            if invoice:
                if invoice.status != Invoice.Status.ISSUED:
                    raise ValidationError({
                        "invoice": "Refunds require an issued invoice."
                    })

                booking_refunds = Refund.objects.filter(
                    payment__booking_id=booking.pk,
                    status__in=reserving_statuses,
                ).aggregate(
                    service_total=Sum("service_amount"),
                    tax_total=Sum("tax_amount"),
                )

                reserved_service = (
                    booking_refunds["service_total"] or Decimal("0.00")
                )
                reserved_tax = (
                    booking_refunds["tax_total"] or Decimal("0.00")
                )

                remaining_service = (
                    invoice.approved_service_amount - reserved_service
                )
                remaining_tax = invoice.tax_amount - reserved_tax

                if service_amount > remaining_service:
                    raise ValidationError({
                        "service_amount": (
                            "Service refund exceeds the remaining "
                            f"service amount ({remaining_service})."
                        )
                    })

                if tax_amount > remaining_tax:
                    raise ValidationError({
                        "tax_amount": (
                            "Tax refund exceeds the remaining "
                            f"tax amount ({remaining_tax})."
                        )
                    })

            refund = Refund.objects.create(
                payment=payment,
                idempotency_key=idempotency_key,
                amount=total_amount,
                service_amount=service_amount,
                tax_amount=tax_amount,
                currency=payment.currency,
                reason=reason,
                status=Refund.Status.REQUESTED,
                requested_by=admin_user,
            )

            return refund, True

    except IntegrityError:
        # A concurrent request may have inserted the same unique key.
        existing = get_existing_request()
        if existing:
            return existing, False
        raise


@transaction.atomic
def mark_refund_succeeded(
    *,
    refund_id,
    admin_user=None,
    gateway_refund_id=None,
    gateway_response=None,
):
    """
    Mark a refund successful after external confirmation.

    This function must only be called after:
    - verified Razorpay refund confirmation, or
    - admin confirmation that cash was actually returned.
    """

    refund_reference = (
        Refund.objects
        .filter(pk=refund_id)
        .values("payment__booking_id")
        .first()
    )

    if not refund_reference:
        raise NotFound("Refund not found.")

    booking = (
        Booking.objects
        .select_for_update()
        .get(pk=refund_reference["payment__booking_id"])
    )

    refund = (
        Refund.objects
        .select_for_update()
        .select_related("payment")
        .get(pk=refund_id)
    )

    if refund.status == Refund.Status.SUCCEEDED:
        return refund, False

    if refund.status not in (
        Refund.Status.REQUESTED,
        Refund.Status.PROCESSING,
    ):
        raise ValidationError(
            "Only requested or processing refunds can succeed."
        )

    if gateway_refund_id:
        duplicate = Refund.objects.filter(
            gateway_refund_id=gateway_refund_id,
        ).exclude(pk=refund.pk).exists()

        if duplicate:
            raise ValidationError(
                "This gateway refund ID is already linked to another refund."
            )

    refund.status = Refund.Status.SUCCEEDED
    refund.processed_by = admin_user
    refund.processed_at = timezone.now()

    if gateway_refund_id:
        refund.gateway_refund_id = gateway_refund_id

    if gateway_response is not None:
        refund.gateway_response = gateway_response

    refund.save(
        update_fields=[
            "status",
            "processed_by",
            "processed_at",
            "gateway_refund_id",
            "gateway_response",
            "updated_at",
        ]
    )

    # First synchronize the payment's own refund status.
    # This also works when the invoice does not exist yet.
    reconcile_payment_refund_status(payment_id=refund.payment_id)

    # Synchronize invoice payment accounting before recalculating
    # the provider earning. This keeps invoice/earning lock order
    # consistent with normal payment reconciliation.
    invoice_id = (
        Invoice.objects
        .filter(booking_id=booking.pk)
        .values_list("pk", flat=True)
        .first()
    )

    if invoice_id:
        reconcile_invoice_payment(invoice_id=invoice_id)

    # Recalculate provider entitlement only after the refund is
    # confirmed and invoice payment status is synchronized.
    # Imported locally to avoid a circular import.
    from apps.commissions.services import (
        recalculate_provider_earning_after_refund,
    )

    earning = ProviderEarning.objects.filter(
        booking_id=booking.pk
    ).first()

    if earning:
        recalculate_provider_earning_after_refund(
            earning_id=earning.pk,
            refund=refund,
            admin_user=admin_user,
        )

    return refund, True


def mark_refund_failed(
    *,
    refund_id,
    admin_user=None,
    gateway_response=None,
):
    """
    Release a refund reservation after a confirmed gateway failure.

    Never call this for timeouts or unknown gateway outcomes.
    """
    refund_reference = (
        Refund.objects
        .filter(pk=refund_id)
        .values("payment__booking_id")
        .first()
    )

    if not refund_reference:
        raise NotFound("Refund not found.")

    with transaction.atomic():
        Booking.objects.select_for_update().get(
            pk=refund_reference["payment__booking_id"]
        )

        refund = (
            Refund.objects
            .select_for_update()
            .get(pk=refund_id)
        )

        if refund.status == Refund.Status.FAILED:
            return refund, False

        if refund.status not in (
            Refund.Status.REQUESTED,
            Refund.Status.PROCESSING,
        ):
            raise ValidationError(
                "Only requested or processing refunds can fail."
            )

        refund.status = Refund.Status.FAILED
        refund.processed_by = admin_user
        refund.processed_at = timezone.now()

        if gateway_response is not None:
            refund.gateway_response = gateway_response

        refund.save(update_fields=[
            "status",
            "processed_by",
            "processed_at",
            "gateway_response",
            "updated_at",
        ])

        return refund, True


def mark_refund_cancelled(*, refund_id, admin_user=None):
    """
    Cancel a refund only before it has been submitted externally.
    """
    refund_reference = (
        Refund.objects
        .filter(pk=refund_id)
        .values("payment__booking_id")
        .first()
    )

    if not refund_reference:
        raise NotFound("Refund not found.")

    with transaction.atomic():
        Booking.objects.select_for_update().get(
            pk=refund_reference["payment__booking_id"]
        )

        refund = (
            Refund.objects
            .select_for_update()
            .get(pk=refund_id)
        )

        if refund.status == Refund.Status.CANCELLED:
            return refund, False

        if refund.status != Refund.Status.REQUESTED:
            raise ValidationError(
                "Only a refund that has not entered processing can be cancelled."
            )

        if refund.gateway_refund_id:
            raise ValidationError(
                "A refund submitted to the gateway cannot be cancelled locally."
            )

        refund.status = Refund.Status.CANCELLED
        refund.processed_by = admin_user
        refund.processed_at = timezone.now()

        refund.save(update_fields=[
            "status",
            "processed_by",
            "processed_at",
            "updated_at",
        ])

        return refund, True


def confirm_cash_refund(*, refund_id, admin_user):
    """
    Confirm a cash refund only after the money was physically returned.

    Acquire the booking and refund locks before checking the status so
    concurrent admin requests cannot confirm the same refund twice.
    """
    refund_reference = (
        Refund.objects
        .filter(pk=refund_id)
        .values("payment__booking_id")
        .first()
    )

    if refund_reference is None:
        raise NotFound("Refund not found.")

    with transaction.atomic():
        Booking.objects.select_for_update().get(
            pk=refund_reference["payment__booking_id"]
        )

        refund = (
            Refund.objects
            .select_for_update()
            .select_related("payment")
            .filter(pk=refund_id)
            .first()
        )

        if refund is None:
            raise NotFound("Refund not found.")

        if refund.payment.method != Payment.Method.CASH:
            raise ValidationError(
                "Cash confirmation is only available for cash payments."
            )

        if refund.status == Refund.Status.SUCCEEDED:
            return refund, False

        if refund.status != Refund.Status.REQUESTED:
            raise ValidationError(
                "Only requested cash refunds can be confirmed."
            )

        return mark_refund_succeeded(
            refund_id=refund_id,
            admin_user=admin_user,
            gateway_response={
                "source": "admin_cash_confirmation",
                "confirmed": True,
            },
        )


def process_admin_razorpay_refund(*, refund_id, admin_user):
    """
    Submit or safely retry a Razorpay refund.

    Unknown network outcomes remain PROCESSING. The same stable
    Razorpay idempotency key is used for every submission retry.
    """
    refund_reference = (
        Refund.objects
        .filter(pk=refund_id)
        .values("payment__booking_id")
        .first()
    )

    if not refund_reference:
        raise NotFound("Refund not found.")

    with transaction.atomic():
        Booking.objects.select_for_update().get(
            pk=refund_reference["payment__booking_id"]
        )

        refund = (
            Refund.objects
            .select_for_update()
            .select_related("payment")
            .get(pk=refund_id)
        )

        if refund.status == Refund.Status.SUCCEEDED:
            return refund

        if refund.status in (
            Refund.Status.FAILED,
            Refund.Status.CANCELLED,
        ):
            raise ValidationError(
                "This refund is already in a terminal state."
            )

        payment = refund.payment

        if payment.method != Payment.Method.RAZORPAY:
            raise ValidationError(
                "This refund does not belong to a Razorpay payment."
            )

        if payment.currency != "INR" or refund.currency != "INR":
            raise ValidationError(
                "Razorpay refunds currently support INR only."
            )

        if not payment.gateway_payment_id:
            raise ValidationError(
                "The Razorpay payment ID is not available."
            )

        if refund.status == Refund.Status.REQUESTED:
            refund.status = Refund.Status.PROCESSING
            refund.processed_by = admin_user
            refund.save(update_fields=[
                "status",
                "processed_by",
                "updated_at",
            ])

        gateway_refund_id = refund.gateway_refund_id
        amount_paise = int(refund.amount * Decimal("100"))
        razorpay_idempotency_key = f"joli-refund-{refund.pk}"

    # Never hold database locks during network requests.
    if gateway_refund_id:
        gateway_response = fetch_refund(gateway_refund_id)
    else:
        gateway_response = create_refund(
            gateway_payment_id=payment.gateway_payment_id,
            amount_paise=amount_paise,
            idempotency_key=razorpay_idempotency_key,
            notes={
                "joli_refund_id": str(refund_id),
                "joli_payment_id": str(payment.pk),
            },
        )

    gateway_status = gateway_response.get("status")
    gateway_refund_id = gateway_response.get("id")

    expected_amount_paise = int(refund.amount * Decimal("100"))

    if (
        not gateway_refund_id
        or gateway_response.get("payment_id") != payment.gateway_payment_id
        or gateway_response.get("amount") != expected_amount_paise
        or gateway_response.get("currency") != refund.currency
    ):
        raise RazorpayGatewayError(
            "Razorpay returned refund details that do not match "
            "the Joli refund. The refund remains in processing."
        )

    if gateway_status not in ("pending", "processed", "failed"):
        raise RazorpayGatewayError(
            "Razorpay returned an unrecognized refund status. "
            "The refund remains in processing."
        )

    # Persist the gateway reference before accounting reconciliation.
    with transaction.atomic():
        locked_refund = (
            Refund.objects
            .select_for_update()
            .get(pk=refund_id)
        )

        if (
            locked_refund.gateway_refund_id
            and locked_refund.gateway_refund_id != gateway_refund_id
        ):
            raise ValidationError(
                "The gateway returned a different refund ID."
            )

        locked_refund.gateway_refund_id = gateway_refund_id
        locked_refund.gateway_response = gateway_response
        locked_refund.save(update_fields=[
            "gateway_refund_id",
            "gateway_response",
            "updated_at",
        ])

    if gateway_status == "processed":
        refund, _ = mark_refund_succeeded(
            refund_id=refund_id,
            admin_user=admin_user,
            gateway_refund_id=gateway_refund_id,
            gateway_response=gateway_response,
        )
        return refund

    if gateway_status == "failed":
        refund, _ = mark_refund_failed(
            refund_id=refund_id,
            admin_user=admin_user,
            gateway_response=gateway_response,
        )
        return refund

    # Pending means Razorpay has accepted the request but has not
    # confirmed completion. Keep the reservation in place.
    return Refund.objects.get(pk=refund_id)
