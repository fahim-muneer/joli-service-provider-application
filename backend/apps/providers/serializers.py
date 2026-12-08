from decimal import Decimal

from django.utils import timezone
from rest_framework import serializers
from rest_framework.reverse import reverse

from apps.services.models import Service

from . import selectors
from .models import (
    ProviderArea,
    ProviderAvailability,
    ProviderDocument,
    ProviderPayoutDestination,
    ProviderProfile,
    ProviderService,
    ProviderStatusHistory,
)
from .validators import validate_document_file


# ------------------------- provider: profile -------------------------

class ProviderProfileSerializer(serializers.ModelSerializer):
    """The provider's own profile. Only the four profile fields can be edited;
    status, availability and review fields are read-only."""

    languages = serializers.ListField(
        child=serializers.CharField(max_length=30), max_length=10, required=False
    )
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    can_submit = serializers.SerializerMethodField()
    submission_blockers = serializers.SerializerMethodField()

    class Meta:
        model = ProviderProfile
        fields = [
            "id", "business_name", "bio", "experience_years", "languages",
            "full_name", "phone", "email",
            "approval_status", "rejection_reason", "is_available", "applied_at",
            "can_submit", "submission_blockers",
        ]
        read_only_fields = [
            "id", "approval_status", "rejection_reason", "is_available", "applied_at",
        ]

    def get_can_submit(self, obj):
        return selectors.can_submit(obj)

    def get_submission_blockers(self, obj):
        return selectors.submission_blockers(obj)


# ------------------------- documents -------------------------

class ProviderDocumentSerializer(serializers.ModelSerializer):
    """What a provider sees. The stored file is never exposed, only a
    permission-checked download_url."""

    file_route = "provider-document-file"
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = ProviderDocument
        fields = [
            "id", "document_type", "original_name", "status", "rejection_reason",
            "uploaded_at", "reviewed_at", "expires_at", "download_url",
        ]
        read_only_fields = fields

    def get_download_url(self, obj):
        return reverse(self.file_route, args=[obj.pk], request=self.context.get("request"))


class ProviderPayoutDestinationCreateSerializer(serializers.Serializer):
    method = serializers.ChoiceField(
        choices=ProviderPayoutDestination.Method.choices,
    )
    account_holder_name = serializers.CharField(
        max_length=150, required=False, allow_blank=True, trim_whitespace=True,
    )
    bank_name = serializers.CharField(
        max_length=150, required=False, allow_blank=True, trim_whitespace=True,
    )
    account_number = serializers.RegexField(
        regex=r"^[0-9]{8,18}$",
        required=False,
        max_length=18,
        trim_whitespace=True,
    )
    ifsc_code = serializers.RegexField(
        regex=r"^[A-Z]{4}0[A-Z0-9]{6}$",
        required=False,
        max_length=11,
        trim_whitespace=True,
    )
    upi_id = serializers.RegexField(
        regex=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,254}@[A-Za-z][A-Za-z0-9.-]{0,62}$",
        required=False,
        max_length=320,
        trim_whitespace=True,
    )

    def validate(self, attrs):
        method = attrs["method"]

        if method == ProviderPayoutDestination.Method.BANK_TRANSFER:
            required = (
                "account_holder_name",
                "bank_name",
                "account_number",
                "ifsc_code",
            )
            missing = [
                field for field in required
                if not attrs.get(field, "").strip()
            ]
            if missing:
                raise serializers.ValidationError({
                    field: "This field is required for bank transfers."
                    for field in missing
                })

            if attrs.get("upi_id"):
                raise serializers.ValidationError({
                    "upi_id": "Do not provide a UPI ID for bank transfers."
                })

            attrs["account_holder_name"] = attrs["account_holder_name"].strip()
            attrs["bank_name"] = attrs["bank_name"].strip()
            attrs["account_number"] = attrs["account_number"].strip()
            attrs["ifsc_code"] = attrs["ifsc_code"].strip().upper()

        elif method == ProviderPayoutDestination.Method.UPI:
            if not attrs.get("upi_id", "").strip():
                raise serializers.ValidationError({
                    "upi_id": "A UPI ID is required."
                })

            bank_fields = (
                "account_holder_name",
                "bank_name",
                "account_number",
                "ifsc_code",
            )
            if any(attrs.get(field) for field in bank_fields):
                raise serializers.ValidationError({
                    "method": "Do not provide bank details for UPI."
                })

            attrs["upi_id"] = attrs["upi_id"].strip()

        return attrs



