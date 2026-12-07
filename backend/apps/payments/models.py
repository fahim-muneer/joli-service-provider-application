from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class PaymentPolicy(models.Model):
    """Global or service-specific payment rules."""

    class Mode(models.TextChoices):
        POST_SERVICE = "post_service", "Pay after service"
        ADVANCE = "advance", "Advance and remaining balance"
        FULL_UPFRONT = "full_upfront", "Full payment upfront"

    service = models.OneToOneField(
        "services.Service",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="payment_policy",
    )
    is_global = models.BooleanField(default=False)
    mode = models.CharField(max_length=20, choices=Mode.choices)
    advance_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    allow_cash = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payment_policies"
        constraints = [
            models.UniqueConstraint(
                fields=["is_global"],
                condition=Q(is_global=True),
                name="uniq_global_payment_policy",
            ),
            models.CheckConstraint(
                condition=(
                    Q(is_global=True, service__isnull=True)
                    | Q(is_global=False, service__isnull=False)
                ),
                name="payment_policy_scope_valid",
            ),
            models.CheckConstraint(
                condition=Q(advance_percentage__gte=0)
                & Q(advance_percentage__lte=100),
                name="payment_policy_advance_range",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(mode="advance")
                    | Q(advance_percentage__gt=0)
                ),
                name="advance_policy_requires_percentage",
            ),
        ]

    def __str__(self):
        scope = "Global" if self.is_global else str(self.service)
        return f"{scope}: {self.get_mode_display()}"


class BookingPaymentPlan(models.Model):
    """Immutable payment-rule snapshot agreed for a booking."""

    booking = models.OneToOneField(
        "bookings.Booking",
        on_delete=models.PROTECT,
        related_name="payment_plan",
    )
    policy = models.ForeignKey(
        PaymentPolicy,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="booking_plans",
    )

    mode = models.CharField(
        max_length=20,
        choices=PaymentPolicy.Mode.choices,
    )
    advance_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
    )
    estimated_amount = models.DecimalField(max_digits=12, decimal_places=2)
    required_advance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    estimated_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    currency = models.CharField(max_length=3, default="INR")
    cash_allowed = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "booking_payment_plans"
        constraints = [
            models.CheckConstraint(
                condition=Q(estimated_amount__gte=0),
                name="payment_plan_estimated_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(required_advance__gte=0),
                name="payment_plan_advance_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(estimated_balance__gte=0),
                name="payment_plan_balance_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(required_advance__lte=models.F("estimated_amount")),
                name="payment_plan_advance_within_total",
            ),
            models.CheckConstraint(
                condition=Q(advance_percentage__gte=0)
                & Q(advance_percentage__lte=100),
                name="payment_plan_percentage_range",
            ),
        ]

    def __str__(self):
        return f"Payment plan for booking {self.booking_id}"


class Payment(models.Model):
    """One payment transaction or installment for a booking."""

    class Purpose(models.TextChoices):
        ADVANCE = "advance", "Advance"
        FULL = "full", "Full payment"
        BALANCE = "balance", "Remaining balance"

    class Method(models.TextChoices):
        RAZORPAY = "razorpay", "Razorpay"
        CASH = "cash", "Cash received by admin"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        AUTHORIZED = "authorized", "Authorized"
        CAPTURED = "captured", "Captured"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        PARTIALLY_REFUNDED = "partially_refunded", "Partially refunded"
        REFUNDED = "refunded", "Refunded"

    booking = models.ForeignKey(
        "bookings.Booking",
        on_delete=models.PROTECT,
        related_name="payments",
    )
    plan = models.ForeignKey(
        BookingPaymentPlan,
        on_delete=models.PROTECT,
        related_name="payments",
    )

    purpose = models.CharField(max_length=10, choices=Purpose.choices)
    method = models.CharField(max_length=12, choices=Method.choices)
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    # Razorpay identifiers. Never store secret keys here.
    gateway_order_id = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        unique=True,
    )
    gateway_payment_id = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        unique=True,
    )

    # A client-generated or server-generated idempotency key.
    idempotency_key = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        unique=True,
    )

    # Cash is not successful until an admin confirms receipt.
    cash_confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="confirmed_cash_payments",
    )
    cash_confirmed_at = models.DateTimeField(null=True, blank=True)
    cash_receipt_reference = models.CharField(max_length=100, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_payments",
    )
    captured_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payments"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["booking", "status"]),
            models.Index(fields=["method", "status"]),
            models.Index(fields=["created_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payment_amount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(method="cash", status="captured")
                    | (
                        Q(cash_confirmed_by__isnull=False)
                        & Q(cash_confirmed_at__isnull=False)
                    )
                ),
                name="cash_capture_requires_admin_confirmation",
            ),
        ]

    def __str__(self):
        return f"Payment {self.pk}: booking {self.booking_id} ({self.status})"


class PaymentAttempt(models.Model):
    """One attempt to complete an online payment."""

    class Status(models.TextChoices):
        CREATED = "created", "Created"
        AUTHORIZED = "authorized", "Authorized"
        CAPTURED = "captured", "Captured"
        FAILED = "failed", "Failed"

    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        related_name="attempts",
    )
    attempt_number = models.PositiveSmallIntegerField()

    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.CREATED,
    )
    gateway_order_id = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        unique=True,
    )
    gateway_payment_id = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        unique=True,
    )

    failure_reason = models.TextField(blank=True)
    gateway_response = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payment_attempts"
        ordering = ["attempt_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["payment", "attempt_number"],
                name="uniq_payment_attempt_number",
            ),
        ]

    def __str__(self):
        return f"Attempt {self.attempt_number} for payment {self.payment_id}"


class Refund(models.Model):
    """A refund request against a captured payment."""

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        PROCESSING = "processing", "Processing"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        related_name="refunds",
    )
    idempotency_key = models.CharField(
        max_length=100,
        unique=True,
        null=True,
        blank=True,
    )
    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    service_amount = models.DecimalField(
    max_digits=12,
    decimal_places=2,
    default=0,
    )

    tax_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    currency = models.CharField(max_length=3, default="INR")
    reason = models.TextField()
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.REQUESTED,
        db_index=True,
    )

    gateway_refund_id = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        unique=True,
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="requested_refunds",
    )
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="processed_refunds",
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    gateway_response = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payment_refunds"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="refund_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(service_amount__gte=0),
                name="refund_service_amount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(tax_amount__gte=0),
                name="refund_tax_amount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(
                    amount=models.F("service_amount") + models.F("tax_amount")
                ),
                name="refund_allocation_matches_total",
            ),
                    ]

    def __str__(self):
        return f"Refund {self.pk} for payment {self.payment_id} ({self.status})"


class WebhookEvent(models.Model):
    """Persist Razorpay webhook events to support safe, idempotent processing."""

    event_id = models.CharField(max_length=150, unique=True)
    event_type = models.CharField(max_length=100, db_index=True)
    payload = models.JSONField(default=dict)

    signature_verified = models.BooleanField(default=False)
    processed = models.BooleanField(default=False, db_index=True)
    processing_error = models.TextField(blank=True)

    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payment_webhook_events"
        ordering = ["-received_at"]

    def __str__(self):
        return f"{self.event_type}: {self.event_id}"
