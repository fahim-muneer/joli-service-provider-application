from unittest import mock

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from apps.authentication.models import PendingEmailChange, PendingPhoneChange

User = get_user_model()
PW = "Str0ng-Passw0rd!"


class AccountChangeAPITests(APITestCase):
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
        self.client.force_authenticate(user=self.user)

    def get_otp(self, sender, call_index=-1):
        return sender.call_args_list[call_index].kwargs["otp"]

    def test_all_account_change_endpoints_require_authentication(self):
        self.client.force_authenticate(user=None)

        endpoints = [
            ("change-phone-request-otp", {}),
            ("change-phone-confirm", {"otp": "123456"}),
            ("change-email-request-otp", {"new_email": "new@example.com"}),
            ("change-email-confirm-current", {"otp": "123456"}),
            ("change-email-confirm-new", {"otp": "123456"}),
            ("change-email-resend-new-otp", {}),
        ]

        for route_name, payload in endpoints:
            with self.subTest(endpoint=route_name):
                response = self.client.post(
                    reverse(route_name),
                    payload,
                    format="json",
                )
                self.assertEqual(
                    response.status_code,
                    status.HTTP_401_UNAUTHORIZED,
                )

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_phone_change_request_and_confirmation(self, sender):
        request_response = self.client.post(
            reverse("change-phone-request-otp"),
            {"new_phone": "93000 00002"},
            format="json",
        )

        self.assertEqual(request_response.status_code, status.HTTP_200_OK)
        sender.assert_called_once()

        self.assertEqual(
            sender.call_args.kwargs["email"],
            "current@example.com",
        )

        self.assertTrue(
            PendingPhoneChange.objects.filter(
                user=self.user,
                new_phone="+919300000002",
            ).exists()
        )

        otp = self.get_otp(sender)

        confirm_response = self.client.post(
            reverse("change-phone-confirm"),
            {"otp": otp},
            format="json",
        )

        self.assertEqual(confirm_response.status_code, status.HTTP_200_OK)

        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, "+919300000002")
        self.assertTrue(self.user.is_phone_verified)
        self.assertFalse(
            PendingPhoneChange.objects.filter(user=self.user).exists()
        )

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_phone_confirmation_rejects_injected_destination(self, sender):
        self.client.post(
            reverse("change-phone-request-otp"),
            {"new_phone": "+919300000002"},
            format="json",
        )

        otp = self.get_otp(sender)

        response = self.client.post(
            reverse("change-phone-confirm"),
            {
                "otp": otp,
                "new_phone": "+919300000003",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        self.user.refresh_from_db()
        self.assertEqual(self.user.phone, "+919300000001")
        self.assertTrue(
            PendingPhoneChange.objects.filter(user=self.user).exists()
        )

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_email_change_requires_both_email_verification_stages(self, sender):
        request_response = self.client.post(
            reverse("change-email-request-otp"),
            {"new_email": " NEW@example.com "},
            format="json",
        )

        self.assertEqual(request_response.status_code, status.HTTP_200_OK)
        sender.assert_called_once()

        self.assertEqual(
            sender.call_args_list[0].kwargs["email"],
            "current@example.com",
        )

        pending = PendingEmailChange.objects.get(user=self.user)
        self.assertEqual(pending.new_email, "new@example.com")
        self.assertIsNone(pending.current_email_verified_at)

        current_email_otp = self.get_otp(sender, 0)

        current_response = self.client.post(
            reverse("change-email-confirm-current"),
            {"otp": current_email_otp},
            format="json",
        )

        self.assertEqual(current_response.status_code, status.HTTP_200_OK)
        self.assertEqual(sender.call_count, 2)

        self.assertEqual(
            sender.call_args_list[1].kwargs["email"],
            "new@example.com",
        )

        pending.refresh_from_db()
        self.assertIsNotNone(pending.current_email_verified_at)

        new_email_otp = self.get_otp(sender, 1)

        new_response = self.client.post(
            reverse("change-email-confirm-new"),
            {"otp": new_email_otp},
            format="json",
        )

        self.assertEqual(new_response.status_code, status.HTTP_200_OK)

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "new@example.com")
        self.assertTrue(self.user.is_email_verified)
        self.assertFalse(
            PendingEmailChange.objects.filter(user=self.user).exists()
        )

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_new_email_cannot_be_confirmed_before_current_email(self, sender):
        self.client.post(
            reverse("change-email-request-otp"),
            {"new_email": "new@example.com"},
            format="json",
        )

        response = self.client.post(
            reverse("change-email-confirm-new"),
            {"otp": "123456"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "current@example.com")
        self.assertTrue(
            PendingEmailChange.objects.filter(user=self.user).exists()
        )

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_email_confirmation_rejects_injected_destination(self, sender):
        self.client.post(
            reverse("change-email-request-otp"),
            {"new_email": "new@example.com"},
            format="json",
        )

        current_email_otp = self.get_otp(sender)

        response = self.client.post(
            reverse("change-email-confirm-current"),
            {
                "otp": current_email_otp,
                "new_email": "attacker@example.com",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "current@example.com")

        pending = PendingEmailChange.objects.get(user=self.user)
        self.assertIsNone(pending.current_email_verified_at)

    @mock.patch("apps.authentication.services.send_otp_email")
    def test_resend_new_email_otp_rejects_request_body(self, sender):
        self.client.post(
            reverse("change-email-request-otp"),
            {"new_email": "new@example.com"},
            format="json",
        )

        response = self.client.post(
            reverse("change-email-resend-new-otp"),
            {"new_email": "attacker@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        # Only the initial OTP to the current email should have been sent.
        sender.assert_called_once()

    def test_otp_confirmation_rejects_invalid_code_format(self):
        invalid_codes = ["123", "1234567", "abcdef"]

        for otp in invalid_codes:
            with self.subTest(otp=otp):
                response = self.client.post(
                    reverse("change-phone-confirm"),
                    {"otp": otp},
                    format="json",
                )
                self.assertEqual(
                    response.status_code,
                    status.HTTP_400_BAD_REQUEST,
                )
