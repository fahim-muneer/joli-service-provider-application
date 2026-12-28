from decimal import Decimal

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.models import Booking
from apps.bookings.tests import BookingTestCase, make_user
from apps.invoices.models import Invoice, InvoiceItem
from apps.payments.models import Payment, Refund


class CustomerInvoiceAPITests(BookingTestCase):

    def create_booking(self):
        response = self.book(payment_mode="cash")
        self.assertEqual(response.status_code, 201, response.data)
        return Booking.objects.get(pk=response.data["id"])

    def create_invoice(self, booking):
        invoice = Invoice.objects.create(
            booking=booking,
            customer=booking.customer,
            provider=self.anita,
            invoice_number=f"TEST-INV-{booking.pk}",
            customer_name=booking.customer.full_name,
            customer_phone=booking.customer.phone,
            customer_email="customer@example.com",
            provider_name="Anita",
            provider_business_name="Anita Services",
            service_subtotal=Decimal("500.00"),
            discount_amount=Decimal("0.00"),
            approved_service_amount=Decimal("500.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("500.00"),
            currency="INR",
            status=Invoice.Status.ISSUED,
            issued_at=timezone.now(),
        )
        return invoice

    def get_invoice_detail(self, invoice):
        return self.client.get(
            reverse("customer-invoice-detail", args=[invoice.pk])
        )

    def get_list_results(self, response):
        if isinstance(response.data, dict):
            return response.data.get("results", [])
        return response.data

    def test_customer_can_list_their_issued_invoices(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)

        response = self.client.get(reverse("customer-invoice-list"))

        self.assertEqual(response.status_code, 200)
        results = self.get_list_results(response)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], invoice.pk)
        self.assertEqual(results[0]["invoice_number"], invoice.invoice_number)

    def test_customer_can_retrieve_their_invoice(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)

        response = self.get_invoice_detail(invoice)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], invoice.pk)
        self.assertEqual(response.data["total_amount"], "500.00")

    def test_customer_cannot_retrieve_another_customers_invoice(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)

        another_customer = make_user(
            self.customer.Role.CUSTOMER,
            "+919820000077",
        )
        self.as_user(another_customer)

        response = self.get_invoice_detail(invoice)

        self.assertEqual(response.status_code, 404)

    def test_customer_list_excludes_draft_invoices(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)

        invoice.status = Invoice.Status.DRAFT
        invoice.save(update_fields=["status"])

        response = self.client.get(reverse("customer-invoice-list"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.get_list_results(response), [])

    def test_unauthenticated_user_cannot_access_invoices(self):
        anonymous_client = APIClient()

        response = anonymous_client.get(
            reverse("customer-invoice-list")
        )

        self.assertEqual(response.status_code, 401)

    def test_provider_cannot_access_customer_invoice_api(self):
        self.as_user(self.anita.user)

        response = self.client.get(reverse("customer-invoice-list"))

        self.assertEqual(response.status_code, 403)

    def test_admin_cannot_access_customer_invoice_api(self):
        self.as_user(self.admin)

        response = self.client.get(reverse("customer-invoice-list"))

        self.assertEqual(response.status_code, 403)

    def test_amount_paid_and_balance_account_for_successful_refunds(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)

        payment = Payment.objects.create(
            booking=booking,
            plan=booking.payment_plan,
            purpose=Payment.Purpose.ADVANCE,
            method=Payment.Method.RAZORPAY,
            amount=Decimal("200.00"),
            currency="INR",
            status=Payment.Status.CAPTURED,
        )

        Refund.objects.create(
            payment=payment,
            amount=Decimal("50.00"),
            service_amount=Decimal("50.00"),
            tax_amount=Decimal("0.00"),
            currency="INR",
            reason="Test successful refund",
            status=Refund.Status.SUCCEEDED,
        )

        # A requested refund must not reduce the amount paid.
        Refund.objects.create(
            payment=payment,
            amount=Decimal("25.00"),
            service_amount=Decimal("25.00"),
            tax_amount=Decimal("0.00"),
            currency="INR",
            reason="Test pending refund",
            status=Refund.Status.REQUESTED,
        )

        response = self.get_invoice_detail(invoice)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Decimal(response.data["amount_paid"]), Decimal("150.00"))
        self.assertEqual(
        Decimal(response.data["outstanding_balance"]),
        Decimal("350.00"),
    )

    def test_cash_allowed_comes_from_booking_payment_plan(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)

        booking.payment_plan.cash_allowed = False
        booking.payment_plan.save(update_fields=["cash_allowed"])

        response = self.get_invoice_detail(invoice)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["cash_allowed"])

    def test_invoice_items_are_returned(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)

        InvoiceItem.objects.create(
            invoice=invoice,
            description="Tap repair",
            quantity=Decimal("1.00"),
            unit_price=Decimal("500.00"),
            discount_amount=Decimal("0.00"),
            tax_rate=Decimal("0.000"),
            tax_amount=Decimal("0.00"),
            service_amount=Decimal("500.00"),
            total_amount=Decimal("500.00"),
        )

        response = self.get_invoice_detail(invoice)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["items"]), 1)
        self.assertEqual(
            response.data["items"][0]["description"],
            "Tap repair",
        )
        self.assertEqual(
            response.data["items"][0]["total_amount"],
            "500.00",
        )
    def test_customer_can_download_their_issued_invoice_pdf(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)

        response = self.client.get(
            reverse("customer-invoice-pdf", args=[invoice.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn(".pdf", response["Content-Disposition"])

        content = b"".join(response.streaming_content)
        self.assertTrue(content.startswith(b"%PDF-"))

    def test_customer_cannot_download_another_customers_invoice(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)

        another_customer = make_user(
            self.customer.Role.CUSTOMER,
            "+919820000078",
        )
        self.as_user(another_customer)

        response = self.client.get(
            reverse("customer-invoice-pdf", args=[invoice.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_customer_cannot_download_draft_invoice(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)
        invoice.status = Invoice.Status.DRAFT
        invoice.save(update_fields=["status"])

        response = self.client.get(
            reverse("customer-invoice-pdf", args=[invoice.pk])
        )

        self.assertEqual(response.status_code, 404)

    def test_unauthenticated_user_cannot_download_invoice_pdf(self):
        booking = self.create_booking()
        invoice = self.create_invoice(booking)

        anonymous_client = APIClient()
        response = anonymous_client.get(
            reverse("customer-invoice-pdf", args=[invoice.pk])
        )

        self.assertEqual(response.status_code, 401)