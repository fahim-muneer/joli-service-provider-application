
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

class CommissionRule(models.Model):
    """Global or service-specific commission configuration."""

    service = models.ForeignKey(
        "services.Service",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="commission_rules",
    )
    is_global = models.BooleanField(default=False)

    percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    effective_from = models.DateTimeField()
    effective_until = models.DateTimeField(null=True, blank=True)

    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_commission_rules",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "commission_rules"
        ordering = ["-effective_from", "-created_at"]
        indexes = [
            models.Index(fields=["service", "is_active", "effective_from"]),
            models.Index(fields=["is_global", "is_active", "effective_from"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(is_global=True, service__isnull=True)
                    | Q(is_global=False, service__isnull=False)
                ),
                name="commission_rule_scope_valid",
            ),
            models.CheckConstraint(
                condition=Q(percentage__gte=0) & Q(percentage__lte=100),
                name="commission_percentage_range",
            ),
            models.CheckConstraint(
                condition=(
                    Q(effective_until__isnull=True)
                    | Q(effective_until__gt=models.F("effective_from"))
                ),
                name="commission_rule_valid_period",
            ),
        ]

    def __str__(self):
        scope = "Global" if self.is_global else str(self.service)
        return f"{scope}: {self.percentage}%"


class ProviderEarning(models.Model):
    """Provider's financial entitlement from one final invoice."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        AVAILABLE = "available", "Available for payout"
        PARTIALLY_PAID = "partially_paid", "Partially paid"
        PAID = "paid", "Fully paid"
        ON_HOLD = "on_hold", "On hold"
        REVERSED = "reversed", "Reversed"

    invoice = models.OneToOneField(
        "invoices.Invoice",
        on_delete=models.PROTECT,
        related_name="provider_earning",
    )
    booking = models.ForeignKey(
        "bookings.Booking",
        on_delete=models.PROTECT,
        related_name="provider_earnings",
    )
    provider = models.ForeignKey(
        "providers.ProviderProfile",
        on_delete=models.PROTECT,
        related_name="earnings",
    )
    commission_rule = models.ForeignKey(
        CommissionRule,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="earnings",
    )

    # Historical financial snapshots.
    currency = models.CharField(max_length=3, default="INR")

    approved_service_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )
    excluded_tax_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )
    refunded_service_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

    commissionable_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )
    commission_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
    )
    commission_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )
    provider_net_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
    )

    # Actual amount successfully transferred to the provider.
    # Draft and processing payout allocations are not included here.
    paid_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )

        # Amount of provider entitlement settled through recovery deductions.
    # This is not money transferred to the provider.
    recovered_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
    )


    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    approved_at = models.DateTimeField(null=True, blank=True)
    available_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "provider_earnings"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["provider", "status"]),
            models.Index(fields=["provider", "-created_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(recovered_amount__gte=0),
                name="earning_recovered_amount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(approved_service_amount__gte=0),
                name="earning_approved_amount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(excluded_tax_amount__gte=0),
                name="earning_excluded_tax_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(refunded_service_amount__gte=0),
                name="earning_refund_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(
                    refunded_service_amount__lte=models.F("approved_service_amount")
                ),
                name="earning_refund_within_approved_amount",
            ),
            models.CheckConstraint(
                condition=Q(commissionable_amount__gte=0),
                name="earning_commissionable_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(commission_rate__gte=0)
                & Q(commission_rate__lte=100),
                name="earning_commission_rate_range",
            ),
            models.CheckConstraint(
                condition=Q(commission_amount__gte=0),
                name="earning_commission_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(provider_net_amount__gte=0),
                name="earning_provider_net_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(paid_amount__gte=0),
                name="earning_paid_amount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(
                    commissionable_amount=(
                        models.F("approved_service_amount")
                        - models.F("refunded_service_amount")
                    )
                ),
                name="earning_commissionable_matches",
            ),
            models.CheckConstraint(
                condition=Q(
                    provider_net_amount=(
                        models.F("commissionable_amount")
                        - models.F("commission_amount")
                    )
                ),
                name="earning_provider_net_matches",
            ),
        ]

    @property
    def remaining_payout_amount(self):
        """Entitlement not yet paid or settled through recovery."""
        return max(
            self.provider_net_amount
            - self.paid_amount
            - self.recovered_amount,
            Decimal("0.00"),
        )
    @property
    def recoverable_amount(self):
        """Amount recoverable when previous transfers exceed revised entitlement."""
        return max(
            self.paid_amount - self.provider_net_amount,
            Decimal("0.00"),
        )

    def __str__(self):
        return f"Earning {self.pk}: provider {self.provider_id}"


class ProviderPayout(models.Model):
    """An admin-managed transfer of funds to a provider."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PROCESSING = "processing", "Processing"
        PAID = "paid", "Paid"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    class Method(models.TextChoices):
        BANK_TRANSFER = "bank_transfer", "Bank transfer"
        UPI = "upi", "UPI"
        OTHER = "other", "Other"

    reference = models.CharField(
        max_length=40,
        unique=True,
        null=True,
        blank=True,
    )

    provider = models.ForeignKey(
        "providers.ProviderProfile",
        on_delete=models.PROTECT,
        related_name="payouts",
    )

    destination = models.ForeignKey(
        "providers.ProviderPayoutDestination",
        on_delete=models.PROTECT,
        related_name="payouts",
        null=True,
        blank=True,
    )


    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    currency = models.CharField(max_length=3, default="INR")

    method = models.CharField(
        max_length=20,
        choices=Method.choices,
    )
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )

    payment_reference = models.CharField(max_length=150, blank=True)
    transaction_note = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_provider_payouts",
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "provider_payouts"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["provider", "status"]),
            models.Index(fields=["created_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="provider_payout_amount_positive",
            ),
        ]

    def __str__(self):
        return f"Payout {self.reference or self.pk} ({self.status})"