class ProviderPayoutDestinationSerializer(serializers.ModelSerializer):
    """Provider-facing serializer. Never exposes unmasked payout details."""

    masked_account_number = serializers.SerializerMethodField()
    masked_upi_id = serializers.SerializerMethodField()

    class Meta:
        model = ProviderPayoutDestination
        fields = [
            "id",
            "method",
            "status",
            "account_holder_name",
            "bank_name",
            "masked_account_number",
            "ifsc_code",
            "masked_upi_id",
            "rejection_reason",
            "submitted_at",
            "reviewed_at",
        ]
        read_only_fields = fields

    def get_masked_account_number(self, obj):
        account_number = obj.get_account_number()
        if not account_number:
            return ""
        return f"••••{account_number[-4:]}"

    def get_masked_upi_id(self, obj):
        upi_id = obj.get_upi_id()
        if not upi_id:
            return ""

        if "@" not in upi_id:
            return "***"

        username, handle = upi_id.split("@", 1)

        if not username:
            return f"***@{handle}"

        return f"{username[0]}***@{handle}"


class AdminPayoutDestinationListSerializer(
    ProviderPayoutDestinationSerializer
):
    """Admin list serializer. Payout details remain masked."""

    provider_id = serializers.IntegerField(read_only=True)
    provider_name = serializers.CharField(
        source="provider.user.full_name",
        read_only=True,
    )

    class Meta(ProviderPayoutDestinationSerializer.Meta):
        fields = ProviderPayoutDestinationSerializer.Meta.fields + [
            "provider_id",
            "provider_name",
        ]


class AdminPayoutDestinationDetailSerializer(
    AdminPayoutDestinationListSerializer
):
    """Admin detail serializer. Full payout details are admin-only."""

    account_number = serializers.SerializerMethodField()
    upi_id = serializers.SerializerMethodField()
    reviewed_by_name = serializers.CharField(
        source="reviewed_by.full_name",
        read_only=True,
        allow_null=True,
    )

    class Meta(AdminPayoutDestinationListSerializer.Meta):
        fields = AdminPayoutDestinationListSerializer.Meta.fields + [
            "account_number",
            "upi_id",
            "reviewed_by_name",
        ]

    def get_account_number(self, obj):
        return obj.get_account_number()

    def get_upi_id(self, obj):
        return obj.get_upi_id()


class PayoutDestinationReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(
        choices=[
            ("approved", "Approve"),
            ("rejected", "Reject"),
        ]
    )
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=1000,
        default="",
    )

    def validate(self, attrs):
        if (
            attrs["decision"] == "rejected"
            and not attrs.get("reason", "").strip()
        ):
            raise serializers.ValidationError({
                "reason": "A rejection reason is required."
            })

        attrs["reason"] = attrs.get("reason", "").strip()
        return attrs

class AdminProviderDocumentSerializer(ProviderDocumentSerializer):
    file_route = "admin-provider-document-file"

    class Meta(ProviderDocumentSerializer.Meta):
        fields = ProviderDocumentSerializer.Meta.fields + ["admin_remark"]
        read_only_fields = fields


class ProviderDocumentUploadSerializer(serializers.Serializer):
    document_type = serializers.ChoiceField(choices=ProviderDocument.DocumentType.choices)
    file = serializers.FileField(validators=[validate_document_file])
    expires_at = serializers.DateField(required=False, allow_null=True)

    def validate_expires_at(self, value):
        if value and value < timezone.localdate():
            raise serializers.ValidationError("This document has already expired.")
        return value


# ------------------------- services offered -------------------------

class ProviderServiceSerializer(serializers.ModelSerializer):
    service_name = serializers.CharField(source="service.name", read_only=True)
    category_name = serializers.CharField(source="service.category.name", read_only=True)
    base_price = serializers.DecimalField(
        source="service.base_price", max_digits=10, decimal_places=2, read_only=True
    )

    class Meta:
        model = ProviderService
        fields = [
            "id", "service", "service_name", "category_name", "base_price",
            "custom_price", "pricing_type", "estimated_duration_minutes", "is_active",
        ]
        read_only_fields = fields


class ProviderServiceCreateSerializer(serializers.Serializer):
    service = serializers.PrimaryKeyRelatedField(queryset=Service.objects.select_related("category"))
    custom_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), required=False
    )
    pricing_type = serializers.ChoiceField(choices=Service.PricingType.choices, required=False)
    estimated_duration_minutes = serializers.IntegerField(min_value=1, required=False)


class ProviderServiceUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProviderService
        fields = ["custom_price", "pricing_type", "estimated_duration_minutes", "is_active"]
        extra_kwargs = {
            "custom_price": {"min_value": Decimal("0")},
            "estimated_duration_minutes": {"min_value": 1},
        }


# ------------------------- areas covered -------------------------

class ProviderAreaSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="area_id", read_only=True)
    name = serializers.CharField(source="area.name", read_only=True)
    pincode = serializers.CharField(source="area.pincode", read_only=True)
    city = serializers.IntegerField(source="area.city_id", read_only=True)
    city_name = serializers.CharField(source="area.city.name", read_only=True)

    class Meta:
        model = ProviderArea
        fields = ["id", "name", "pincode", "city", "city_name"]
        read_only_fields = fields


class ProviderAreasUpdateSerializer(serializers.Serializer):
    areas = serializers.ListField(
        child=serializers.IntegerField(min_value=1), max_length=200, allow_empty=True
    )


# ------------------------- admin portal -------------------------

