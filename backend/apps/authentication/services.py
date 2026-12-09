import logging
import hashlib
import hmac
import math
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, Throttled, ValidationError
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)

from apps.providers.services import create_provider_profile
from apps.users.utils import normalize_phone

from .delivery import send_otp_email
from .models import (OneTimeCode, RegistrationChallenge, PendingPhoneChange, PendingEmailChange)

logger = logging.getLogger(__name__)

User = get_user_model()
Purpose = OneTimeCode.Purpose

# Public sign-up can only ever create these roles. Admins come from createsuperuser.
PUBLIC_ROLES = {User.Role.CUSTOMER, User.Role.PROVIDER}

OTP_TTL = timedelta(minutes=10)
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN = timedelta(seconds=60)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

def revoke_all_sessions(user):
    """Blacklist every refresh token the user holds, i.e. log them out everywhere.
    Call this when an admin suspends a user or a user changes their password."""
    tokens = OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True)
    BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=t) for t in tokens], ignore_conflicts=True
    )


# ---------------------------------------------------------------------------
# One-time codes (shared by password reset and phone verification)
# ---------------------------------------------------------------------------

def _hash_otp(user_id, purpose: str, otp: str) -> str:
    """Keyed hash: a 6-digit code hashed with plain SHA-256 could be brute-forced
    offline if the table leaked; the SECRET_KEY makes that impossible. The purpose
    is part of the hash, so a code for one flow can never validate another."""
    key = settings.SECRET_KEY.encode()
    return hmac.new(key, f"{user_id}:{purpose}:{otp}".encode(), hashlib.sha256).hexdigest()


def _cooldown_remaining(user, purpose: str) -> int:
    """Seconds until another code may be requested (0 = allowed now)."""
    latest = (
        OneTimeCode.objects.filter(user=user, purpose=purpose)
        .order_by("-created_at")
        .first()
    )
    if latest is None:
        return 0
    remaining = latest.created_at + OTP_RESEND_COOLDOWN - timezone.now()
    return max(0, math.ceil(remaining.total_seconds()))


def _consume_code(*, user, purpose: str, otp: str, on_success=None) -> bool:
    """Consume an OTP and apply its protected action atomically.

    Lock order is always user first, then OTP. Failed attempts are committed
    so that the attempt counter cannot be bypassed by transaction rollback.
    """
    with transaction.atomic():
        locked_user = (
            User.objects.select_for_update()
            .filter(pk=user.pk)
            .first()
        )

        if locked_user is None or not locked_user.is_active:
            return False

        code = (
            OneTimeCode.objects.select_for_update()
            .filter(
                user=locked_user,
                purpose=purpose,
                used_at__isnull=True,
            )
            .order_by("-created_at")
            .first()
        )

        if (
            code is None
            or code.expires_at <= timezone.now()
            or code.attempts >= OTP_MAX_ATTEMPTS
        ):
            return False

        expected_hash = _hash_otp(locked_user.pk, purpose, otp)

        if not hmac.compare_digest(code.code_hash, expected_hash):
            code.attempts += 1
            code.save(update_fields=["attempts"])
            return False

        OneTimeCode.objects.filter(
            user=locked_user,
            purpose=purpose,
            used_at__isnull=True,
        ).update(used_at=timezone.now())

        if on_success:
            on_success()

    return True


# ---------------------------------------------------------------------------
# Password reset
# ---------------------------------------------------------------------------


def request_password_reset(*, email: str) -> None:
    """
    Send a password-reset OTP to an active account's verified email.

    Unknown addresses, inactive accounts, and unverified addresses are
    handled without revealing whether an account exists.
    """
    email = (email or "").strip().lower()

    user = User.objects.filter(
        email__iexact=email,
        is_active=True,
        is_email_verified=True,
    ).first()

    if user is None:
        return

    # Serialize OTP requests for this account. The lock is released before
    # SMTP delivery so a slow mail server does not hold a database lock.
    with transaction.atomic():
        locked_user = (
            User.objects.select_for_update()
            .filter(
                pk=user.pk,
                is_active=True,
                is_email_verified=True,
            )
            .first()
        )

        if locked_user is None:
            return

        if _cooldown_remaining(locked_user, Purpose.PASSWORD_RESET):
            return

        now = timezone.now()
        otp = f"{secrets.randbelow(10**6):06d}"

        OneTimeCode.objects.filter(
            user=locked_user,
            purpose=Purpose.PASSWORD_RESET,
            used_at__isnull=True,
        ).update(used_at=now)

        code = OneTimeCode.objects.create(
            user=locked_user,
            purpose=Purpose.PASSWORD_RESET,
            code_hash=_hash_otp(
                locked_user.pk,
                Purpose.PASSWORD_RESET,
                otp,
            ),
            expires_at=now + OTP_TTL,
        )

        recipient = locked_user.email
        full_name = locked_user.full_name

    try:
        send_otp_email(
            email=recipient,
            otp=otp,
            purpose="password_reset",
            full_name=full_name,
        )
    except Exception as exc:
        OneTimeCode.objects.filter(
            pk=code.pk,
            used_at__isnull=True,
        ).update(used_at=timezone.now())

        logger.error(
            "Password-reset email delivery failed (error type: %s).",
            type(exc).__name__,
        )


