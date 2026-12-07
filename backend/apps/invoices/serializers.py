from decimal import Decimal

from rest_framework import serializers

from apps.invoices.models import Invoice, InvoiceItem
from apps.payments.models import Payment, Refund


REFUNDABLE_PAYMENT_STATUSES = (
    Payment.Status.CAPTURED,
    Payment.Status.PARTIALLY_REFUNDED,
    Payment.Status.REFUNDED,
)


class InvoiceItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceItem
        fields = (
            "id",
            "description",
            "quantity",
            "unit_price",
            "discount_amount",
            "tax_rate",
            "tax_amount",
            "service_amount",
            "total_amount",
        )


class CustomerInvoiceSerializer(serializers.ModelSerializer):
    items = InvoiceItemSerializer(many=True, read_only=True)
    amount_paid = serializers.SerializerMethodField()
    outstanding_balance = serializers.SerializerMethodField()
    cash_allowed = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = (
            "id",
            "invoice_number",
            "booking",
            "status",
            "payment_status",
            "service_subtotal",
            "discount_amount",
            "approved_service_amount",
            "tax_amount",
            "total_amount",
            "currency",
            "issued_at",
            "due_at",
            "notes",
            "items",
            "amount_paid",
            "outstanding_balance",
            "cash_allowed",
            "paid_at",
            "created_at",
        )
        read_only_fields = fields

    def get_amount_paid(self, invoice):
        captured_total = Decimal("0.00")
        refunded_total = Decimal("0.00")

        payments = invoice.booking.payments.all()

        for payment in payments:
            if payment.status not in REFUNDABLE_PAYMENT_STATUSES:
                continue

            captured_total += payment.amount

            for refund in payment.refunds.all():
                if refund.status == Refund.Status.SUCCEEDED:
                    refunded_total += refund.amount

        return max(captured_total - refunded_total, Decimal("0.00"))

    def get_outstanding_balance(self, invoice):
        amount_paid = self.get_amount_paid(invoice)
        return max(invoice.total_amount - amount_paid, Decimal("0.00"))

    def get_cash_allowed(self, invoice):
        payment_plan = getattr(invoice.booking, "payment_plan", None)
        return bool(payment_plan and payment_plan.cash_allowed)
