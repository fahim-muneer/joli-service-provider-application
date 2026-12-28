
from decimal import Decimal
from unittest.mock import patch
from datetime import timedelta
from django.urls import reverse
from django.utils import timezone

from rest_framework import status
from rest_framework.exceptions import ValidationError
from django.test import SimpleTestCase

from apps.bookings.models import Booking
from apps.bookings.tests import BookingTestCase, make_user
from apps.invoices.models import Invoice
from apps.notifications.models import Notification
from apps.payments.gateway import (
    RazorpayGatewayError,
    verify_webhook_signature,
)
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
    confirm_cash_payment,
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

class WebhookSignatureVerificationTests(SimpleTestCase):

    @patch("apps.payments.gateway.get_client")
    @patch("apps.payments.gateway.settings.RAZORPAY_WEBHOOK_SECRET",
           "test-webhook-secret")
    def test_bytes_body_is_decoded_before_sdk_verification(
        self,
        mock_get_client,
    ):
        raw_body = (
            '{"event":"payment.captured","note":"₹"}'
        ).encode("utf-8")

        client = mock_get_client.return_value

        result = verify_webhook_signature(
            body=raw_body,
            signature="test-signature",
        )

        self.assertTrue(result)

        client.utility.verify_webhook_signature.assert_called_once_with(
            raw_body.decode("utf-8"),
            "test-signature",
            "test-webhook-secret",
        )

    @patch("apps.payments.gateway.get_client")
    @patch("apps.payments.gateway.settings.RAZORPAY_WEBHOOK_SECRET",
           "test-webhook-secret")
    def test_string_body_is_passed_to_sdk_unchanged(
        self,
        mock_get_client,
    ):
        body = '{"event":"payment.captured"}'

        client = mock_get_client.return_value

        result = verify_webhook_signature(
            body=body,
            signature="test-signature",
        )

        self.assertTrue(result)

        client.utility.verify_webhook_signature.assert_called_once_with(
            body,
            "test-signature",
            "test-webhook-secret",
        )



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

        with self.captureOnCommitCallbacks(execute=True):
            result = self.webhook("evt_1", "payment.captured")

        self.assertEqual(result, "processed")

        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.CAPTURED)
        self.assertEqual(
            Booking.objects.get(pk=booking_id).requests.count(),
            2,
        )

        admin_notifications = Notification.objects.filter(
            user=self.admin,
            type=Notification.Type.ADMIN_PAYMENT_RECEIVED,
            booking_id=booking_id,
        )
        self.assertEqual(admin_notifications.count(), 1)

        # Razorpay re-delivering the same event does nothing.
        self.assertEqual(self.webhook("evt_1", "payment.captured"), "duplicate")
        self.assertEqual(
            Booking.objects.get(pk=booking_id).requests.count(),
            2,
        )
        self.assertEqual(admin_notifications.count(), 1)

    def test_checkout_capture_notifies_admin_once(self):
        booking_id, payment = self.create_order_for_advance()

        gateway_payment = {
            "id": "pay_1",
            "order_id": "order_1",
            "amount": 10000,
            "currency": "INR",
            "status": "captured",
        }

        with (
            patch("apps.payments.services.verify_payment_signature") as verify_signature,
            patch(
                "apps.payments.services.fetch_payment",
                return_value=gateway_payment,
            ),
            self.captureOnCommitCallbacks(execute=True),
        ):
            result = verify_razorpay_payment(
                payment=payment,
                razorpay_order_id="order_1",
                razorpay_payment_id="pay_1",
                razorpay_signature="test-signature",
            )

        verify_signature.assert_called_once()
        self.assertEqual(result.status, Payment.Status.CAPTURED)

        admin_notifications = Notification.objects.filter(
            user=self.admin,
            type=Notification.Type.ADMIN_PAYMENT_RECEIVED,
            booking_id=booking_id,
        )
        self.assertEqual(admin_notifications.count(), 1)

    def test_checkout_verification_after_webhook_does_not_duplicate_notification(self):
        booking_id, payment = self.create_order_for_advance()

        # First, Razorpay's webhook records the successful capture.
        with self.captureOnCommitCallbacks(execute=True):
            result = self.webhook("evt_cross_channel", "payment.captured")

        self.assertEqual(result, "processed")

        admin_notifications = Notification.objects.filter(
            user=self.admin,
            type=Notification.Type.ADMIN_PAYMENT_RECEIVED,
            booking_id=booking_id,
        )
        self.assertEqual(admin_notifications.count(), 1)

        # Checkout verification receives the same captured payment.
        gateway_payment = {
            "id": "pay_1",
            "order_id": "order_1",
            "amount": 10000,
            "currency": "INR",
            "status": "captured",
        }

        with (
            patch("apps.payments.services.verify_payment_signature") as verify_signature,
            patch("apps.payments.services.fetch_payment", return_value=gateway_payment),
        ):
            verify_razorpay_payment(
                payment=payment,
                razorpay_order_id="order_1",
                razorpay_payment_id="pay_1",
                razorpay_signature="test-signature",
            )

        verify_signature.assert_called_once()

        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.CAPTURED)

        # The second confirmation must not notify admins again.
        self.assertEqual(admin_notifications.count(), 1)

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


