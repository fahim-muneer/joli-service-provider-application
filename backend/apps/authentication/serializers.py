from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import exceptions, serializers
from rest_framework.validators import UniqueValidator
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.users.utils import normalize_phone

from . import services

User = get_user_model()


class PhoneField(serializers.CharField):
    """Normalizes to +91XXXXXXXXXX *before* validators run, so the unique check
    compares like with like ('98765 43210' and '+919876543210' are the same)."""

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        try:
            return normalize_phone(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))


class EmailAddressField(serializers.EmailField):
    """Strips and lowercases *before* validators run, so format and uniqueness
    checks see the same value that gets stored."""

    def to_internal_value(self, data):
        return super().to_internal_value(data).strip().lower()


def unique_email_validator():
    return UniqueValidator(
        queryset=User.objects.all(),
        lookup="iexact",
        message="A user with this email already exists.",
    )

class RegistrationEmailOTPRequestSerializer(serializers.Serializer):
    email = EmailAddressField(
        required=True,
        allow_null=False,
        allow_blank=False,
        max_length=254,
    )


class RegistrationSerializer(serializers.ModelSerializer):
    """Customer/provider registration after email OTP verification."""

    phone = PhoneField(
        validators=[
            UniqueValidator(
                queryset=User.objects.all(),
                message="A user with this phone number already exists.",
            )
        ]
    )
    email = EmailAddressField(
        required=True,
        allow_null=False,
        allow_blank=False,
        max_length=254,
        validators=[unique_email_validator()],
    )
    otp = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        min_length=6,
        max_length=6,
    )
    password = serializers.CharField(
        write_only=True,
        validators=[validate_password],
    )
    password_confirm = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "full_name",
            "email",
            "role",
            "is_phone_verified",
            "is_email_verified",
            "otp",
            "password",
            "password_confirm",
        ]
        read_only_fields = [
            "id",
            "role",
            "is_phone_verified",
            "is_email_verified",
        ]

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError(
                {"password_confirm": "Passwords do not match."}
            )

        return attrs

    def create(self, validated_data):
        validated_data.pop("password_confirm")
        otp = validated_data.pop("otp")
        email = validated_data.pop("email")
        role = validated_data.pop("role")

        return services.complete_email_registration(
            email=email,
            otp=otp,
            role=role,
            **validated_data,
        )


class ProviderRegistrationSerializer(RegistrationSerializer):
    business_name = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        max_length=150,
    )

    class Meta(RegistrationSerializer.Meta):
        fields = RegistrationSerializer.Meta.fields + ["business_name"]
class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "full_name",
            "email",
            "role",
            "is_phone_verified",
            "is_email_verified",
            "date_joined",
        ]
        read_only_fields = fields


class LoginSerializer(TokenObtainPairSerializer):
    """POST {"phone", "password", "portal"?}.

    `portal` is optional: each frontend sends its own name ("customer",
    "provider" or "admin") so an account can only sign in on its own app."""

    portal = serializers.ChoiceField(
        choices=["customer", "provider", "admin"], required=False, write_only=True
    )

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role
        token["full_name"] = user.full_name
        return token

    def validate(self, attrs):
        portal = attrs.get("portal")
        try:  # so "98765 43210" logs in the same account as "+919876543210"
            attrs[self.username_field] = normalize_phone(attrs.get(self.username_field))
        except ValueError:
            pass  # authenticate() below will fail with the normal 401
        data = super().validate(attrs)  # raises 401 for bad credentials/inactive users
        if portal and self.user.role != portal:
            raise exceptions.PermissionDenied(
                "This account cannot sign in on this portal."
            )
        data["user"] = ProfileSerializer(self.user).data
        return data


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class PasswordResetRequestSerializer(serializers.Serializer):
    email = EmailAddressField(
        required=True,
        allow_blank=False,
        allow_null=False,
        max_length=254,
    )


class PasswordResetConfirmSerializer(serializers.Serializer):
    email = EmailAddressField(
        required=True,
        allow_blank=False,
        allow_null=False,
        max_length=254,
    )
    otp = serializers.RegexField(
        regex=r"^\d{6}$",
        write_only=True,
        error_messages={
            "invalid": "Enter a valid six-digit verification code."
        },
    )
    new_password = serializers.CharField(write_only=True)
    new_password_confirm = serializers.CharField(write_only=True)

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError(
                {"new_password_confirm": "Passwords do not match."}
            )
        return attrs


class EmailVerificationConfirmSerializer(serializers.Serializer):
    otp = serializers.RegexField(
        regex=r"^\d{6}$",
        write_only=True,
        error_messages={
            "invalid": "Enter a valid six-digit verification code."
        },
    )


class _StrictRequestSerializer(serializers.Serializer):
    """Reject unexpected fields instead of silently ignoring them."""

    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown_fields = set(data) - set(self.fields)
            if unknown_fields:
                raise serializers.ValidationError({
                    field: "This field is not allowed."
                    for field in sorted(unknown_fields)
                })
        return super().to_internal_value(data)


class ChangePhoneRequestSerializer(_StrictRequestSerializer):
    new_phone = PhoneField(required=True)


class ChangeEmailRequestSerializer(_StrictRequestSerializer):
    new_email = EmailAddressField(
        required=True,
        allow_blank=False,
        allow_null=False,
        max_length=254,
    )


class AccountChangeOTPConfirmSerializer(_StrictRequestSerializer):
    otp = serializers.RegexField(
        regex=r"^\d{6}$",
        write_only=True,
        error_messages={
            "invalid": "Enter a valid six-digit verification code."
        },
    )



class ChangePasswordSerializer(serializers.Serializer):
    otp = serializers.RegexField(
        regex=r"^\d{6}$",
        write_only=True,
        error_messages={
            "invalid": "Enter a valid six-digit verification code."
        },
    )
    new_password = serializers.CharField(write_only=True)
    new_password_confirm = serializers.CharField(write_only=True)

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError(
                {"new_password_confirm": "Passwords do not match."}
            )
        return attrs


class ProfileUpdateSerializer(serializers.Serializer):
    """PATCH /auth/profile/: only non-sensitive profile fields are editable."""

    full_name = serializers.CharField(max_length=150, required=False)

    def validate(self, attrs):
        unknown_fields = set(self.initial_data) - set(self.fields)
        if unknown_fields:
            raise serializers.ValidationError({
                field: "This field cannot be changed through the profile endpoint."
                for field in sorted(unknown_fields)
            })

        if not attrs:
            raise serializers.ValidationError("Send full_name to update your profile.")

        return attrs