def confirm_password_reset(
    *,
    email: str,
    otp: str,
    new_password: str,
) -> None:
    email = (email or "").strip().lower()

    user = User.objects.filter(
        email__iexact=email,
        is_active=True,
        is_email_verified=True,
    ).first()

    if user is None:
        raise ValidationError({
            "otp": "The verification code is invalid or expired."
        })

    try:
        validate_password(new_password, user)
    except DjangoValidationError as exc:
        raise ValidationError({"new_password": list(exc.messages)})

    def update_password():
        user.set_password(new_password)
        user.save(update_fields=["password"])
        revoke_all_sessions(user)

    consumed = _consume_code(
        user=user,
        purpose=Purpose.PASSWORD_RESET,
        otp=otp,
        on_success=update_password,
    )

    if not consumed:
        raise ValidationError({
            "otp": "The verification code is invalid or expired."
        })



# ---------------------------------------------------------------------------
# Existing-account email verification
# ---------------------------------------------------------------------------

def request_email_verification_otp(*, user) -> None:
    """Send a short-lived email-verification OTP to the account email."""
    if not user.is_active:
        raise ValidationError({"detail": "This account is not active."})

    email = (user.email or "").strip().lower()
    if not email:
        raise ValidationError({
            "email": "Add an email address before requesting verification."
        })

    if user.is_email_verified:
        raise ValidationError({
            "email": "Email address is already verified."
        })

    remaining = _cooldown_remaining(user, Purpose.EMAIL_VERIFICATION)
    if remaining:
        raise Throttled(wait=remaining)

    now = timezone.now()
    otp = f"{secrets.randbelow(10**6):06d}"

    # Invalidate older codes only for this purpose.
    OneTimeCode.objects.filter(
        user=user,
        purpose=Purpose.EMAIL_VERIFICATION,
        used_at__isnull=True,
    ).update(used_at=now)

    code = OneTimeCode.objects.create(
        user=user,
        purpose=Purpose.EMAIL_VERIFICATION,
        code_hash=_hash_otp(user.pk, Purpose.EMAIL_VERIFICATION, otp),
        expires_at=now + OTP_TTL,
    )

    try:
        send_otp_email(
            email=email,
            otp=otp,
            purpose="email_verification",
            full_name=user.full_name,
        )
    except Exception:
        code.used_at = timezone.now()
        code.save(update_fields=["used_at"])
        logger.exception(
            "Email-verification delivery failed for account %s",
            user.pk,
        )
        raise EmailDeliveryError() from None


def confirm_email_verification(*, user, otp: str):
    """Verify account email ownership. Does not verify or modify the phone."""
    if not user.is_active:
        raise ValidationError({"detail": "This account is not active."})

    if not user.email:
        raise ValidationError({
            "email": "Add an email address before verifying it."
        })

    if user.is_email_verified:
        return user

    def mark_email_verified():
        user.is_email_verified = True
        user.save(update_fields=["is_email_verified"])

    consumed = _consume_code(
        user=user,
        purpose=Purpose.EMAIL_VERIFICATION,
        otp=otp,
        on_success=mark_email_verified,
    )

    if not consumed:
        raise ValidationError({
            "otp": "The verification code is invalid or expired."
        })

    return user



# ---------------------------------------------------------------------------
# Change password (logged-in user)
# ---------------------------------------------------------------------------


