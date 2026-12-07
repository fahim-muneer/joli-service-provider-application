from rest_framework import serializers

from .models import User
from apps.bookings.models import Booking


class AdminCustomerListSerializer(serializers.ModelSerializer):
    booking_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "full_name",
            "phone",
            "email",
            "is_active",
            "is_phone_verified",
            "is_email_verified",
            "suspended_at",
            "date_joined",
            "booking_count",
        ]
        read_only_fields = fields


class AdminCustomerBookingSerializer(serializers.ModelSerializer):
    class Meta:
        model = Booking
        fields = [
            "id",
            "reference",
            "service_name",
            "status",
            "payment_mode",
            "estimated_total",
            "currency",
            "scheduled_at",
            "created_at",
        ]
        read_only_fields = fields


class AdminCustomerDetailSerializer(AdminCustomerListSerializer):
    suspension_reason = serializers.CharField(read_only=True)
    bookings = serializers.SerializerMethodField()

    class Meta(AdminCustomerListSerializer.Meta):
        fields = AdminCustomerListSerializer.Meta.fields + [
            "suspension_reason",
            "bookings",
        ]
        read_only_fields = fields

    def get_bookings(self, obj):
        recent_bookings = obj.bookings.all()[:20]
        return AdminCustomerBookingSerializer(recent_bookings, many=True).data


class CustomerSuspendSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1000, allow_blank=False)

    def validate_reason(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("A suspension reason is required.")
        return value


class CustomerReinstateSerializer(serializers.Serializer):
    note = serializers.CharField(
        max_length=1000,
        required=False,
        allow_blank=True,
        default="",
    )