class AdminCashPaymentNotificationTests(BookingTestCase):
    """Admin notifications for confirmed cash payments."""

    def test_cash_confirmation_notifies_admin_once(self):
        booking_response = self.book(payment_mode="cash")
        self.assertEqual(
            booking_response.status_code,
            201,
            booking_response.data,
        )

        booking = Booking.objects.get(pk=booking_response.data["id"])
        payment = create_cash_invoice_payment(self, booking)

        with self.captureOnCommitCallbacks(execute=True):
            result = confirm_cash_payment(
                payment_id=payment.pk,
                admin_user=self.admin,
                receipt_reference="CASH-RECEIPT-001",
            )

        self.assertEqual(result.status, Payment.Status.CAPTURED)

        admin_notifications = Notification.objects.filter(
            user=self.admin,
            type=Notification.Type.ADMIN_PAYMENT_RECEIVED,
            booking=booking,
        )
        self.assertEqual(admin_notifications.count(), 1)

        with self.assertRaises(ValidationError):
            confirm_cash_payment(
                payment_id=payment.pk,
                admin_user=self.admin,
                receipt_reference="CASH-RECEIPT-001",
            )

        self.assertEqual(admin_notifications.count(), 1)


class AdminRefundServiceTests(BookingTestCase):
    """Admin refund lifecycle tests. All Razorpay calls are mocked."""

    def create_refundable_payment(self, method=Payment.Method.RAZORPAY):
        response = self.book(payment_mode="cash")
        self.assertEqual(response.status_code, 201, response.data)

        booking = Booking.objects.get(pk=response.data["id"])
        cash = method == Payment.Method.CASH

        invoice = Invoice.objects.create(
            booking=booking,
            customer=booking.customer,
            provider=self.anita,
            invoice_number=f"TEST-REFUND-{booking.pk}",
            customer_name=booking.customer.full_name,
            customer_phone=booking.customer.phone,
            customer_email="customer@example.com",
            provider_name="Anita",
            provider_business_name="Anita Services",
            service_subtotal=Decimal("450.00"),
            discount_amount=Decimal("0.00"),
            approved_service_amount=Decimal("450.00"),
            tax_amount=Decimal("50.00"),
            total_amount=Decimal("500.00"),
            currency="INR",
            status=Invoice.Status.ISSUED,
            payment_status=Invoice.PaymentStatus.PAID,
            issued_at=timezone.now(),
        )

        payment = Payment.objects.create(
            booking=booking,
            plan=booking.payment_plan,
            purpose=Payment.Purpose.FULL,
            method=method,
            amount=Decimal("500.00"),
            currency="INR",
            status=Payment.Status.CAPTURED,
            gateway_payment_id=None if cash else "pay_test_refund",
            cash_confirmed_by=self.admin if cash else None,
            cash_confirmed_at=timezone.now() if cash else None,
            captured_at=timezone.now(),
        )

        return booking, invoice, payment

    def create_refund(self, payment):
        from apps.payments.services import create_admin_refund_request

        return create_admin_refund_request(
            payment_id=payment.pk,
            admin_user=self.admin,
            service_amount=Decimal("90.00"),
            tax_amount=Decimal("10.00"),
            idempotency_key="refund-test-001",
            reason="Customer refund test",
        )

    @staticmethod
    def gateway_response(status="processed"):
        return {
            "id": "rfnd_test_001",
            "entity": "refund",
            "payment_id": "pay_test_refund",
            "amount": 10000,
            "currency": "INR",
            "status": status,
        }

    def test_processed_razorpay_refund_updates_payment_and_invoice(self):
        from apps.payments.services import process_admin_razorpay_refund

        booking, invoice, payment = self.create_refundable_payment()
        refund, created = self.create_refund(payment)

        self.assertTrue(created)
        self.assertEqual(refund.status, Refund.Status.REQUESTED)

        with patch(
            "apps.payments.services.create_refund",
            return_value=self.gateway_response("processed"),
        ) as gateway:
            result = process_admin_razorpay_refund(
                refund_id=refund.pk,
                admin_user=self.admin,
            )

        gateway.assert_called_once()
        self.assertEqual(
            gateway.call_args.kwargs["idempotency_key"],
            f"joli-refund-{refund.pk}",
        )

        result.refresh_from_db()
        payment.refresh_from_db()
        invoice.refresh_from_db()

        self.assertEqual(result.status, Refund.Status.SUCCEEDED)
        self.assertEqual(result.gateway_refund_id, "rfnd_test_001")
        self.assertEqual(payment.status, Payment.Status.PARTIALLY_REFUNDED)
        self.assertEqual(
            invoice.payment_status,
            Invoice.PaymentStatus.PARTIALLY_PAID,
        )

    def test_pending_razorpay_refund_keeps_reservation(self):
        from apps.payments.services import process_admin_razorpay_refund

        booking, invoice, payment = self.create_refundable_payment()
        refund, _ = self.create_refund(payment)

        with patch(
            "apps.payments.services.create_refund",
            return_value=self.gateway_response("pending"),
        ):
            result = process_admin_razorpay_refund(
                refund_id=refund.pk,
                admin_user=self.admin,
            )

        result.refresh_from_db()
        payment.refresh_from_db()

        self.assertEqual(result.status, Refund.Status.PROCESSING)
        self.assertEqual(result.gateway_refund_id, "rfnd_test_001")
        self.assertEqual(payment.status, Payment.Status.CAPTURED)

    def test_gateway_timeout_keeps_refund_processing_and_retry_key_stable(self):
        from apps.payments.services import process_admin_razorpay_refund

        booking, invoice, payment = self.create_refundable_payment()
        refund, _ = self.create_refund(payment)

        with patch(
            "apps.payments.services.create_refund",
            side_effect=RazorpayGatewayError("Gateway timeout"),
        ) as gateway:
            with self.assertRaises(RazorpayGatewayError):
                process_admin_razorpay_refund(
                    refund_id=refund.pk,
                    admin_user=self.admin,
                )

            refund.refresh_from_db()
            self.assertEqual(refund.status, Refund.Status.PROCESSING)

            with patch(
                "apps.payments.services.create_refund",
                return_value=self.gateway_response("pending"),
            ) as retry_gateway:
                result = process_admin_razorpay_refund(
                    refund_id=refund.pk,
                    admin_user=self.admin,
                )

        first_key = gateway.call_args.kwargs["idempotency_key"]
        retry_key = retry_gateway.call_args.kwargs["idempotency_key"]

        self.assertEqual(first_key, retry_key)
        self.assertEqual(first_key, f"joli-refund-{refund.pk}")
        self.assertEqual(result.status, Refund.Status.PROCESSING)

    def test_mismatched_gateway_response_is_rejected(self):
        from apps.payments.services import process_admin_razorpay_refund

        booking, invoice, payment = self.create_refundable_payment()
        refund, _ = self.create_refund(payment)

        invalid_response = self.gateway_response("processed")
        invalid_response["payment_id"] = "pay_wrong_payment"

        with patch(
            "apps.payments.services.create_refund",
            return_value=invalid_response,
        ):
            with self.assertRaises(RazorpayGatewayError):
                process_admin_razorpay_refund(
                    refund_id=refund.pk,
                    admin_user=self.admin,
                )

        refund.refresh_from_db()
        payment.refresh_from_db()

        self.assertEqual(refund.status, Refund.Status.PROCESSING)
        self.assertFalse(refund.gateway_refund_id)
        self.assertEqual(payment.status, Payment.Status.CAPTURED)

    def test_failed_razorpay_refund_releases_reservation(self):
        from apps.payments.services import process_admin_razorpay_refund

        booking, invoice, payment = self.create_refundable_payment()
        refund, _ = self.create_refund(payment)

        with patch(
            "apps.payments.services.create_refund",
            return_value=self.gateway_response("failed"),
        ):
            result = process_admin_razorpay_refund(
                refund_id=refund.pk,
                admin_user=self.admin,
            )

        result.refresh_from_db()
        payment.refresh_from_db()

        self.assertEqual(result.status, Refund.Status.FAILED)
        self.assertEqual(result.gateway_refund_id, "rfnd_test_001")
        self.assertEqual(payment.status, Payment.Status.CAPTURED)

    def test_cash_refund_confirmation_is_idempotent(self):
        from apps.payments.services import confirm_cash_refund

        booking, invoice, payment = self.create_refundable_payment(
            method=Payment.Method.CASH,
        )
        refund, _ = self.create_refund(payment)

        result, changed = confirm_cash_refund(
            refund_id=refund.pk,
            admin_user=self.admin,
        )

        self.assertTrue(changed)
        self.assertEqual(result.status, Refund.Status.SUCCEEDED)

        result, changed = confirm_cash_refund(
            refund_id=refund.pk,
            admin_user=self.admin,
        )

        self.assertFalse(changed)

        result.refresh_from_db()
        payment.refresh_from_db()
        invoice.refresh_from_db()

        self.assertEqual(result.status, Refund.Status.SUCCEEDED)
        self.assertEqual(payment.status, Payment.Status.PARTIALLY_REFUNDED)
        self.assertEqual(
            invoice.payment_status,
            Invoice.PaymentStatus.PARTIALLY_PAID,
        )

    def test_requested_refund_can_be_cancelled_idempotently(self):
        from apps.payments.services import mark_refund_cancelled

        booking, invoice, payment = self.create_refundable_payment()
        refund, _ = self.create_refund(payment)

        result, changed = mark_refund_cancelled(
            refund_id=refund.pk,
            admin_user=self.admin,
        )

        self.assertTrue(changed)
        self.assertEqual(result.status, Refund.Status.CANCELLED)

        result, changed = mark_refund_cancelled(
            refund_id=refund.pk,
            admin_user=self.admin,
        )

        self.assertFalse(changed)
        self.assertEqual(result.status, Refund.Status.CANCELLED)