def request_change_password_otp(*, user) -> None:
    """Send a short-lived change-password OTP to the user's verified email."""
    with transaction.atomic():
        locked_user = (
            User.objects.select_for_update()
            .filter(pk=user.pk, is_active=True)
            .first()
        )

        if locked_user is None:
            raise ValidationError({
                "detail": "This account is not active."
            })

        email = (locked_user.email or "").strip().lower()

        if not email or not locked_user.is_email_verified:
            raise ValidationError({
                "email": (
                    "A verified email address is required "
                    "to change your password."
                )
            })

        remaining = _cooldown_remaining(
            locked_user,
            Purpose.CHANGE_PASSWORD,
        )
        if remaining:
            raise Throttled(wait=remaining)

        now = timezone.now()
        otp = f"{secrets.randbelow(10**6):06d}"

        OneTimeCode.objects.filter(
            user=locked_user,
            purpose=Purpose.CHANGE_PASSWORD,
            used_at__isnull=True,
        ).update(used_at=now)

        code = OneTimeCode.objects.create(
            user=locked_user,
            purpose=Purpose.CHANGE_PASSWORD,
            code_hash=_hash_otp(
                locked_user.pk,
                Purpose.CHANGE_PASSWORD,
                otp,
            ),
            expires_at=now + OTP_TTL,
        )

        full_name = locked_user.full_name

    try:
        send_otp_email(
            email=email,
            otp=otp,
            purpose="change_password",
            full_name=full_name,
        )
    except Exception:
        OneTimeCode.objects.filter(
            pk=code.pk,
            used_at__isnull=True,
        ).update(used_at=timezone.now())

        raise EmailDeliveryError() from None


def change_password(*, user, otp: str, new_password: str) -> None:
    """Confirm email OTP, change password, and revoke all existing sessions."""
    if not user.is_active:
        raise ValidationError({"detail": "This account is not active."})

    if not getattr(user, "is_email_verified", False):
        raise ValidationError({
            "email": "A verified email address is required to change your password."
        })

    if user.check_password(new_password):
        raise ValidationError({
            "new_password": "New password must be different from the current password."
        })

    try:
        validate_password(new_password, user)
    except DjangoValidationError as exc:
        raise ValidationError({"new_password": list(exc.messages)})

    def update_password():
        user.set_password(new_password)
        user.save(update_fields=["password"])
        revoke_all_sessions(user)

    consumed = _consume_code(
        user=user,
        purpose=Purpose.CHANGE_PASSWORD,
        otp=otp,
        on_success=update_password,
    )

    if not consumed:
        raise ValidationError({
            "otp": "The verification code is invalid or expired."
        })


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

@transaction.atomic
def update_profile(*, user, **fields):
    """Update non-sensitive profile fields only.

    Email and phone changes must use their dedicated OTP workflows.
    """
    unexpected = set(fields) - {"full_name"}
    if unexpected:
        raise ValidationError(
            "Email and phone changes must use their verification workflows."
        )

    if "full_name" in fields:
        user.full_name = fields["full_name"].strip()
        user.save(update_fields=["full_name"])

    return user



# ---------------------------------------------------------------------------
# Email OTP registration
# ---------------------------------------------------------------------------

class EmailDeliveryError(APIException):
    status_code = 503
    default_detail = (
        "We could not send the verification email. Please try again later."
    )
    default_code = "email_delivery_failed"


def _normalize_registration_email(email: str) -> str:
    return (email or "").strip().lower()


def _hash_registration_otp(email: str, otp: str) -> str:
    """Purpose-bound HMAC prevents offline brute-force attacks on six-digit OTPs."""
    message = f"registration:{email}:{otp}".encode()
    return hmac.new(
        settings.SECRET_KEY.encode(),
        message,
        hashlib.sha256,
    ).hexdigest()


def request_registration_email_otp(*, email: str) -> None:
    email = _normalize_registration_email(email)

    if User.objects.filter(email__iexact=email).exists():
        return

    latest = (
        RegistrationChallenge.objects
        .filter(email__iexact=email)
        .order_by("-created_at")
        .first()
    )

    if latest:
        remaining = (
            latest.created_at + OTP_RESEND_COOLDOWN - timezone.now()
        ).total_seconds()

        if remaining > 0:
            raise Throttled(wait=math.ceil(remaining))

    otp = f"{secrets.randbelow(10**6):06d}"
    now = timezone.now()

    challenge = RegistrationChallenge.objects.create(
        email=email,
        code_hash=_hash_registration_otp(email, otp),
        expires_at=now + OTP_TTL,
    )

    # Send synchronously so SMTP failure is visible to the API caller.
    # Never leave a usable challenge when its email was not sent.
    try:
        send_otp_email(
            email=email,
            otp=otp,
            purpose="registration",
        )
    except Exception:
        logger.exception(
            "Registration OTP email delivery failed."
        )

        challenge.delete()
        raise EmailDeliveryError() from None

    # Invalidate older challenges only after the new email was accepted
    # by the configured email backend.
    RegistrationChallenge.objects.filter(
        email__iexact=email,
        used_at__isnull=True,
    ).exclude(pk=challenge.pk).update(used_at=now)


