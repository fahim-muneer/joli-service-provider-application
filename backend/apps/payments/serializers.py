from decimal import Decimal

from rest_framework import serializers

from .models import Payment, PaymentAttempt, Refund, PaymentPolicy


class PaymentSerializer(serializers.ModelSerializer):
    booking_reference = serializers.CharField(
        source="booking.reference",
        read_only=True,
    )
    customer_name = serializers.CharField(
        source="booking.customer.full_name",
        read_only=True,
    )
    customer_phone = serializers.CharField(
        source="booking.customer.phone",
        read_only=True,
    )

    class Meta:
        model = Payment
        fields = [
            "id",
            "booking",
            "booking_reference",
            "customer_name",
            "customer_phone",
            "purpose",
            "method",
            "amount",
            "currency",
            "status",
            "gateway_order_id",
            "gateway_payment_id",
            "cash_receipt_reference",
            "cash_confirmed_at",
            "captured_at",
            "created_at",
        ]
        read_only_fields = fields

class PaymentAttemptDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentAttempt
        fields = [
            "id",
            "attempt_number",
            "status",
            "gateway_order_id",
            "gateway_payment_id",
            "failure_reason",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class PaymentRefundDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = [
            "id",
            "amount",
            "service_amount",
            "tax_amount",
            "currency",
            "reason",
            "status",
            "gateway_refund_id",
            "created_at",
            "processed_at",
        ]
        read_only_fields = fields


class PaymentDetailSerializer(PaymentSerializer):
    attempts = PaymentAttemptDetailSerializer(many=True, read_only=True)
    refunds = PaymentRefundDetailSerializer(many=True, read_only=True)

    class Meta(PaymentSerializer.Meta):
        fields = PaymentSerializer.Meta.fields + [
            "plan",
            "failure_reason",
            "updated_at",
            "attempts",
            "refunds",
        ]
        read_only_fields = fields


class CashPaymentConfirmationSerializer(serializers.Serializer):
    receipt_reference = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=True,
        default="",
    )


class BalancePaymentCreateSerializer(serializers.Serializer):
    method = serializers.ChoiceField(
        choices=Payment.Method.choices,
    )

    def validate(self, attrs):
        if "amount" in self.initial_data:
            raise serializers.ValidationError({
                "amount": (
                    "Payment amount is calculated by the server "
                    "and must not be supplied."
                )
            })

        return attrs


class RefundRequestSerializer(serializers.Serializer):
    service_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0"),
    )
    tax_amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0"),
    )
    reason = serializers.CharField(
        max_length=2000,
        trim_whitespace=True,
    )

    def validate(self, attrs):
        total = attrs["service_amount"] + attrs["tax_amount"]

        if total <= 0:
            raise serializers.ValidationError(
                "The refund amount must be greater than zero."
            )

        if not attrs["reason"].strip():
            raise serializers.ValidationError(
                {"reason": "A refund reason is required."}
            )

        return attrs


class RefundSerializer(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = [
            "id",
            "payment",
            "amount",
            "service_amount",
            "tax_amount",
            "currency",
            "reason",
            "status",
            "idempotency_key",
            "created_at",
        ]
        read_only_fields = fields

class AdminPaymentPolicySerializer(serializers.ModelSerializer):
    service_name = serializers.CharField(
        source="service.name",
        read_only=True,
        default=None,
    )

    class Meta:
        model = PaymentPolicy
        fields = [
            "id",
            "service",
            "service_name",
            "is_global",
            "mode",
            "advance_percentage",
            "allow_cash",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        instance = self.instance

        # A policy's scope must remain stable after creation.
        if instance:
            if "service" in attrs and attrs["service"] != instance.service:
                raise serializers.ValidationError({
                    "service": "Create a new policy to change its service scope."
                })

            if (
                "is_global" in attrs
                and attrs["is_global"] != instance.is_global
            ):
                raise serializers.ValidationError({
                    "is_global": "A policy's scope cannot be changed after creation."
                })

        is_global = attrs.get(
            "is_global",
            instance.is_global if instance else False,
        )
        service = attrs.get(
            "service",
            instance.service if instance else None,
        )
        mode = attrs.get(
            "mode",
            instance.mode if instance else None,
        )
        advance_percentage = attrs.get(
            "advance_percentage",
            instance.advance_percentage if instance else Decimal("0"),
        )
        is_active = attrs.get(
            "is_active",
            instance.is_active if instance else True,
        )

        if is_global and service is not None:
            raise serializers.ValidationError({
                "service": "A global policy cannot be linked to a service."
            })

        if not is_global and service is None:
            raise serializers.ValidationError({
                "service": "Select a service for a service-specific policy."
            })

        if mode == PaymentPolicy.Mode.ADVANCE and advance_percentage <= 0:
            raise serializers.ValidationError({
                "advance_percentage": (
                    "An advance policy requires a percentage greater than zero."
                )
            })

        # A service can have only one policy, including inactive policies.
        if service is not None:
            existing_service_policy = PaymentPolicy.objects.filter(
                service=service,
            )

            if instance:
                existing_service_policy = existing_service_policy.exclude(
                    pk=instance.pk,
                )

            if existing_service_policy.exists():
                raise serializers.ValidationError({
                    "service": "A payment policy already exists for this service."
                })

        # Only one active global policy is allowed.
        if is_global and is_active:
            existing_global_policy = PaymentPolicy.objects.filter(
                is_global=True,
                is_active=True,
            )

            if instance:
                existing_global_policy = existing_global_policy.exclude(
                    pk=instance.pk,
                )

            if existing_global_policy.exists():
                raise serializers.ValidationError({
                    "is_global": "An active global payment policy already exists."
                })

        return attrs