class StatusHistorySerializer(serializers.ModelSerializer):
    changed_by_name = serializers.CharField(source="changed_by.full_name", read_only=True, default=None)

    class Meta:
        model = ProviderStatusHistory
        fields = [
            "id", "from_status", "to_status", "reason", "internal_note",
            "changed_by_name", "changed_at",
        ]
        read_only_fields = fields


class AdminProviderListSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)
    documents_count = serializers.IntegerField(read_only=True)
    pending_documents_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = ProviderProfile
        fields = [
            "id", "full_name", "phone", "email", "business_name",
            "approval_status", "applied_at", "documents_count", "pending_documents_count",
        ]
        read_only_fields = fields


class AdminProviderDetailSerializer(ProviderProfileSerializer):
    documents = AdminProviderDocumentSerializer(many=True, read_only=True)
    services = ProviderServiceSerializer(source="provider_services", many=True, read_only=True)
    areas = ProviderAreaSerializer(source="service_areas", many=True, read_only=True)
    status_history = StatusHistorySerializer(many=True, read_only=True)
    reviewed_by_name = serializers.CharField(source="reviewed_by.full_name", read_only=True, default=None)

    class Meta(ProviderProfileSerializer.Meta):
        fields = ProviderProfileSerializer.Meta.fields + [
            "internal_admin_note", "reviewed_by_name", "reviewed_at",
            "documents", "services", "areas", "status_history",
        ]
        read_only_fields = fields


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1000)


class NoteSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


class DocumentReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["approved", "rejected"])
    reason = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")
    remark = serializers.CharField(max_length=1000, required=False, allow_blank=True, default="")


# ------------------------- availability -------------------------

class AvailabilityWindowSerializer(serializers.ModelSerializer):
    date = serializers.DateField(source="available_date", read_only=True)

    class Meta:
        model = ProviderAvailability
        fields = ["id", "date", "start_time", "end_time", "is_available"]
        read_only_fields = fields


class AvailabilityCreateSerializer(serializers.Serializer):
    """Send `date` (one day) or `dates` (up to 62 days) with the same hours."""

    date = serializers.DateField(required=False)
    dates = serializers.ListField(
        child=serializers.DateField(), min_length=1, max_length=62, required=False
    )
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    is_available = serializers.BooleanField(default=True)

    def validate(self, attrs):
        has_one, has_many = "date" in attrs, "dates" in attrs
        if has_one == has_many:
            raise serializers.ValidationError("Send exactly one of: date, dates.")
        if has_one:
            attrs["dates"] = [attrs.pop("date")]
        return attrs


class AvailabilityUpdateSerializer(serializers.Serializer):
    start_time = serializers.TimeField(required=False)
    end_time = serializers.TimeField(required=False)
    is_available = serializers.BooleanField(required=False)


class OnlineToggleSerializer(serializers.Serializer):
    is_available = serializers.BooleanField()


# ------------------------- public (customer-facing) -------------------------

def _display_name(provider):
    return provider.business_name or provider.user.full_name


class PublicProviderOfferSerializer(serializers.ModelSerializer):
    """One provider's offer for one service. No phone or email is ever exposed."""

    provider = serializers.IntegerField(source="provider_id", read_only=True)
    display_name = serializers.SerializerMethodField()
    bio = serializers.CharField(source="provider.bio", read_only=True)
    experience_years = serializers.IntegerField(source="provider.experience_years", read_only=True)
    languages = serializers.ListField(source="provider.languages", read_only=True)
    is_online = serializers.BooleanField(source="provider.is_available", read_only=True)
    price = serializers.DecimalField(
        source="custom_price", max_digits=10, decimal_places=2, read_only=True
    )

    class Meta:
        model = ProviderService
        fields = [
            "id", "provider", "display_name", "bio", "experience_years", "languages",
            "is_online", "price", "pricing_type", "estimated_duration_minutes",
        ]
        read_only_fields = fields

    def get_display_name(self, obj):
        return _display_name(obj.provider)


class PublicProviderServiceSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="service.name", read_only=True)
    category_name = serializers.CharField(source="service.category.name", read_only=True)
    price = serializers.DecimalField(
        source="custom_price", max_digits=10, decimal_places=2, read_only=True
    )

    class Meta:
        model = ProviderService
        fields = ["id", "service", "name", "category_name", "price", "pricing_type", "estimated_duration_minutes"]
        read_only_fields = fields


class PublicProviderSerializer(serializers.ModelSerializer):
    display_name = serializers.SerializerMethodField()
    is_online = serializers.BooleanField(source="is_available", read_only=True)
    services = PublicProviderServiceSerializer(source="live_services", many=True, read_only=True)
    areas = ProviderAreaSerializer(source="live_areas", many=True, read_only=True)

    class Meta:
        model = ProviderProfile
        fields = [
            "id", "display_name", "bio", "experience_years", "languages",
            "is_online", "services", "areas",
        ]
        read_only_fields = fields

    def get_display_name(self, obj):
        return _display_name(obj)
