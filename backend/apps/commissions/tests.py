import uuid
from decimal import Decimal
from datetime import timedelta
from unittest.mock import patch

from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.bookings.models import BookingCompletionReport
from apps.bookings.services import create_invoice_and_provider_earning
from apps.bookings.tests import BookingTestCase

from apps.commissions.models import (
    CommissionRule,
    ProviderBalanceTransaction,
    ProviderEarning,
    ProviderPayout,
)

from apps.providers.models import ProviderPayoutDestination
from cryptography.fernet import Fernet
from django.test import override_settings

from apps.commissions.services import (
    cancel_provider_payout,
    create_provider_payout_draft,
    fail_provider_payout,
    mark_provider_payout_paid,
    start_provider_payout_processing,
)

from apps.payments.models import Payment, PaymentPolicy
from apps.payments.services import (
    create_razorpay_order,
    process_razorpay_webhook,
)

TEST_PAYOUT_ENCRYPTION_KEY = Fernet.generate_key().decode("ascii")

@override_settings(PAYOUT_ENCRYPTION_KEY=TEST_PAYOUT_ENCRYPTION_KEY)
class ProviderPayoutDraftTests(BookingTestCase):
    def setUp(self):
        super().setUp()

        self.bank_destination = ProviderPayoutDestination(
            provider=self.anita,
            method=ProviderPayoutDestination.Method.BANK_TRANSFER,
            account_holder_name="Anita Test",
            bank_name="Test Bank",
            ifsc_code="ABCD0123456",
            status=ProviderPayoutDestination.Status.APPROVED,
            reviewed_by=self.admin,
            reviewed_at=timezone.now(),
        )
        self.bank_destination.set_account_number("123456789012")
        self.bank_destination.save()
    def create_captured_payment(self):
        # Configure the global payment policy for advance payments.
        PaymentPolicy.objects.filter(is_global=True).update(
            mode=PaymentPolicy.Mode.ADVANCE,
            advance_percentage=20,
        )

        # Create the booking as the customer.
        self.as_user(self.customer)

        response = self.book(payment_mode="online")
        self.assertEqual(response.status_code, 201, response.data)

        # Retrieve the payment created for this booking.
        payment = Payment.objects.get(
            booking_id=response.data["id"]
        )

        # Generate unique IDs because gateway_order_id is unique.
        order_id = f"payout-order-{uuid.uuid4().hex}"
        razorpay_payment_id = f"payout-payment-{uuid.uuid4().hex}"
        event_id = f"payout-event-{uuid.uuid4().hex}"

        # Mock Razorpay order creation.
        with patch("apps.payments.services.create_order") as create:
            create.return_value = {
                "id": order_id,
                "amount": 10000,
                "currency": "INR",
            }

            create_razorpay_order(payment=payment)

        # Simulate a successful Razorpay payment capture webhook.
        result = process_razorpay_webhook(
            event_id=event_id,
            event_type="payment.captured",
            payload={
                "event": "payment.captured",
                "payload": {
                    "payment": {
                        "entity": {
                            "id": razorpay_payment_id,
                            "order_id": order_id,
                            "amount": 10000,
                            "currency": "INR",
                        }
                    }
                },
            },
        )

        self.assertEqual(result, "processed")

        # Verify that the payment was captured.
        payment.refresh_from_db()

        self.assertEqual(
            payment.status,
            Payment.Status.CAPTURED,
        )

        # Restore customer authentication.
        self.as_user(self.customer)

        return payment

    def create_available_earning(self):
        payment = self.create_captured_payment()
        now = timezone.now()

        rule = CommissionRule.objects.create(
            service=self.service,
            is_global=False,
            percentage=Decimal("10.00"),
            effective_from=now - timedelta(minutes=1),
            is_active=True,
            created_by=self.admin,
        )

        report = BookingCompletionReport.objects.create(
            booking=payment.booking,
            provider=self.anita,
            submitted_by=self.anita.user,
            service_subtotal=Decimal("5000.00"),
            discount_amount=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            work_description="Payout draft test service",
        )

        invoice = create_invoice_and_provider_earning(
            booking=payment.booking,
            report=report,
            approved_by=self.admin,
            at=now,
        )

        earning = ProviderEarning.objects.get(invoice=invoice)

        # The completion workflow creates the earning as pending.
        # Make it available for the payout draft test.
        ProviderEarning.objects.filter(pk=earning.pk).update(
            status=ProviderEarning.Status.AVAILABLE,
        )
        earning.refresh_from_db()

        return earning

    def create_draft(
        self,
        earning,
        amount=None,
        method=ProviderPayout.Method.BANK_TRANSFER,
    ):
        return create_provider_payout_draft(
            provider_id=self.anita.pk,
            currency=earning.currency,
            method=method,
            earning_allocations=[
                {
                    "earning_id": earning.pk,
                    "amount": str(
                        amount if amount is not None
                        else earning.remaining_payout_amount
                    ),
                }
            ],
            admin_user=self.admin,
            transaction_note="Automated payout draft test",
        )
    def test_creates_draft_for_available_earning(self):
        earning = self.create_available_earning()
        original_paid = earning.paid_amount
        original_recovered = earning.recovered_amount

        payout = self.create_draft(earning)

        earning.refresh_from_db()

        self.assertEqual(payout.status, ProviderPayout.Status.DRAFT)
        self.assertEqual(payout.provider_id, self.anita.pk)
        self.assertEqual(payout.currency, earning.currency)
        self.assertEqual(
            payout.destination_id,
            self.bank_destination.pk,
        )
        self.assertEqual(earning.paid_amount, original_paid)
        self.assertEqual(earning.recovered_amount, original_recovered)
        self.assertEqual(payout.items.count(), 1)

    def test_draft_reserves_earning_against_another_draft(self):
        earning = self.create_available_earning()

        self.create_draft(earning)

        with self.assertRaises(ValidationError):
            self.create_draft(earning)

        self.assertEqual(ProviderPayout.objects.count(), 1)

    def test_rejects_allocation_greater_than_remaining_entitlement(self):
        earning = self.create_available_earning()

        excessive_amount = earning.remaining_payout_amount + Decimal("1.00")

        with self.assertRaises(ValidationError):
            self.create_draft(earning, excessive_amount)

        self.assertFalse(ProviderPayout.objects.exists())

    def test_rejects_earning_belonging_to_another_provider(self):
        earning = self.create_available_earning()

        with self.assertRaises(ValidationError):
            create_provider_payout_draft(
                provider_id=self.bala.pk,
                currency=earning.currency,
                method=ProviderPayout.Method.BANK_TRANSFER,
                earning_allocations=[
                    {
                        "earning_id": earning.pk,
                        "amount": str(earning.remaining_payout_amount),
                    }
                ],
                admin_user=self.admin,
            )

        self.assertFalse(ProviderPayout.objects.exists())

    def test_rejects_payout_without_approved_destination(self):
        earning = self.create_available_earning()

        self.bank_destination.status = (
            ProviderPayoutDestination.Status.PENDING
        )
        self.bank_destination.save(update_fields=["status"])

        with self.assertRaises(ValidationError):
            self.create_draft(earning)

        self.assertEqual(ProviderPayout.objects.count(), 0)


    def test_rejects_payout_when_approved_destination_method_does_not_match(self):
        earning = self.create_available_earning()

        with self.assertRaises(ValidationError):
            self.create_draft(
                earning,
                method=ProviderPayout.Method.UPI,
            )

        self.assertEqual(ProviderPayout.objects.count(), 0)


    def test_rejects_duplicate_earning_allocations(self):
        earning = self.create_available_earning()
        amount = earning.remaining_payout_amount

        with self.assertRaises(ValidationError):
            create_provider_payout_draft(
                provider_id=self.anita.pk,
                currency=earning.currency,
                method=ProviderPayout.Method.BANK_TRANSFER,
                earning_allocations=[
                    {"earning_id": earning.pk, "amount": "10.00"},
                    {"earning_id": earning.pk, "amount": "10.00"},
                ],
                admin_user=self.admin,
            )

        self.assertFalse(ProviderPayout.objects.exists())

    def test_rejects_zero_or_negative_payout_amount(self):
        earning = self.create_available_earning()

        for amount in ("0.00", "-10.00"):
            with self.subTest(amount=amount):
                with self.assertRaises(ValidationError):
                    self.create_draft(earning, amount)

        self.assertFalse(ProviderPayout.objects.exists())
    def test_admin_can_create_payout_through_api(self):
        earning = self.create_available_earning()

        self.as_user(self.admin)

        response = self.client.post(
            reverse("admin-provider-payout-list"),
            {
                "provider_id": self.anita.pk,
                "currency": earning.currency,
                "method": ProviderPayout.Method.BANK_TRANSFER,
                "earning_allocations": [
                    {
                        "earning_id": earning.pk,
                        "amount": str(earning.remaining_payout_amount),
                    }
                ],
                "transaction_note": "API payout test",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["status"], ProviderPayout.Status.DRAFT)
        self.assertEqual(response.data["provider_id"], self.anita.pk)
        self.assertEqual(len(response.data["items"]), 1)

        payout = ProviderPayout.objects.get(pk=response.data["id"])
        self.assertEqual(payout.created_by, self.admin)
        self.assertEqual(payout.items.count(), 1)

        # Creating a draft must not settle the earning.
        earning.refresh_from_db()
        self.assertEqual(earning.paid_amount, Decimal("0.00"))
        self.assertEqual(earning.recovered_amount, Decimal("0.00"))

    def test_admin_can_list_and_retrieve_payouts(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        self.as_user(self.admin)

        list_response = self.client.get(
            reverse("admin-provider-payout-list")
        )

        self.assertEqual(
            list_response.status_code,
            200,
            list_response.data,
        )

        detail_response = self.client.get(
            reverse(
                "admin-provider-payout-detail",
                kwargs={"pk": payout.pk},
            )
        )

        self.assertEqual(
            detail_response.status_code,
            200,
            detail_response.data,
        )
        self.assertEqual(detail_response.data["id"], payout.pk)
        self.assertEqual(
            detail_response.data["status"],
            ProviderPayout.Status.DRAFT,
        )
        self.assertEqual(len(detail_response.data["items"]), 1)

    def test_customer_and_provider_cannot_access_admin_payout_api(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        list_url = reverse("admin-provider-payout-list")
        detail_url = reverse(
            "admin-provider-payout-detail",
            kwargs={"pk": payout.pk},
        )

        for user in (self.customer, self.anita.user):
            with self.subTest(user=user):
                self.as_user(user)

                list_response = self.client.get(list_url)
                detail_response = self.client.get(detail_url)

                self.assertEqual(
                    list_response.status_code,
                    403,
                    list_response.data,
                )
                self.assertEqual(
                    detail_response.status_code,
                    403,
                    detail_response.data,
                )

    def test_admin_payout_list_rejects_invalid_filters(self):
        self.as_user(self.admin)

        invalid_status_response = self.client.get(
            reverse("admin-provider-payout-list"),
            {"status": "NOT_A_REAL_STATUS"},
        )

        self.assertEqual(
            invalid_status_response.status_code,
            400,
            invalid_status_response.data,
        )

        invalid_provider_response = self.client.get(
            reverse("admin-provider-payout-list"),
            {"provider_id": "invalid"},
        )

        self.assertEqual(
            invalid_provider_response.status_code,
            400,
            invalid_provider_response.data,
        )
    # Payout lifecycle: processing and settlement

    def test_draft_can_move_to_processing(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        result = start_provider_payout_processing(payout_id=payout.pk)

        payout.refresh_from_db()
        self.assertEqual(result.pk, payout.pk)
        self.assertEqual(payout.status, ProviderPayout.Status.PROCESSING)

    def test_only_draft_payout_can_move_to_processing(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        start_provider_payout_processing(payout_id=payout.pk)

        with self.assertRaises(ValidationError):
            start_provider_payout_processing(payout_id=payout.pk)

    def test_payout_cannot_be_paid_before_processing(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        with self.assertRaises(ValidationError):
            mark_provider_payout_paid(
                payout_id=payout.pk,
                payment_reference="BANK-REF-001",
                confirmed=True,
                admin_user=self.admin,
            )

        earning.refresh_from_db()
        payout.refresh_from_db()

        self.assertEqual(payout.status, ProviderPayout.Status.DRAFT)
        self.assertEqual(earning.paid_amount, Decimal("0.00"))
        self.assertEqual(earning.recovered_amount, Decimal("0.00"))

    def test_payout_requires_explicit_payment_confirmation(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)
        start_provider_payout_processing(payout_id=payout.pk)

        with self.assertRaises(ValidationError):
            mark_provider_payout_paid(
                payout_id=payout.pk,
                payment_reference="BANK-REF-002",
                confirmed=False,
                admin_user=self.admin,
            )

        payout.refresh_from_db()
        self.assertEqual(payout.status, ProviderPayout.Status.PROCESSING)

    def test_successfully_marks_payout_paid_and_updates_earning(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)
        original_amount = earning.provider_net_amount

        start_provider_payout_processing(payout_id=payout.pk)

        mark_provider_payout_paid(
            payout_id=payout.pk,
            payment_reference="BANK-TRANSFER-1001",
            confirmed=True,
            admin_user=self.admin,
        )

        earning.refresh_from_db()
        payout.refresh_from_db()

        self.assertEqual(payout.status, ProviderPayout.Status.PAID)
        self.assertEqual(payout.payment_reference, "BANK-TRANSFER-1001")
        self.assertTrue(payout.reference)
        self.assertIsNotNone(payout.processed_at)

        self.assertEqual(earning.paid_amount, original_amount)
        self.assertEqual(earning.recovered_amount, Decimal("0.00"))
        self.assertEqual(earning.status, ProviderEarning.Status.PAID)

        self.assertFalse(
            ProviderBalanceTransaction.objects.filter(
                provider=self.anita
            ).exists()
        )

    # Payout lifecycle: idempotency, failure and cancellation

    def test_repeated_paid_confirmation_is_idempotent(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        start_provider_payout_processing(payout_id=payout.pk)

        mark_provider_payout_paid(
            payout_id=payout.pk,
            payment_reference="BANK-TRANSFER-1002",
            confirmed=True,
            admin_user=self.admin,
        )

        earning.refresh_from_db()
        original_paid = earning.paid_amount
        original_recovered = earning.recovered_amount

        # Retry with the same reference.
        mark_provider_payout_paid(
            payout_id=payout.pk,
            payment_reference="BANK-TRANSFER-1002",
            confirmed=True,
            admin_user=self.admin,
        )

        earning.refresh_from_db()

        self.assertEqual(earning.paid_amount, original_paid)
        self.assertEqual(earning.recovered_amount, original_recovered)

    def test_paid_payout_rejects_different_payment_reference(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        start_provider_payout_processing(payout_id=payout.pk)

        mark_provider_payout_paid(
            payout_id=payout.pk,
            payment_reference="BANK-TRANSFER-1003",
            confirmed=True,
            admin_user=self.admin,
        )

        with self.assertRaises(ValidationError):
            mark_provider_payout_paid(
                payout_id=payout.pk,
                payment_reference="DIFFERENT-REFERENCE",
                confirmed=True,
                admin_user=self.admin,
            )

    def test_failed_payout_releases_earning_reservation(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        fail_provider_payout(
            payout_id=payout.pk,
            failure_reason="Bank transfer failed.",
        )

        payout.refresh_from_db()
        earning.refresh_from_db()

        self.assertEqual(payout.status, ProviderPayout.Status.FAILED)
        self.assertEqual(
            payout.failure_reason,
            "Bank transfer failed.",
        )
        self.assertEqual(earning.paid_amount, Decimal("0.00"))
        self.assertEqual(earning.recovered_amount, Decimal("0.00"))

        # The failed payout must no longer reserve this earning.
        replacement = self.create_draft(earning)
        self.assertEqual(replacement.status, ProviderPayout.Status.DRAFT)

    def test_failed_payout_requires_a_reason(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        with self.assertRaises(ValidationError):
            fail_provider_payout(
                payout_id=payout.pk,
                failure_reason="   ",
            )

        payout.refresh_from_db()
        self.assertEqual(payout.status, ProviderPayout.Status.DRAFT)

    def test_cancelled_payout_releases_earning_reservation(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        cancel_provider_payout(payout_id=payout.pk)

        payout.refresh_from_db()
        earning.refresh_from_db()

        self.assertEqual(payout.status, ProviderPayout.Status.CANCELLED)
        self.assertEqual(earning.paid_amount, Decimal("0.00"))
        self.assertEqual(earning.recovered_amount, Decimal("0.00"))

        # The cancelled payout must no longer reserve this earning.
        replacement = self.create_draft(earning)
        self.assertEqual(replacement.status, ProviderPayout.Status.DRAFT)

    def test_paid_payout_cannot_be_failed_or_cancelled(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        start_provider_payout_processing(payout_id=payout.pk)

        mark_provider_payout_paid(
            payout_id=payout.pk,
            payment_reference="BANK-TRANSFER-1004",
            confirmed=True,
            admin_user=self.admin,
        )

        with self.assertRaises(ValidationError):
            fail_provider_payout(
                payout_id=payout.pk,
                failure_reason="Attempt to fail paid payout.",
            )

        with self.assertRaises(ValidationError):
            cancel_provider_payout(payout_id=payout.pk)

        payout.refresh_from_db()
        self.assertEqual(payout.status, ProviderPayout.Status.PAID)

    # Payout lifecycle: idempotency, failure and cancellation







    # Payout lifecycle: admin API action endpoints

    def test_admin_can_process_and_confirm_payout_through_api(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        self.as_user(self.admin)

        processing_response = self.client.post(
            reverse(
                "admin-provider-payout-processing",
                kwargs={"pk": payout.pk},
            ),
            {},
            format="json",
        )

        self.assertEqual(
            processing_response.status_code,
            200,
            processing_response.data,
        )

        confirmation_response = self.client.post(
            reverse(
                "admin-provider-payout-confirm",
                kwargs={"pk": payout.pk},
            ),
            {
                "payment_reference": "API-BANK-TRANSFER-001",
                "confirmed": True,
            },
            format="json",
        )

        self.assertEqual(
            confirmation_response.status_code,
            200,
            confirmation_response.data,
        )

        payout.refresh_from_db()
        earning.refresh_from_db()

        self.assertEqual(payout.status, ProviderPayout.Status.PAID)
        self.assertEqual(
            payout.payment_reference,
            "API-BANK-TRANSFER-001",
        )
        self.assertIsNotNone(payout.processed_at)
        self.assertEqual(
            earning.paid_amount,
            earning.provider_net_amount,
        )
        self.assertEqual(earning.status, ProviderEarning.Status.PAID)

    def test_admin_can_fail_payout_through_api(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        self.as_user(self.admin)

        response = self.client.post(
            reverse(
                "admin-provider-payout-fail",
                kwargs={"pk": payout.pk},
            ),
            {"failure_reason": "Bank transfer rejected."},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)

        payout.refresh_from_db()
        earning.refresh_from_db()

        self.assertEqual(payout.status, ProviderPayout.Status.FAILED)
        self.assertEqual(
            payout.failure_reason,
            "Bank transfer rejected.",
        )
        self.assertEqual(earning.paid_amount, Decimal("0.00"))

    def test_admin_can_cancel_payout_through_api(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        self.as_user(self.admin)

        response = self.client.post(
            reverse(
                "admin-provider-payout-cancel",
                kwargs={"pk": payout.pk},
            ),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)

        payout.refresh_from_db()
        earning.refresh_from_db()

        self.assertEqual(payout.status, ProviderPayout.Status.CANCELLED)
        self.assertEqual(earning.paid_amount, Decimal("0.00"))
        self.assertEqual(earning.recovered_amount, Decimal("0.00"))

    def test_payout_api_rejects_invalid_action_data(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        self.as_user(self.admin)

        processing_response = self.client.post(
            reverse(
                "admin-provider-payout-processing",
                kwargs={"pk": payout.pk},
            ),
            {},
            format="json",
        )
        self.assertEqual(
            processing_response.status_code,
            200,
            processing_response.data,
        )

        confirmation_response = self.client.post(
            reverse(
                "admin-provider-payout-confirm",
                kwargs={"pk": payout.pk},
            ),
            {
                "payment_reference": "API-BANK-TRANSFER-INVALID",
                "confirmed": False,
            },
            format="json",
        )
        self.assertEqual(
            confirmation_response.status_code,
            400,
            confirmation_response.data,
        )

        failure_response = self.client.post(
            reverse(
                "admin-provider-payout-fail",
                kwargs={"pk": payout.pk},
            ),
            {"failure_reason": "   "},
            format="json",
        )
        self.assertEqual(
            failure_response.status_code,
            400,
            failure_response.data,
        )

        payout.refresh_from_db()
        self.assertEqual(
            payout.status,
            ProviderPayout.Status.PROCESSING,
        )

    def test_customer_and_provider_cannot_access_payout_action_api(self):
        earning = self.create_available_earning()
        payout = self.create_draft(earning)

        action_requests = [
            (
                "admin-provider-payout-processing",
                {},
            ),
            (
                "admin-provider-payout-confirm",
                {
                    "payment_reference": "UNAUTHORIZED-REFERENCE",
                    "confirmed": True,
                },
            ),
            (
                "admin-provider-payout-fail",
                {"failure_reason": "Unauthorized attempt"},
            ),
            (
                "admin-provider-payout-cancel",
                {},
            ),
        ]

        for user in (self.customer, self.anita.user):
            self.as_user(user)

            for route_name, payload in action_requests:
                with self.subTest(user=user, action=route_name):
                    response = self.client.post(
                        reverse(
                            route_name,
                            kwargs={"pk": payout.pk},
                        ),
                        payload,
                        format="json",
                    )

                    self.assertEqual(
                        response.status_code,
                        403,
                        response.data,
                    )

    def create_recovery_debit(self, amount=Decimal("1000.00")):
        """
        Create a successful service refund against an already-paid earning.
        The refund recalculation should create a provider DEBIT transaction.
        """
        from apps.payments.models import Refund
        from apps.commissions.services import (
            recalculate_provider_earning_after_refund,
        )

        original_earning = self.create_available_earning()

        # Simulate that the original provider entitlement was fully paid.
        ProviderEarning.objects.filter(pk=original_earning.pk).update(
            paid_amount=original_earning.provider_net_amount,
            status=ProviderEarning.Status.PAID,
        )
        original_earning.refresh_from_db()

        payment = original_earning.booking.payments.first()
        self.assertIsNotNone(payment)

        refund = Refund.objects.create(
            payment=payment,
            amount=amount,
            service_amount=amount,
            tax_amount=Decimal("0.00"),
            currency=original_earning.currency,
            reason="Automated provider recovery test",
            status=Refund.Status.SUCCEEDED,
            requested_by=self.admin,
            processed_by=self.admin,
            processed_at=timezone.now(),
        )

        recalculate_provider_earning_after_refund(
            earning_id=original_earning.pk,
            refund=refund,
            admin_user=self.admin,
        )

        debit = ProviderBalanceTransaction.objects.get(refund=refund)

        self.assertEqual(
            debit.direction,
            ProviderBalanceTransaction.Direction.DEBIT,
        )
        self.assertEqual(debit.provider_id, self.anita.pk)

        return debit

    def test_recovery_is_reserved_without_settling_draft(self):
        debit = self.create_recovery_debit()
        earning = self.create_available_earning()

        original_paid = earning.paid_amount
        original_recovered = earning.recovered_amount

        payout = create_provider_payout_draft(
            provider_id=self.anita.pk,
            currency=earning.currency,
            method=ProviderPayout.Method.BANK_TRANSFER,
            earning_allocations=[
                {
                    "earning_id": earning.pk,
                    "amount": "4500.00",
                }
            ],
            recovery_allocations=[
                {
                    "debit_transaction_id": debit.pk,
                    "earning_id": earning.pk,
                    "amount": "900.00",
                }
            ],
            admin_user=self.admin,
            transaction_note="Recovery reservation test",
        )

        earning.refresh_from_db()
        debit.refresh_from_db()

        recovery_item = payout.recovery_items.get()

        # ₹4,500 gross entitlement minus ₹900 recovery = ₹3,600 transfer.
        self.assertEqual(payout.amount, Decimal("3600.00"))
        self.assertEqual(recovery_item.amount, Decimal("900.00"))

        # Draft creation must not settle either side of the earning.
        self.assertEqual(earning.paid_amount, original_paid)
        self.assertEqual(earning.recovered_amount, original_recovered)

        # No CREDIT transaction should exist before payout confirmation.
        self.assertFalse(
            ProviderBalanceTransaction.objects.filter(
                recovery_item__payout=payout,
                direction=ProviderBalanceTransaction.Direction.CREDIT,
            ).exists()
        )

        # The debit is reserved by the draft.
        self.assertEqual(
            debit.recovery_allocations.filter(
                payout__status__in=[
                    ProviderPayout.Status.DRAFT,
                    ProviderPayout.Status.PROCESSING,
                    ProviderPayout.Status.PAID,
                ]
            ).aggregate(total=__import__(
                "django.db.models", fromlist=["Sum"]
            ).Sum("amount"))["total"],
            Decimal("900.00"),
        )

    def test_recovery_is_settled_when_payout_is_confirmed(self):
        debit = self.create_recovery_debit()
        earning = self.create_available_earning()

        payout = create_provider_payout_draft(
            provider_id=self.anita.pk,
            currency=earning.currency,
            method=ProviderPayout.Method.BANK_TRANSFER,
            earning_allocations=[
                {
                    "earning_id": earning.pk,
                    "amount": "4500.00",
                }
            ],
            recovery_allocations=[
                {
                    "debit_transaction_id": debit.pk,
                    "earning_id": earning.pk,
                    "amount": "900.00",
                }
            ],
            admin_user=self.admin,
            transaction_note="Recovery settlement test",
        )

        recovery_item = payout.recovery_items.get()

        # Move the payout into processing.
        start_provider_payout_processing(payout_id=payout.pk)

        # Admin confirms the external bank transfer.
        mark_provider_payout_paid(
            payout_id=payout.pk,
            payment_reference="RECOVERY-SETTLEMENT-01",
            confirmed=True,
            admin_user=self.admin,
        )

        payout.refresh_from_db()
        earning.refresh_from_db()
        debit.refresh_from_db()
        recovery_item.refresh_from_db()

        # The actual transfer is gross allocation minus recovery.
        self.assertEqual(payout.amount, Decimal("3600.00"))
        self.assertEqual(payout.status, ProviderPayout.Status.PAID)

        # The earning records both the cash payment and recovery.
        self.assertEqual(earning.paid_amount, Decimal("3600.00"))
        self.assertEqual(earning.recovered_amount, Decimal("900.00"))

        # A CREDIT transaction must record the recovered amount.
        credit = ProviderBalanceTransaction.objects.get(
            recovery_item=recovery_item,
            direction=ProviderBalanceTransaction.Direction.CREDIT,
        )

        self.assertEqual(credit.amount, Decimal("900.00"))
        self.assertEqual(credit.provider_id, self.anita.pk)

        # Exactly one credit must exist for this recovery item.
        self.assertEqual(
            ProviderBalanceTransaction.objects.filter(
                recovery_item=recovery_item,
                direction=ProviderBalanceTransaction.Direction.CREDIT,
            ).count(),
            1,
        )

        # Confirming again with the same reference must be idempotent.
        mark_provider_payout_paid(
            payout_id=payout.pk,
            payment_reference="RECOVERY-SETTLEMENT-01",
            confirmed=True,
            admin_user=self.admin,
        )

        earning.refresh_from_db()

        self.assertEqual(earning.paid_amount, Decimal("3600.00"))
        self.assertEqual(earning.recovered_amount, Decimal("900.00"))

        self.assertEqual(
            ProviderBalanceTransaction.objects.filter(
                recovery_item=recovery_item,
                direction=ProviderBalanceTransaction.Direction.CREDIT,
            ).count(),
            1,
        )
    def test_failed_payout_releases_recovery_reservation(self):
        debit = self.create_recovery_debit()
        earning = self.create_available_earning()

        payout = create_provider_payout_draft(
            provider_id=self.anita.pk,
            currency=earning.currency,
            method=ProviderPayout.Method.BANK_TRANSFER,
            earning_allocations=[
                {"earning_id": earning.pk, "amount": "4500.00"}
            ],
            recovery_allocations=[
                {
                    "debit_transaction_id": debit.pk,
                    "earning_id": earning.pk,
                    "amount": "900.00",
                }
            ],
            admin_user=self.admin,
        )

        fail_provider_payout(
            payout_id=payout.pk,
            failure_reason="Bank transfer failed.",
        )

        payout.refresh_from_db()

        self.assertEqual(payout.status, ProviderPayout.Status.FAILED)

        # The failed payout must release the debit reservation.
        replacement_earning = self.create_available_earning()

        replacement = create_provider_payout_draft(
            provider_id=self.anita.pk,
            currency=replacement_earning.currency,
            method=ProviderPayout.Method.BANK_TRANSFER,
            earning_allocations=[
                {
                    "earning_id": replacement_earning.pk,
                    "amount": "4500.00",
                }
            ],
            recovery_allocations=[
                {
                    "debit_transaction_id": debit.pk,
                    "earning_id": replacement_earning.pk,
                    "amount": "900.00",
                }
            ],
            admin_user=self.admin,
        )

        self.assertEqual(replacement.status, ProviderPayout.Status.DRAFT)
        self.assertEqual(replacement.amount, Decimal("3600.00"))

    def test_cancelled_payout_releases_recovery_reservation(self):
        debit = self.create_recovery_debit()
        earning = self.create_available_earning()

        payout = create_provider_payout_draft(
            provider_id=self.anita.pk,
            currency=earning.currency,
            method=ProviderPayout.Method.BANK_TRANSFER,
            earning_allocations=[
                {"earning_id": earning.pk, "amount": "4500.00"}
            ],
            recovery_allocations=[
                {
                    "debit_transaction_id": debit.pk,
                    "earning_id": earning.pk,
                    "amount": "900.00",
                }
            ],
            admin_user=self.admin,
        )

        cancel_provider_payout(payout_id=payout.pk)

        payout.refresh_from_db()

        self.assertEqual(payout.status, ProviderPayout.Status.CANCELLED)

        # The cancelled payout must release the debit reservation.
        replacement_earning = self.create_available_earning()

        replacement = create_provider_payout_draft(
            provider_id=self.anita.pk,
            currency=replacement_earning.currency,
            method=ProviderPayout.Method.BANK_TRANSFER,
            earning_allocations=[
                {
                    "earning_id": replacement_earning.pk,
                    "amount": "4500.00",
                }
            ],
            recovery_allocations=[
                {
                    "debit_transaction_id": debit.pk,
                    "earning_id": replacement_earning.pk,
                    "amount": "900.00",
                }
            ],
            admin_user=self.admin,
        )

        self.assertEqual(replacement.status, ProviderPayout.Status.DRAFT)
        self.assertEqual(replacement.amount, Decimal("3600.00"))


    def test_provider_can_view_own_financial_overview(self):
        earning = self.create_available_earning()

        reserved_amount = Decimal("10.00")
        payout = self.create_draft(
            earning,
            amount=reserved_amount,
        )

        self.as_user(self.anita.user)

        response = self.client.get(
            reverse("provider-financial-overview")
        )

        self.assertEqual(response.status_code, 200, response.data)

        self.assertIn("summary", response.data)
        self.assertIn("earnings", response.data)
        self.assertIn("payouts", response.data)
        self.assertIn("balance_transactions", response.data)

        self.assertEqual(len(response.data["earnings"]), 1)
        self.assertEqual(len(response.data["payouts"]), 1)

        summary = response.data["summary"]["currencies"][0]

        self.assertEqual(summary["currency"], earning.currency)
        self.assertEqual(
            Decimal(summary["reserved_for_payout"]),
            reserved_amount,
        )
        self.assertEqual(
            Decimal(summary["available_for_payout"]),
            earning.remaining_payout_amount - reserved_amount,
        )

        # The provider response must not expose admin-only fields.
        payout_data = response.data["payouts"][0]

        self.assertNotIn("created_by_id", payout_data)
        self.assertNotIn("failure_reason", payout_data)
        self.assertNotIn("transaction_note", payout_data)
        self.assertEqual(payout_data["id"], payout.pk)

    def test_provider_cannot_view_another_providers_financial_records(self):
        earning = self.create_available_earning()
        self.create_draft(earning)

        self.as_user(self.bala.user)

        response = self.client.get(
            reverse("provider-financial-overview")
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["earnings"], [])
        self.assertEqual(response.data["payouts"], [])
        self.assertEqual(response.data["balance_transactions"], [])
        self.assertEqual(response.data["summary"]["currencies"], [])

    def test_customer_and_admin_cannot_access_provider_financial_overview(self):
        url = reverse("provider-financial-overview")

        for user in (self.customer, self.admin):
            with self.subTest(user=user):
                self.as_user(user)

                response = self.client.get(url)

                self.assertEqual(
                    response.status_code,
                    403,
                    response.data,
                )

    def test_provider_cannot_modify_financial_overview(self):
        self.as_user(self.anita.user)

        response = self.client.post(
            reverse("provider-financial-overview"),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 405, response.data)