def complete_email_registration(
    *,
    email: str,
    otp: str,
    role: str,
    password: str,
    business_name=None,
    **user_fields,
):
    email = _normalize_registration_email(email)

    if role not in PUBLIC_ROLES:
        raise ValidationError({"role": "Invalid role."})

    supplied_email = _normalize_registration_email(
        user_fields.get("email", email)
    )
    if supplied_email != email:
        raise ValidationError({
            "email": "Email does not match the verified address."
        })

    if not isinstance(otp, str) or not (
        len(otp) == 6 and otp.isdigit()
    ):
        raise ValidationError({
            "otp": "Enter a valid six-digit verification code."
        })

    # Keep the registration OTP endpoint response identical for existing
    # and unregistered email addresses.
    if User.objects.filter(email__iexact=email).exists():
        return

    try:
        validate_password(password)
    except DjangoValidationError as exc:
        raise ValidationError({"password": list(exc.messages)})

    now = timezone.now()
    invalid_code = False
    user = None

    # Keep challenge updates and successful account creation atomic.
    # Invalid OTP attempts commit before the ValidationError is raised.
    with transaction.atomic():
        challenge = (
            RegistrationChallenge.objects
            .select_for_update()
            .filter(email__iexact=email, used_at__isnull=True)
            .order_by("-created_at")
            .first()
        )

        if (
            challenge is None
            or challenge.expires_at <= now
            or challenge.attempts >= OTP_MAX_ATTEMPTS
        ):
            if challenge is not None:
                challenge.used_at = now
                challenge.save(update_fields=["used_at"])

            invalid_code = True

        elif not hmac.compare_digest(
            challenge.code_hash,
            _hash_registration_otp(email, otp),
        ):
            challenge.attempts += 1

            update_fields = ["attempts"]

            if challenge.attempts >= OTP_MAX_ATTEMPTS:
                challenge.used_at = now
                update_fields.append("used_at")

            challenge.save(update_fields=update_fields)
            invalid_code = True

        else:
            # Consume the OTP before creating the account.
            challenge.used_at = now
            challenge.save(update_fields=["used_at"])

            user_fields["email"] = email
            user_fields["is_email_verified"] = True
            user_fields["is_phone_verified"] = False

            user = User.objects.create_user(
                password=password,
                role=role,
                **user_fields,
            )

            if role == User.Role.PROVIDER:
                create_provider_profile(
                    user=user,
                    business_name=business_name,
                )

    # This is deliberately outside transaction.atomic().
    # Failed attempt counters and challenge invalidation now persist.
    if invalid_code:
        raise ValidationError({
            "otp": "The verification code is invalid or expired."
        })

    return user


# -----------------------------# Verified email and phone change workflows
# ---------------------------------------------------------------------------


def _send_account_change_otp(*, user, purpose, recipient):
    """Create an OTP under a user lock, then deliver it outside the transaction."""
    with transaction.atomic():
        locked_user = (
            User.objects.select_for_update()
            .filter(pk=user.pk)
            .first()
        )

        if locked_user is None or not locked_user.is_active:
            raise ValidationError("This account is not active.")

        remaining = _cooldown_remaining(locked_user, purpose)
        if remaining:
            raise Throttled(
                detail=f"Please wait {remaining} seconds before requesting another code.",
                wait=remaining,
            )

        now = timezone.now()

        OneTimeCode.objects.filter(
            user=locked_user,
            purpose=purpose,
            used_at__isnull=True,
        ).update(used_at=now)

        otp = f"{secrets.randbelow(10**6):06d}"

        code = OneTimeCode.objects.create(
            user=locked_user,
            purpose=purpose,
            code_hash=_hash_otp(locked_user.pk, purpose, otp),
            expires_at=now + OTP_TTL,
        )

        full_name = locked_user.full_name

    try:
        send_otp_email(
            email=recipient,
            otp=otp,
            purpose=purpose,
            full_name=full_name,
        )
    except Exception as exc:
        OneTimeCode.objects.filter(
            pk=code.pk,
            used_at__isnull=True,
        ).update(used_at=timezone.now())

        logger.error(
            "Account-change OTP delivery failed "
            "(error type: %s).",
            type(exc).__name__,
        )
        raise EmailDeliveryError() from exc

