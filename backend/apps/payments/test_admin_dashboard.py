from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from apps.bookings.tests import BookingTestCase
from apps.payments.models import Payment, Refund


class AdminDashboardSummaryTests(BookingTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse("admin-dashboard-summary")

    def create_payment(self, booking, amount, currency, payment_status, gateway_id=None):
        return Payment.objects.create(
            booking=booking,
            plan=booking.payment_plan,
            purpose=Payment.Purpose.FULL,
            method=Payment.Method.RAZORPAY,
            amount=Decimal(amount),
            currency=currency,
            status=payment_status,
            gateway_payment_id=gateway_id,
            captured_at=timezone.now() if payment_status in (
                Payment.Status.CAPTURED,
                Payment.Status.PARTIALLY_REFUNDED,
                Payment.Status.REFUNDED,
            ) else None,
        )

    def test_summary_is_available_to_admin(self):
        self.as_user(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["bookings"]["total"], 0)
        self.assertEqual(response.data["payments"]["total"], 0)
        self.assertEqual(response.data["collections"], [])

    def test_summary_denies_non_admin_users(self):
        self.as_user(self.customer)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_summary_counts_bookings_and_calculates_collections(self):
        booking_response = self.book(payment_mode="cash")
        self.assertEqual(booking_response.status_code, status.HTTP_201_CREATED)

        booking = self._get_booking(booking_response.data["id"])

        captured = self.create_payment(
            booking,
            "500.00",
            "INR",
            Payment.Status.CAPTURED,
            "dashboard-inr-captured",
        )
        self.create_payment(
            booking,
            "75.00",
            "INR",
            Payment.Status.PENDING,
        )
        self.create_payment(
            booking,
            "20.00",
            "USD",
            Payment.Status.CAPTURED,
            "dashboard-usd-captured",
        )

        Refund.objects.create(
            payment=captured,
            amount=Decimal("100.00"),
            service_amount=Decimal("90.00"),
            tax_amount=Decimal("10.00"),
            currency="INR",
            reason="Dashboard summary test",
            status=Refund.Status.SUCCEEDED,
        )

        self.as_user(self.admin)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["bookings"]["total"], 1)
        self.assertEqual(response.data["bookings"]["by_status"]["requested"], 1)
        self.assertEqual(response.data["payments"]["total"], 3)
        self.assertEqual(response.data["payments"]["by_status"]["captured"], 2)
        self.assertEqual(response.data["payments"]["by_status"]["pending"], 1)

        collections = {
            item["currency"]: item
            for item in response.data["collections"]
        }
        self.assertEqual(
            collections["INR"],
            {
                "currency": "INR",
                "gross_collected": "500.00",
                "refunded": "100.00",
                "net_collected": "400.00",
            },
        )
        self.assertEqual(
            collections["USD"],
            {
                "currency": "USD",
                "gross_collected": "20.00",
                "refunded": "0.00",
                "net_collected": "20.00",
            },
        )

    @staticmethod
    def _get_booking(booking_id):
        from apps.bookings.models import Booking
        return Booking.objects.get(pk=booking_id)
