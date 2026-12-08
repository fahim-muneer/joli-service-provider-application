from django.conf import settings
from django.db import models


class OneTimeCode(models.Model):
    """A short-lived SMS code. Only a keyed hash of the code is stored.

    One table serves every code-based flow; `purpose` keeps them separate."""

    class Purpose(models.TextChoices):
        PASSWORD_RESET = "password_reset", "Password reset"
        CHANGE_PASSWORD = "change_password", "Change password"
        EMAIL_VERIFICATION = "email_verification", "Email verification"
        PHONE_VERIFICATION = "phone_verification", "Phone verification"
        PHONE_CHANGE = "phone_change", "Phone number change"
        EMAIL_CHANGE_CURRENT = "email_change_current", "Current email change verification"
        EMAIL_CHANGE_NEW = "email_change_new", "New email change verification"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="one_time_codes",
    )
    purpose = models.CharField(max_length=30, choices=Purpose.choices)
    code_hash = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "one_time_codes"
        indexes = [models.Index(fields=["user", "purpose", "created_at"])]

    def __str__(self):
        return f"{self.purpose} code for user {self.user_id} ({self.created_at:%Y-%m-%d %H:%M})"


class RegistrationChallenge(models.Model):
    """
    Short-lived email OTP challenge for new customer/provider registration.

    Only a keyed OTP hash is stored. No password or plaintext OTP is stored.
    """

    email = models.EmailField(max_length=254)
    code_hash = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "registration_email_challenges"
        indexes = [
            models.Index(
                fields=["email", "created_at"],
                name="reg_email_created_idx",
            ),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"Registration email challenge for "
            f"{self.email} ({self.created_at:%Y-%m-%d %H:%M})"
        )


class PendingPhoneChange(models.Model):
    """A phone number awaiting authorization through the user's verified email."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="pending_phone_change",
    )
    new_phone = models.CharField(max_length=20, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "pending_phone_changes"

    def __str__(self):
        return f"Pending phone change for user {self.user_id}"


class PendingEmailChange(models.Model):
    """An email address awaiting verification of both old and new addresses."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="pending_email_change",
    )
    new_email = models.EmailField(max_length=254, unique=True)
    current_email_verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "pending_email_changes"

    def __str__(self):
        return f"Pending email change for user {self.user_id}"