def request_phone_change_otp(*, user, new_phone):
    """Authorize a phone change through the account's current verified email."""
    try:
        normalized_phone = normalize_phone(new_phone)
    except ValueError as exc:
        raise ValidationError({"new_phone": str(exc)})

    with transaction.atomic():
        locked_user = User.objects.select_for_update().get(pk=user.pk)

        if not locked_user.is_active:
            raise ValidationError("This account is not active.")
        if not locked_user.email or not locked_user.is_email_verified:
            raise ValidationError(
                "Verify your current email address before changing your phone number."
            )
        if normalized_phone == locked_user.phone:
            raise ValidationError({"new_phone": "This is already your phone number."})
        if User.objects.filter(phone=normalized_phone).exclude(pk=locked_user.pk).exists():
            raise ValidationError({"new_phone": "This phone number is already in use."})
        if PendingPhoneChange.objects.filter(
            new_phone=normalized_phone
        ).exclude(user=locked_user).exists():
            raise ValidationError({
                "new_phone": "This phone number is already pending verification."
            })

        remaining = _cooldown_remaining(locked_user, Purpose.PHONE_CHANGE)
        if remaining:
            raise Throttled(
                detail=f"Please wait {remaining} seconds before requesting another code.",
                wait=remaining,
            )

        PendingPhoneChange.objects.update_or_create(
            user=locked_user,
            defaults={"new_phone": normalized_phone},
        )
        recipient = locked_user.email

    try:
        _send_account_change_otp(
            user=locked_user,
            purpose=Purpose.PHONE_CHANGE,
            recipient=recipient,
        )
    except Exception:
        PendingPhoneChange.objects.filter(
            user=locked_user,
            new_phone=normalized_phone,
        ).delete()
        raise


def confirm_phone_change(*, user, otp):
    """Consume the email OTP and apply the pending phone change exactly once."""
    if not user.email or not user.is_email_verified:
        raise ValidationError(
            "Verify your current email address before changing your phone number."
        )

    result = {}

    def apply_phone_change():
        locked_user = User.objects.select_for_update().get(pk=user.pk)
        pending = (
            PendingPhoneChange.objects.select_for_update()
            .filter(user=locked_user)
            .first()
        )
        if pending is None:
            raise ValidationError("There is no pending phone change. Please start again.")

        if not locked_user.is_active or not locked_user.email or not locked_user.is_email_verified:
            raise ValidationError("Your verified email is required to change your phone number.")

        if User.objects.filter(
            phone=pending.new_phone
        ).exclude(pk=locked_user.pk).exists():
            raise ValidationError({
                "new_phone": "This phone number is no longer available. Please start again."
            })

        locked_user.phone = pending.new_phone
        locked_user.save(update_fields=["phone"])
        pending.delete()
        result["user_id"] = locked_user.pk

    consumed = _consume_code(
        user=user,
        purpose=Purpose.PHONE_CHANGE,
        otp=otp,
        on_success=apply_phone_change,
    )
    if not consumed:
        raise ValidationError({"otp": "The verification code is invalid or expired."})

    return User.objects.get(pk=result["user_id"])


def request_email_change_otp(*, user, new_email):
    """Start an email change by sending authorization to the current verified email."""
    normalized_email = (new_email or "").strip().lower()
    if not normalized_email:
        raise ValidationError({"new_email": "Enter a valid email address."})

    with transaction.atomic():
        locked_user = User.objects.select_for_update().get(pk=user.pk)

        if not locked_user.is_active:
            raise ValidationError("This account is not active.")
        if not locked_user.email or not locked_user.is_email_verified:
            raise ValidationError(
                "Verify your current email address before changing it."
            )
        if normalized_email == (locked_user.email or "").lower():
            raise ValidationError({"new_email": "This is already your email address."})
        if User.objects.filter(
            email__iexact=normalized_email
        ).exclude(pk=locked_user.pk).exists():
            raise ValidationError({"new_email": "This email address is already in use."})
        if PendingEmailChange.objects.filter(
            new_email__iexact=normalized_email
        ).exclude(user=locked_user).exists():
            raise ValidationError({
                "new_email": "This email address is already pending verification."
            })

        remaining = _cooldown_remaining(locked_user, Purpose.EMAIL_CHANGE_CURRENT)
        if remaining:
            raise Throttled(
                detail=f"Please wait {remaining} seconds before requesting another code.",
                wait=remaining,
            )

        PendingEmailChange.objects.update_or_create(
            user=locked_user,
            defaults={
                "new_email": normalized_email,
                "current_email_verified_at": None,
            },
        )
        recipient = locked_user.email

    try:
        _send_account_change_otp(
            user=locked_user,
            purpose=Purpose.EMAIL_CHANGE_CURRENT,
            recipient=recipient,
        )
    except Exception:
        PendingEmailChange.objects.filter(
            user=locked_user,
            new_email=normalized_email,
        ).delete()
        raise


