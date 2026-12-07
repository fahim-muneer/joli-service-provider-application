
from decimal import Decimal
from unittest.mock import patch
from datetime import timedelta
from django.urls import reverse
from django.utils import timezone

from rest_framework import status
from rest_framework.exceptions import ValidationError

from apps.bookings.models import Booking
from apps.bookings.tests import BookingTestCase, make_user
from apps.invoices.models import Invoice
from apps.payments.gateway import RazorpayGatewayError
from apps.payments.models import (
    BookingPaymentPlan,
    Payment,
    PaymentAttempt,
    PaymentPolicy,
    Refund,
    WebhookEvent,
)
from apps.payments.services import (
    create_razorpay_order,
    create_invoice_balance_payment,
    verify_razorpay_payment,
    mark_refund_succeeded,
)
from apps.bookings.models import BookingCompletionReport
from apps.bookings.services import create_invoice_and_provider_earning
from apps.commissions.models import (
    CommissionRule,
    ProviderEarning,
    ProviderBalanceTransaction,
)


def create_cash_invoice_payment(test_case, booking, *, total=Decimal("500.00"), service=None, tax=Decimal("0.00")):
    """Create an issued invoice and its pending cash balance payment."""
    service_amount = Decimal(service) if service is not None else Decimal(total) - Decimal(tax)
    tax_amount = Decimal(tax)
    invoice_total = service_amount + tax_amount

    invoice = Invoice.objects.create(
        booking=booking,
        customer=booking.customer,
        provider=test_case.anita,
        invoice_number=f"TEST-CASH-{booking.pk}",
        customer_name=booking.customer.full_name,
        customer_phone=booking.customer.phone,
        customer_email="customer@example.com",
        provider_name="Anita",
        provider_business_name="Anita Services",
        service_subtotal=service_amount,
        discount_amount=Decimal("0.00"),
        approved_service_amount=service_amount,
        tax_amount=tax_amount,
        total_amount=invoice_total,
        currency="INR",
        status=Invoice.Status.ISSUED,
        issued_at=timezone.now(),
    )

    payment, created = create_invoice_balance_payment(
        invoice_id=invoice.pk,
        customer=booking.customer,
        method=Payment.Method.CASH,
    )
    if not created:
        raise AssertionError("Expected a new cash balance payment.")
    return payment

class PaymentPlanCreationTests(BookingTestCase):

    def test_post_service_plan_has_no_advance(self):
        response = self.book(payment_mode="cash")

        self.assertEqual(response.status_code, 201, response.data)

        plan = BookingPaymentPlan.objects.get(
            booking_id=response.data["id"]
        )

        self.assertEqual(plan.mode, PaymentPolicy.Mode.POST_SERVICE)
        self.assertEqual(plan.estimated_amount, Decimal("500.00"))
        self.assertEqual(plan.required_advance, Decimal("0.00"))
        self.assertEqual(plan.estimated_balance, Decimal("500.00"))

    def test_advance_plan_calculates_advance_and_balance(self):
        PaymentPolicy.objects.filter(is_global=True).update(
            mode=PaymentPolicy.Mode.ADVANCE,
            advance_percentage=20,
        )

        response = self.book(payment_mode="online")


        self.assertEqual(response.status_code, 201, response.data)

        plan = BookingPaymentPlan.objects.get(
            booking_id=response.data["id"]
        )

        self.assertEqual(plan.mode, PaymentPolicy.Mode.ADVANCE)
        self.assertEqual(plan.estimated_amount, Decimal("500.00"))
        self.assertEqual(plan.required_advance, Decimal("100.00"))
        self.assertEqual(plan.estimated_balance, Decimal("400.00"))

        payment = Payment.objects.get(booking_id=response.data["id"])

        self.assertEqual(
            (payment.purpose, payment.method, payment.status, payment.amount),
            (
                Payment.Purpose.ADVANCE,
                Payment.Method.RAZORPAY,
                Payment.Status.PENDING,
                Decimal("100.00"),
            ),
        )

        # Providers are not asked until the advance is captured.
        self.assertEqual(
            Booking.objects.get(pk=response.data["id"]).requests.count(),
            0,
        )

    def test_invalid_payment_mode_is_rejected(self):
        response = self.book(payment_mode="bitcoin")

        self.assertEqual(response.status_code, 400)


class AdvanceWebhookTests(BookingTestCase):
    """The capture webhook is what releases an advance-paid booking."""

    def setUp(self):
        super().setUp()

        PaymentPolicy.objects.filter(is_global=True).update(
            mode=PaymentPolicy.Mode.ADVANCE,
            advance_percentage=20,
        )

    def webhook(self, event_id, event_type, *, amount=10000):
        from apps.payments.services import process_razorpay_webhook

        return process_razorpay_webhook(
            event_id=event_id,
            event_type=event_type,
            payload={
                "event": event_type,
                "payload": {
                    "payment": {
                        "entity": {
                            "id": "pay_1",
                            "order_id": "order_1",
                            "amount": amount,
                            "currency": "INR",
                        }
                    }
                },
            },
        )

    def create_order_for_advance(self):
        booking_id = self.book(payment_mode="online").data["id"]
        payment = Payment.objects.get(booking_id=booking_id)

        with patch("apps.payments.services.create_order") as create:
            create.return_value = {
                "id": "order_1",
                "amount": 10000,
                "currency": "INR",
            }
            create_razorpay_order(payment=payment)

        return booking_id, payment

    def test_capture_marks_payment_and_dispatches_the_booking(self):
        booking_id, payment = self.create_order_for_advance()

        self.assertEqual(self.webhook("evt_1", "payment.captured"), "processed")

        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.CAPTURED)
        self.assertEqual(
            Booking.objects.get(pk=booking_id).requests.count(),
            2,
        )

        # Razorpay re-delivering the same event does nothing.
        self.assertEqual(self.webhook("evt_1", "payment.captured"), "duplicate")
        self.assertEqual(
            Booking.objects.get(pk=booking_id).requests.count(),
            2,
        )

    def test_failed_payment_keeps_the_order_for_a_retry(self):
        booking_id, payment = self.create_order_for_advance()

        self.webhook("evt_fail", "payment.failed")

        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.gateway_order_id, "order_1")

        # The retry on the same order is captured normally.
        self.assertEqual(self.webhook("evt_ok", "payment.captured"), "processed")

        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.CAPTURED)

    def test_unknown_order_is_acknowledged_not_retried(self):
        self.assertEqual(
            self.webhook("evt_x", "payment.captured"),
            "ignored",
        )

        self.assertTrue(WebhookEvent.objects.get(event_id="evt_x").processed)

    def test_amount_mismatch_is_rejected_and_the_error_is_kept(self):
        self.create_order_for_advance()

        with self.assertRaises(ValidationError):
            self.webhook("evt_bad", "payment.captured", amount=999)

        event = WebhookEvent.objects.get(event_id="evt_bad")
        self.assertFalse(event.processed)
        self.assertIn("amount", event.processing_error)