class ProviderPayoutItem(models.Model):
    """Allocates part of a provider earning to a payout."""

    payout = models.ForeignKey(
        ProviderPayout,
        on_delete=models.PROTECT,
        related_name="items",
    )
    earning = models.ForeignKey(
        ProviderEarning,
        on_delete=models.PROTECT,
        related_name="payout_items",
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "provider_payout_items"
        constraints = [
            models.UniqueConstraint(
                fields=["payout", "earning"],
                name="uniq_earning_per_payout",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payout_item_amount_positive",
            ),
        ]

    def __str__(self):
        return f"{self.amount} from earning {self.earning_id}"



class ProviderPayoutRecoveryItem(models.Model):
    """
    Records an amount withheld from a successful provider payout
    to recover a previous refund-related provider debt.
    """

    payout = models.ForeignKey(
        ProviderPayout,
        on_delete=models.PROTECT,
        related_name="recovery_items",
    )
    debit_transaction = models.ForeignKey(
        "commissions.ProviderBalanceTransaction",
        on_delete=models.PROTECT,
        related_name="recovery_allocations",
    )
    earning = models.ForeignKey(
        ProviderEarning,
        on_delete=models.PROTECT,
        related_name="recovery_items",

    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "provider_payout_recovery_items"
        constraints = [
            models.UniqueConstraint(
                fields=["payout", "debit_transaction"],
                name="uniq_payout_recovery_debit",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payout_recovery_amount_positive",
            ),
        ]

    def __str__(self):
        return (
            f"Recovery {self.amount} from payout "
            f"{self.payout_id}"
        )


class ProviderBalanceTransaction(models.Model):
    """
    Immutable provider balance ledger.

    DEBIT: increases the provider's recoverable balance.
    CREDIT: reduces the provider's recoverable balance.
    """

    class Direction(models.TextChoices):
        DEBIT = "debit", "Debit"
        CREDIT = "credit", "Credit"

    provider = models.ForeignKey(
        "providers.ProviderProfile",
        on_delete=models.PROTECT,
        related_name="balance_transactions",
    )

    direction = models.CharField(
        max_length=10,
        choices=Direction.choices,
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    currency = models.CharField(max_length=3, default="INR")

    # A debit originates from one successfully processed refund.
    refund = models.OneToOneField(
        "payments.Refund",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="provider_balance_transaction",
    )

    # A credit originates from one payout recovery allocation.
    recovery_item = models.OneToOneField(
        "commissions.ProviderPayoutRecoveryItem",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="balance_transaction",
    )

    description = models.TextField(blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_provider_balance_transactions",
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "provider_balance_transactions"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["provider", "created_at"],
            ),
            models.Index(
                fields=["provider", "direction"],
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="provider_balance_transaction_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        direction="debit",
                        refund__isnull=False,
                        recovery_item__isnull=True,
                    )
                    | Q(
                        direction="credit",
                        refund__isnull=True,
                        recovery_item__isnull=False,
                    )
                ),
                name="provider_balance_transaction_source_valid",
            ),
        ]

    def __str__(self):
        return (
            f"{self.direction.upper()} {self.amount} "
            f"for provider {self.provider_id}"
        )
