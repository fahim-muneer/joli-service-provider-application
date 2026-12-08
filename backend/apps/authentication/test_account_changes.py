from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from datetime import timedelta

from django.utils import timezone

from apps.authentication.models import (
    OneTimeCode,
    PendingEmailChange,
    PendingPhoneChange,
)
from apps.authentication import services

User = get_user_model()
PW = "Str0ng-Passw0rd!"


class AccountChangeServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            phone="+919300000001",
            email="current@example.com",
            password=PW,
            full_name="Test User",
            role=User.Role.CUSTOMER,
            is_active=True,
            is_email_verified=True,
            is_phone_verified=True,
        )

    def get_otp(self, purpose):
        code = OneTimeCode.objects.filter(
            user=self.user,
            purpose=purpose,
            used_at__isnull=True,
        ).latest("created_at")

        # OTP hashes are intentionally one-way. Capture the generated OTP
        # from the mocked email delivery instead of reading the database.
        return code

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_phone_change_requires_verified_email_and_preserves_phone_verification(
        self, sender
    ):
        services.request_phone_change_otp(
            user=self.user,
            new_phone="93000 00002",
        )

        otp = sender.call_args.kwargs["otp"]

        pending = PendingPhoneChange.objects.get(user=self.user)
        self.assertEqual(pending.new_phone, "+919300000002")
        sender.assert_called_once()
        self.assertEqual(
            sender.call_args.kwargs["email"],
            "current@example.com",
        )

        updated = services.confirm_phone_change(
            user=self.user,
            otp=otp,
        )

        self.assertEqual(updated.phone, "+919300000002")
        self.assertTrue(updated.is_phone_verified)
        self.assertFalse(PendingPhoneChange.objects.filter(user=self.user).exists())

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_phone_change_rejects_wrong_otp(self, sender):
        services.request_phone_change_otp(
            user=self.user,
            new_phone="+919300000002",
        )

        with self.assertRaises(ValidationError):
            services.confirm_phone_change(
                user=self.user,
                otp="000000",
            )

        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, "+919300000001")
        self.assertTrue(PendingPhoneChange.objects.filter(user=self.user).exists())

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_email_change_requires_both_current_and_new_email_otp(self, sender):
        services.request_email_change_otp(
            user=self.user,
            new_email="  NEW@example.com ",
        )

        self.assertEqual(sender.call_count, 1)
        self.assertEqual(
            sender.call_args.kwargs["email"],
            "current@example.com",
        )

        current_otp = sender.call_args.kwargs["otp"]

        pending = services.confirm_current_email_change(
            user=self.user,
            otp=current_otp,
        )

        self.assertEqual(pending.new_email, "new@example.com")
        self.assertIsNotNone(pending.current_email_verified_at)
        self.assertEqual(sender.call_count, 2)
        self.assertEqual(
            sender.call_args.kwargs["email"],
            "new@example.com",
        )

        new_otp = sender.call_args.kwargs["otp"]

        updated = services.confirm_new_email_change(
            user=self.user,
            otp=new_otp,
        )

        self.assertEqual(updated.email, "new@example.com")
        self.assertTrue(updated.is_email_verified)
        self.assertFalse(PendingEmailChange.objects.filter(user=self.user).exists())

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_email_change_rejects_new_email_otp_before_current_email_step(
        self, sender
    ):
        services.request_email_change_otp(
            user=self.user,
            new_email="new@example.com",
        )

        with self.assertRaises(ValidationError):
            services.confirm_new_email_change(
                user=self.user,
                otp="123456",
            )

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "current@example.com")

    @mock.patch(
        "apps.authentication.services.send_otp_email",
        side_effect=RuntimeError("Email delivery failed"),
    )
    def test_phone_change_delivery_failure_removes_pending_request(self, sender):
        with self.assertRaises(services.EmailDeliveryError):
            services.request_phone_change_otp(
                user=self.user,
                new_phone="+919300000002",
            )

        self.assertFalse(PendingPhoneChange.objects.filter(user=self.user).exists())

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_phone_change_rejects_unverified_current_email(self, sender):
        self.user.is_email_verified = False
        self.user.save(update_fields=["is_email_verified"])

        with self.assertRaises(ValidationError):
            services.request_phone_change_otp(
                user=self.user,
                new_phone="+919300000002",
            )

        sender.assert_not_called()
        self.assertFalse(PendingPhoneChange.objects.filter(user=self.user).exists())

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_email_change_rejects_duplicate_email(self, sender):
        User.objects.create_user(
            phone="+919300000003",
            email="taken@example.com",
            password=PW,
            full_name="Other User",
            role=User.Role.CUSTOMER,
        )

        with self.assertRaises(ValidationError):
            services.request_email_change_otp(
                user=self.user,
                new_email="TAKEN@example.com",
            )

        sender.assert_not_called()
        self.assertFalse(PendingEmailChange.objects.filter(user=self.user).exists())


    @mock.patch("apps.authentication.services.send_otp_email")
    def test_phone_change_rejects_missing_pending_request(self, sender):
        services.request_phone_change_otp(
            user=self.user,
            new_phone="+919300000002",
        )
        otp = sender.call_args.kwargs["otp"]

        PendingPhoneChange.objects.filter(user=self.user).delete()

        with self.assertRaises(ValidationError):
            services.confirm_phone_change(user=self.user, otp=otp)

        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, "+919300000001")
        self.assertTrue(
            OneTimeCode.objects.filter(
                user=self.user,
                purpose=OneTimeCode.Purpose.PHONE_CHANGE,
                used_at__isnull=True,
            ).exists()
        )

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_email_change_rejects_missing_pending_request(self, sender):
        services.request_email_change_otp(
            user=self.user,
            new_email="new@example.com",
        )
        otp = sender.call_args.kwargs["otp"]

        PendingEmailChange.objects.filter(user=self.user).delete()

        with self.assertRaises(ValidationError):
            services.confirm_current_email_change(
                user=self.user,
                otp=otp,
            )

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "current@example.com")

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_inactive_account_cannot_resend_new_email_otp(self, sender):
        services.request_email_change_otp(
            user=self.user,
            new_email="new@example.com",
        )
        current_otp = sender.call_args.kwargs["otp"]

        services.confirm_current_email_change(
            user=self.user,
            otp=current_otp,
        )

        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        with self.assertRaises(ValidationError):
            services.resend_new_email_change_otp(user=self.user)

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_phone_change_otp_attempt_limit_is_enforced(self, sender):
        services.request_phone_change_otp(
            user=self.user,
            new_phone="+919300000002",
        )

        for _ in range(services.OTP_MAX_ATTEMPTS):
            with self.assertRaises(ValidationError):
                services.confirm_phone_change(
                    user=self.user,
                    otp="incorrect-code",
                )

        code = OneTimeCode.objects.get(
            user=self.user,
            purpose=OneTimeCode.Purpose.PHONE_CHANGE,
        )
        self.assertEqual(code.attempts, services.OTP_MAX_ATTEMPTS)

        with self.assertRaises(ValidationError):
            services.confirm_phone_change(
                user=self.user,
                otp="incorrect-code",
            )

        code.refresh_from_db()
        self.assertEqual(code.attempts, services.OTP_MAX_ATTEMPTS)

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_new_email_otp_can_be_resent_after_cooldown(self, sender):
        services.request_email_change_otp(
            user=self.user,
            new_email="new@example.com",
        )
        current_otp = sender.call_args.kwargs["otp"]

        services.confirm_current_email_change(
            user=self.user,
            otp=current_otp,
        )

        new_email_code = OneTimeCode.objects.get(
            user=self.user,
            purpose=OneTimeCode.Purpose.EMAIL_CHANGE_NEW,
            used_at__isnull=True,
        )
        OneTimeCode.objects.filter(pk=new_email_code.pk).update(
            created_at=timezone.now() - timedelta(minutes=2)
        )

        services.resend_new_email_change_otp(user=self.user)

        self.assertEqual(sender.call_count, 3)
        self.assertEqual(
            sender.call_args.kwargs["email"],
            "new@example.com",
        )

    @mock.patch(
        "apps.authentication.services.send_otp_email",
        side_effect=[None, RuntimeError("Email delivery failed")],
    )
    def test_new_email_delivery_failure_preserves_current_email_verification(
        self, sender
    ):
        services.request_email_change_otp(
            user=self.user,
            new_email="new@example.com",
        )
        current_otp = sender.call_args_list[0].kwargs["otp"]

        with self.assertRaises(services.EmailDeliveryError):
            services.confirm_current_email_change(
                user=self.user,
                otp=current_otp,
            )

        pending = PendingEmailChange.objects.get(user=self.user)
        self.assertIsNotNone(pending.current_email_verified_at)
        self.assertEqual(pending.new_email, "new@example.com")

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "current@example.com")
