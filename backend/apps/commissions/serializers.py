
from rest_framework import serializers

from decimal import Decimal

from apps.commissions.models import (
    ProviderPayout,
    ProviderPayoutItem,
    ProviderPayoutRecoveryItem,
    CommissionRule,
    ProviderEarning,
    ProviderBalanceTransaction,
)

class EarningAllocationInputSerializer(serializers.Serializer):
    earning_id = serializers.IntegerField(min_value=1)
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )


class RecoveryAllocationInputSerializer(serializers.Serializer):
    debit_transaction_id = serializers.IntegerField(min_value=1)
    earning_id = serializers.IntegerField(min_value=1)
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )


class ProviderPayoutCreateSerializer(serializers.Serializer):
    provider_id = serializers.IntegerField(min_value=1)

    currency = serializers.RegexField(
        regex=r"^[A-Za-z]{3}$",
        max_length=3,
    )

    method = serializers.ChoiceField(
        choices=ProviderPayout.Method.choices,
    )

    earning_allocations = EarningAllocationInputSerializer(
        many=True,
        allow_empty=False,
    )

    recovery_allocations = RecoveryAllocationInputSerializer(
        many=True,
        required=False,
        default=list,
    )

    transaction_note = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
    )
    def validate_method(self, value):
        if value not in (
            ProviderPayout.Method.BANK_TRANSFER,
            ProviderPayout.Method.UPI,
        ):
            raise serializers.ValidationError(
                "Only bank transfer and UPI payouts are supported."
            )
        return value

class ProviderPayoutItemSerializer(serializers.ModelSerializer):
    earning_id = serializers.IntegerField(
        source="earning.pk",
        read_only=True,
    )
    earning_status = serializers.CharField(
        source="earning.status",
        read_only=True,
    )
    earning_provider_net_amount = serializers.DecimalField(
        source="earning.provider_net_amount",
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )
    earning_remaining_payout_amount = serializers.DecimalField(
        source="earning.remaining_payout_amount",
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )
    booking_id = serializers.IntegerField(
        source="earning.booking_id",
        read_only=True,
    )
    invoice_id = serializers.IntegerField(
        source="earning.invoice_id",
        read_only=True,
    )

    class Meta:
        model = ProviderPayoutItem
        fields = [
            "id",
            "earning_id",
            "booking_id",
            "invoice_id",
            "amount",
            "earning_status",
            "earning_provider_net_amount",
            "earning_remaining_payout_amount",
            "created_at",
        ]
        read_only_fields = fields


class ProviderPayoutRecoveryItemSerializer(
    serializers.ModelSerializer
):
    debit_transaction_id = serializers.IntegerField(
        source="debit_transaction.pk",
        read_only=True,
    )
    debit_amount = serializers.DecimalField(
        source="debit_transaction.amount",
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )
    earning_id = serializers.IntegerField(
        source="earning.pk",
        read_only=True,
    )

    class Meta:
        model = ProviderPayoutRecoveryItem
        fields = [
            "id",
            "debit_transaction_id",
            "debit_amount",
            "earning_id",
            "amount",
            "created_at",
        ]
        read_only_fields = fields


class ProviderPayoutSerializer(serializers.ModelSerializer):
    provider_id = serializers.IntegerField(
        source="provider.pk",
        read_only=True,
    )
    provider_approval_status = serializers.CharField(
        source="provider.approval_status",
        read_only=True,
    )
    created_by_id = serializers.IntegerField(
        read_only=True,
        allow_null=True,
    )

    items = ProviderPayoutItemSerializer(
        many=True,
        read_only=True,
    )

    recovery_items = ProviderPayoutRecoveryItemSerializer(
        many=True,
        read_only=True,
    )
    destination_id = serializers.IntegerField(
    read_only=True,
    allow_null=True,
    )

    class Meta:
        model = ProviderPayout
        fields = [
            "id",
            "reference",
            "provider_id",
            "destination_id",
            "provider_approval_status",
            "amount",
            "currency",
            "method",
            "status",
            "payment_reference",
            "transaction_note",
            "failure_reason",
            "created_by_id",
            "processed_at",
            "created_at",
            "updated_at",
            "items",
            "recovery_items",
        ]
        read_only_fields = fields
class ProviderPayoutConfirmSerializer(serializers.Serializer):
    payment_reference = serializers.CharField(
        max_length=150,
        trim_whitespace=True,
        allow_blank=False,
    )

    confirmed = serializers.BooleanField(
        required=True,
    )

    def validate_confirmed(self, value):
        if value is not True:
            raise serializers.ValidationError(
                "Explicit payment confirmation is required."
            )
        return value


class ProviderPayoutFailSerializer(serializers.Serializer):
    failure_reason = serializers.CharField(
        max_length=5000,
        trim_whitespace=True,
        allow_blank=False,
    )



class AdminCommissionRuleSerializer(serializers.ModelSerializer):
    service_name = serializers.CharField(
        source="service.name",
        read_only=True,
        default=None,
    )
    created_by_name = serializers.CharField(
        source="created_by.full_name",
        read_only=True,
        default=None,
    )

    class Meta:
        model = CommissionRule
        fields = [
            "id",
            "service",
            "service_name",
            "is_global",
            "percentage",
            "effective_from",
            "effective_until",
            "is_active",
            "notes",
            "created_by",
            "created_by_name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "created_by_name",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        is_global = attrs.get("is_global", False)
        service = attrs.get("service")

        if is_global and service is not None:
            raise serializers.ValidationError({
                "service": "A global rule cannot be linked to a service."
            })

        if not is_global and service is None:
            raise serializers.ValidationError({
                "service": "Select a service for a service-specific rule."
            })

        effective_from = attrs.get("effective_from")
        effective_until = attrs.get("effective_until")

        if (
            effective_from
            and effective_until
            and effective_until <= effective_from
        ):
            raise serializers.ValidationError({
                "effective_until": (
                    "The end date must be later than the start date."
                )
            })

        return attrs

class ProviderPaymentEarningSerializer(serializers.ModelSerializer):
    remaining_payout_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        read_only=True,
    )

    class Meta:
        model = ProviderEarning
        fields = [
            "id",
            "booking_id",
            "invoice_id",
            "currency",
            "approved_service_amount",
            "excluded_tax_amount",
            "refunded_service_amount",
            "commissionable_amount",
            "commission_rate",
            "commission_amount",
            "provider_net_amount",
            "paid_amount",
            "recovered_amount",
            "remaining_payout_amount",
            "status",
            "approved_at",
            "available_at",
            "created_at",
        ]
        read_only_fields = fields


class ProviderPaymentPayoutSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProviderPayout
        fields = [
            "id",
            "reference",
            "amount",
            "currency",
            "method",
            "status",
            "payment_reference",
            "processed_at",
            "created_at",
        ]
        read_only_fields = fields


class ProviderBalanceTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProviderBalanceTransaction
        fields = [
            "id",
            "direction",
            "amount",
            "currency",
            "description",
            "created_at",
        ]
        read_only_fields = fields