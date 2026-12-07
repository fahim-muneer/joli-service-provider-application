
from django.db import transaction
from rest_framework import serializers

from apps.bookings.models import Booking

from .models import Review


class ReviewCreateSerializer(serializers.ModelSerializer):
    booking_id = serializers.IntegerField(write_only=True)

    class Meta:
        model = Review
        fields = ["booking_id", "rating", "comment"]

    def validate_rating(self, value):
        if not 1 <= value <= 5:
            raise serializers.ValidationError(
                "Rating must be between 1 and 5."
            )
        return value

    def validate_comment(self, value):
        return value.strip()

    @transaction.atomic
    def create(self, validated_data):
        request = self.context["request"]
        booking_id = validated_data.pop("booking_id")

        try:
            booking = (
                Booking.objects.select_for_update(of=("self",))
                .select_related("assigned_provider", "service")
                .get(pk=booking_id, customer=request.user)
            )
        except Booking.DoesNotExist:
            raise serializers.ValidationError({
                "booking_id": "Booking not found."
            })

        if (
            booking.status != Booking.Status.COMPLETED
            or not booking.completed_at
        ):
            raise serializers.ValidationError({
                "booking_id": (
                    "You can review a booking only after it is completed."
                )
            })

        if booking.assigned_provider_id is None:
            raise serializers.ValidationError({
                "booking_id": (
                    "This booking does not have an assigned provider."
                )
            })

        if Review.objects.filter(booking=booking).exists():
            raise serializers.ValidationError({
                "booking_id": "You have already reviewed this booking."
            })

        return Review.objects.create(
            booking=booking,
            customer=request.user,
            provider=booking.assigned_provider,
            service=booking.service,
            **validated_data,
        )


class ReviewReadSerializer(serializers.ModelSerializer):
    booking_reference = serializers.CharField(
        source="booking.reference",
        read_only=True,
    )
    customer_name = serializers.CharField(
        source="customer.full_name",
        read_only=True,
    )
    provider_name = serializers.SerializerMethodField()
    service_name = serializers.CharField(
        source="service.name",
        read_only=True,
    )

    class Meta:
        model = Review
        fields = [
            "id",
            "booking",
            "booking_reference",
            "customer_name",
            "provider",
            "provider_name",
            "service",
            "service_name",
            "rating",
            "comment",
            "created_at",
        ]
        read_only_fields = fields

    def get_provider_name(self, obj):
        return (
            obj.provider.business_name
            or obj.provider.user.full_name
        )


class AdminReviewReadSerializer(ReviewReadSerializer):
    class Meta(ReviewReadSerializer.Meta):
        fields = ReviewReadSerializer.Meta.fields + [
            "is_visible",
            "moderated_by",
            "moderated_at",
            "moderation_note",
        ]


class ReviewModerationSerializer(serializers.Serializer):
    is_visible = serializers.BooleanField()
    moderation_note = serializers.CharField(
        max_length=500,
        required=False,
        allow_blank=True,
        default="",
    )


class PublicReviewReadSerializer(serializers.ModelSerializer):
    customer_name = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = [
            "id",
            "customer_name",
            "rating",
            "comment",
            "created_at",
        ]
        read_only_fields = fields

    def get_customer_name(self, obj):
        # Expose only the customer's first name publicly.
        full_name = (obj.customer.full_name or "").strip()
        return full_name.split()[0] if full_name else "Customer"