def confirm_current_email_change(*, user, otp):
    """Verify the current email, commit that step, then email the new address."""
    result = {}

    def mark_current_email_verified():
        locked_user = User.objects.select_for_update().get(pk=user.pk)
        pending = (
            PendingEmailChange.objects.select_for_update()
            .filter(user=locked_user)
            .first()
        )

        if pending is None:
            raise ValidationError("There is no pending email change. Please start again.")

        if not locked_user.is_active:
            raise ValidationError("This account is not active.")

        if not locked_user.email or not locked_user.is_email_verified:
            raise ValidationError("Your current email address is not verified.")

        if pending.current_email_verified_at is not None:
            raise ValidationError(
                "The current email has already been verified for this request."
            )

        pending.current_email_verified_at = timezone.now()
        pending.save(update_fields=["current_email_verified_at"])
        result["new_email"] = pending.new_email
        result["user"] = locked_user

    consumed = _consume_code(
        user=user,
        purpose=Purpose.EMAIL_CHANGE_CURRENT,
        otp=otp,
        on_success=mark_current_email_verified,
    )
    if not consumed:
        raise ValidationError({"otp": "The verification code is invalid or expired."})

    # The current-email verification is already committed. If delivery fails,
    # the user can use resend_new_email_change_otp without repeating this step.
    _send_account_change_otp(
        user=result["user"],
        purpose=Purpose.EMAIL_CHANGE_NEW,
        recipient=result["new_email"],
    )

    return PendingEmailChange.objects.get(user=user)


def resend_new_email_change_otp(*, user):
    """Resend the new-address OTP after the current address has been verified."""
    with transaction.atomic():
        locked_user = (
            User.objects.select_for_update()
            .filter(pk=user.pk)
            .first()
        )

        if locked_user is None or not locked_user.is_active:
            raise ValidationError("This account is not active.")

        if not locked_user.email or not locked_user.is_email_verified:
            raise ValidationError("Your current email address is not verified.")

        pending = (
            PendingEmailChange.objects.select_for_update()
            .filter(user=locked_user)
            .first()
        )

        if pending is None:
            raise ValidationError("There is no pending email change.")

        if pending.current_email_verified_at is None:
            raise ValidationError("Verify your current email address first.")

        recipient = pending.new_email

    _send_account_change_otp(
        user=locked_user,
        purpose=Purpose.EMAIL_CHANGE_NEW,
        recipient=recipient,
    )

    return pending


def confirm_new_email_change(*, user, otp):
    """Verify the new email address and atomically apply the email change."""
    result = {}

    def apply_email_change():
        locked_user = User.objects.select_for_update().get(pk=user.pk)
        pending = (
            PendingEmailChange.objects.select_for_update()
            .filter(user=locked_user)
            .first()
        )

        if pending is None:
            raise ValidationError("There is no pending email change. Please start again.")

        if not locked_user.is_active:
            raise ValidationError("This account is not active.")

        if not locked_user.email or not locked_user.is_email_verified:
            raise ValidationError("Your current email address is no longer verified.")

        if pending.current_email_verified_at is None:
            raise ValidationError("Verify your current email address first.")

        if User.objects.filter(
            email__iexact=pending.new_email
        ).exclude(pk=locked_user.pk).exists():
            raise ValidationError({
                "new_email": "This email address is no longer available. Please start again."
            })

        locked_user.email = pending.new_email
        locked_user.is_email_verified = True
        locked_user.save(update_fields=["email", "is_email_verified"])
        pending.delete()
        result["user_id"] = locked_user.pk

    consumed = _consume_code(
        user=user,
        purpose=Purpose.EMAIL_CHANGE_NEW,
        otp=otp,
        on_success=apply_email_change,
    )
    if not consumed:
        raise ValidationError({"otp": "The verification code is invalid or expired."})

    return User.objects.get(pk=result["user_id"])
