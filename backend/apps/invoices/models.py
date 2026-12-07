from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class Invoice(models.Model):
    """Final financial document for a completed booking."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ISSUED = "issued", "Issued"
        VOID = "void", "Void"

    booking = models.OneToOneField(
        "bookings.Booking",
        on_delete=models.PROTECT,
        related_name="invoice",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    provider = models.ForeignKey(
        "providers.ProviderProfile",
        on_delete=models.PROTECT,
        related_name="invoices",
    )

    invoice_number = models.CharField(
        max_length=40,
        unique=True,
        null=True,
        blank=True,
    )

    # Customer and provider details are snapshots for historical accuracy.
    customer_name = models.CharField(max_length=150)
    customer_phone = models.CharField(max_length=20)
    customer_email = models.EmailField(blank=True)

    provider_name = models.CharField(max_length=150)
    provider_business_name = models.CharField(max_length=150, blank=True)

    service_subtotal = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    discount_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    # This is the commission basis before subtracting refunds.
    # It excludes separately identified taxes.
    approved_service_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    tax_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    issued_at = models.DateTimeField(null=True, blank=True)
    due_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


    class PaymentStatus(models.TextChoices):
        UNPAID = "unpaid", "Unpaid"
        PARTIALLY_PAID = "partially_paid", "Partially paid"
        PAID = "paid", "Paid"

    payment_status = models.CharField(
    max_length=20,
    choices=PaymentStatus.choices,
    default=PaymentStatus.UNPAID,
    db_index=True,
    )

    paid_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        db_table = "invoices"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["customer", "-created_at"]),
            models.Index(fields=["provider", "-created_at"]),
            models.Index(fields=["status", "-created_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(service_subtotal__gte=0),
                name="invoice_subtotal_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(discount_amount__gte=0),
                name="invoice_discount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(approved_service_amount__gte=0),
                name="invoice_service_amount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(tax_amount__gte=0),
                name="invoice_tax_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(total_amount__gte=0),
                name="invoice_total_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(discount_amount__lte=models.F("service_subtotal")),
                name="invoice_discount_within_subtotal",
            ),
            models.CheckConstraint(
                condition=Q(
                    approved_service_amount=(
                        models.F("service_subtotal") - models.F("discount_amount")
                    )
                ),
                name="invoice_approved_amount_matches",
            ),
            models.CheckConstraint(
                condition=Q(
                    total_amount=(
                        models.F("approved_service_amount") + models.F("tax_amount")
                    )
                ),
                name="invoice_total_matches_breakdown",
            ),
        ]

    def __str__(self):
        return self.invoice_number or f"Invoice for booking {self.booking_id}"


class InvoiceItem(models.Model):
    """A saved line item on a final invoice."""

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.PROTECT,
        related_name="items",
    )

    description = models.CharField(max_length=255)
    quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    unit_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))]
    )
    discount_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    # Tax is kept separate from service revenue.
    tax_rate = models.DecimalField(
        max_digits=6,
        decimal_places=3,
        default=0,
        validators=[MinValueValidator(Decimal("0.00"))]
    )
    tax_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(Decimal("0.00"))]
    )

    # Line total includes tax.
    service_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))]
    )
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "invoice_items"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="invoice_item_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0),
                name="invoice_item_price_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(discount_amount__gte=0),
                name="invoice_item_discount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(tax_rate__gte=0),
                name="invoice_item_tax_rate_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(tax_amount__gte=0),
                name="invoice_item_tax_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(service_amount__gte=0),
                name="invoice_item_service_amount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(total_amount__gte=0),
                name="invoice_item_total_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(
                    discount_amount__lte=(
                        models.F("quantity") * models.F("unit_price")
                    )
                ),
                name="invoice_item_discount_within_price",
            ),
            models.CheckConstraint(
                condition=Q(
                    service_amount=(
                        models.F("quantity") * models.F("unit_price")
                        - models.F("discount_amount")
                    )
                ),
                name="invoice_item_service_amount_matches",
            ),
            models.CheckConstraint(
                condition=Q(
                    total_amount=models.F("service_amount") + models.F("tax_amount")
                ),
                name="invoice_item_total_matches",
            ),
        ]

    def __str__(self):
        return f"{self.description} (invoice {self.invoice_id})"
