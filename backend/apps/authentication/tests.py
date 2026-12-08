from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from django.urls import reverse
from rest_framework.test import APITestCase
from apps.authentication.models import OneTimeCode, RegistrationChallenge

from apps.providers.models import ProviderProfile

User = get_user_model()
PW = "Str0ng-Passw0rd!"

def payload(phone="+919876543210", **extra):
    return {
        "phone": phone,
        "full_name": "Test User",
        "password": PW,
        "password_confirm": PW,
        **extra,
    }

class AuthenticationTestCase(APITestCase):
    def setUp(self):
        super().setUp()
        cache.clear()

    def register(
        self,
        url_name="register-customer",
        *,
        phone="+919876543210",
        email="test@example.com",
        **extra,
    ):
        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as email_sender:
            otp_response = self.client.post(
                reverse("register-email-otp"),
                {"email": email},
                format="json",
            )

            if otp_response.status_code != 200:
                return otp_response

            if not email_sender.called:
                raise AssertionError(
                    "Registration OTP endpoint did not send an email."
                )

            otp = email_sender.call_args.kwargs["otp"]

        return self.client.post(
            reverse(url_name),
            payload(
                phone=phone,
                email=email,
                otp=otp,
                **extra,
            ),
            format="json",
        )
class RegistrationTests(AuthenticationTestCase):
    def test_customer_registration(self):
        res = self.register(email="customer@example.com")

        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["role"], "customer")
        self.assertTrue(res.data["is_email_verified"])
        self.assertFalse(res.data["is_phone_verified"])
        self.assertNotIn("password", res.data)
        self.assertFalse(ProviderProfile.objects.exists())

    def test_provider_registration_creates_pending_profile(self):
        res = self.register(
            "register-provider",
            email="provider@example.com",
            business_name="Fix It Fast",
        )

        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["role"], "provider")
        self.assertTrue(res.data["is_email_verified"])
        self.assertFalse(res.data["is_phone_verified"])

        profile = ProviderProfile.objects.get(user_id=res.data["id"])
        self.assertEqual(profile.approval_status, "pending")
        self.assertFalse(profile.is_available)
        self.assertEqual(profile.business_name, "Fix It Fast")

    def test_role_in_body_is_ignored(self):
        res = self.register(
            email="role-test@example.com",
            role="admin",
            is_staff=True,
        )

        self.assertEqual(res.status_code, 201)
        user = User.objects.get(pk=res.data["id"])
        self.assertEqual(user.role, "customer")
        self.assertFalse(user.is_staff)

    def test_duplicate_phone_and_password_mismatch(self):
        self.register(email="first@example.com")

        duplicate = self.client.post(
            reverse("register-customer"),
            payload(
                email="second@example.com",
                otp="123456",
            ),
            format="json",
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("phone", duplicate.data)

        bad = self.register(
            phone="+919000000001",
            email="bad-password@example.com",
            password_confirm="different",
        )
        self.assertEqual(bad.status_code, 400)
        self.assertIn("password_confirm", bad.data)

    def test_provider_registration_is_atomic(self):
        self.client.raise_request_exception = False

        with mock.patch(
            "apps.authentication.services.create_provider_profile",
            side_effect=RuntimeError("boom"),
        ):
            res = self.register(
                "register-provider",
                email="atomic-provider@example.com",
            )

        self.assertEqual(res.status_code, 500)
        self.assertFalse(
            User.objects.filter(phone="+919876543210").exists()
        )

    def test_phone_is_normalized_and_duplicates_detected(self):
        res = self.register(
            phone="98765 43210",
            email="normalized@example.com",
        )

        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["phone"], "+919876543210")

        for variant in [
            "9876543210",
            "+91 98765-43210",
            "09876543210",
            "919876543210",
        ]:
            duplicate = self.client.post(
                reverse("register-customer"),
                payload(
                    phone=variant,
                    email=f"{variant.replace(' ', '')}@example.com",
                    otp="123456",
                ),
                format="json",
            )
            self.assertEqual(duplicate.status_code, 400, variant)
            self.assertIn("phone", duplicate.data)

    def test_invalid_phone_numbers_rejected(self):
        bad_phones = [
            "98765432101",
            "9876543210123",
            "987654321",
            "5876543210",
            "+14155552671",
            "98765abcde",
            "",
        ]

        for index, phone in enumerate(bad_phones):
            # Prevent the API throttle from interfering with phone validation.
            cache.clear()

            res = self.client.post(
                reverse("register-customer"),
                payload(
                    phone=phone,
                    email=f"invalid-phone-{index}@example.com",
                    otp="123456",
                ),
                format="json",
            )

            self.assertEqual(res.status_code, 400, phone)
            self.assertIn("phone", res.data, phone)

        self.assertFalse(User.objects.exists())
    def test_email_is_trimmed_and_lowercased(self):
        res = self.register(email="  Test.User@Example.COM ")

        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["email"], "test.user@example.com")

    def test_duplicate_email_is_case_insensitive(self):
        self.register(email="a@example.com")

        duplicate = self.client.post(
            reverse("register-customer"),
            payload(
                phone="+919000000001",
                email="A@Example.com",
                otp="123456",
            ),
            format="json",
        )

        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("email", duplicate.data)

    def test_invalid_emails_rejected(self):
        invalid_emails = [
            "not-an-email",
            "a@b",
            "a b@example.com",
            "@example.com",
            "a@@example.com",
        ]

        for email in invalid_emails:
            res = self.client.post(
                reverse("register-customer"),
                payload(email=email, otp="123456"),
                format="json",
            )
            self.assertEqual(res.status_code, 400, email)
            self.assertIn("email", res.data, email)

        self.assertFalse(User.objects.exists())

    def test_customer_email_is_required(self):
        for index, extra in enumerate([
            {},
            {"email": ""},
            {"email": None},
        ]):
            data = payload(
                phone=f"+91900000000{index}",
                otp="123456",
                **extra,
            )
            res = self.client.post(
                reverse("register-customer"),
                data,
                format="json",
            )
            self.assertEqual(res.status_code, 400, extra)
            self.assertIn("email", res.data, extra)

        self.assertFalse(User.objects.exists())

    def test_provider_email_is_required(self):
        for extra in [
            {},
            {"email": None},
            {"email": ""},
            {"email": "not-an-email"},
        ]:
            res = self.client.post(
                reverse("register-provider"),
                payload(otp="123456", **extra),
                format="json",
            )
            self.assertEqual(res.status_code, 400, extra)
            self.assertIn("email", res.data, extra)

        self.assertFalse(User.objects.exists())
        self.assertFalse(ProviderProfile.objects.exists())

    def test_provider_email_is_unique_across_roles(self):
        self.register(email="shared@example.com")

        duplicate = self.client.post(
            reverse("register-provider"),
            payload(
                phone="+919000000001",
                email="SHARED@example.com",
                otp="123456",
            ),
            format="json",
        )

        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("email", duplicate.data)

        ok = self.register(
            "register-provider",
            phone="+919000000002",
            email="New@Example.com",
        )

        self.assertEqual(ok.status_code, 201)
        self.assertEqual(ok.data["email"], "new@example.com")

    def test_registration_requires_valid_email_otp(self):
        res = self.client.post(
            reverse("register-customer"),
            payload(
                email="unverified@example.com",
                otp="123456",
            ),
            format="json",
        )

        self.assertEqual(res.status_code, 400)
        self.assertIn("otp", res.data)
        self.assertFalse(User.objects.exists())

    def test_registration_otp_is_single_use(self):
        res = self.register(email="single-use@example.com")
        self.assertEqual(res.status_code, 201)

        challenge = RegistrationChallenge.objects.get(
            email="single-use@example.com"
        )
        self.assertIsNotNone(challenge.used_at)

    def test_stale_authorization_header_does_not_block_registration(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            otp_response = self.client.post(
                reverse("register-email-otp"),
                {"email": "stale-header@example.com"},
                format="json",
            )

            self.assertEqual(otp_response.status_code, 200)
            otp = sender.call_args.kwargs["otp"]

        res = self.client.post(
            reverse("register-customer"),
            payload(
                email="stale-header@example.com",
                otp=otp,
            ),
            format="json",
            HTTP_AUTHORIZATION="Bearer expired.or.garbage",
        )

        self.assertEqual(res.status_code, 201)

    def test_registration_otp_request_sends_email(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            res = self.client.post(
                reverse("register-email-otp"),
                {"email": "send-test@example.com"},
                format="json",
            )

        self.assertEqual(res.status_code, 200)
        sender.assert_called_once()
        self.assertEqual(
            sender.call_args.kwargs["email"],
            "send-test@example.com",
        )
        self.assertEqual(
            len(sender.call_args.kwargs["otp"]),
            6,
        )

    def test_registration_otp_resend_is_throttled(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            first = self.client.post(
                reverse("register-email-otp"),
                {"email": "cooldown@example.com"},
                format="json",
            )
            second = self.client.post(
                reverse("register-email-otp"),
                {"email": "cooldown@example.com"},
                format="json",
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        sender.assert_called_once()

    def test_registration_otp_delivery_failure_does_not_leave_challenge(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email",
            side_effect=RuntimeError("SMTP unavailable"),
        ):
            res = self.client.post(
                reverse("register-email-otp"),
                {"email": "delivery-failure@example.com"},
                format="json",
            )

        self.assertEqual(res.status_code, 503)
        self.assertFalse(
            RegistrationChallenge.objects.filter(
                email="delivery-failure@example.com"
            ).exists()
        )

    def test_registration_otp_request_is_throttled_per_ip(self):
        cache.clear()

        responses = []

        for index in range(6):
            with mock.patch(
                "apps.authentication.services.send_otp_email"
            ):
                response = self.client.post(
                    reverse("register-email-otp"),
                    {"email": f"rate-{index}@example.com"},
                    format="json",
                )
            responses.append(response.status_code)

        self.assertEqual(responses[:5], [200] * 5)
        self.assertEqual(responses[5], 429)

    def test_existing_email_registration_otp_request_is_generic(self):
        self.register(email="existing-registration@example.com")

        existing_challenge_count = RegistrationChallenge.objects.filter(
            email="existing-registration@example.com",
        ).count()

        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            response = self.client.post(
                reverse("register-email-otp"),
                {"email": "existing-registration@example.com"},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        sender.assert_not_called()

        self.assertEqual(
            RegistrationChallenge.objects.filter(
                email="existing-registration@example.com",
            ).count(),
            existing_challenge_count,
        )


class LoginAndProfileTests(AuthenticationTestCase):
    def setUp(self):
        super().setUp()
        self.register(
            "register-provider",
            email="provider@example.com",
        )

    def login(self, **extra):
        return self.client.post(
            reverse("login"),
            {"phone": "+919876543210", "password": PW, **extra},
            format="json",
        )

    def test_login_returns_tokens_and_user(self):
        res = self.login()
        self.assertEqual(res.status_code, 200)
        self.assertIn("access", res.data)
        self.assertEqual(res.data["user"]["role"], "provider")

    def test_unverified_phone_does_not_block_login(self):
        User.objects.filter(phone="+919876543210").update(
            is_phone_verified=False
        )

        response = self.login()

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["user"]["is_phone_verified"])

    def test_login_accepts_unformatted_phone(self):
        res = self.client.post(
            reverse("login"), {"phone": "98765 43210", "password": PW}, format="json"
        )
        self.assertEqual(res.status_code, 200)

    def test_wrong_password(self):
        res = self.client.post(
            reverse("login"), {"phone": "+919876543210", "password": "nope"}, format="json"
        )
        self.assertEqual(res.status_code, 401)

    def test_portal_mismatch_is_rejected(self):
        self.assertEqual(self.login(portal="customer").status_code, 403)
        self.assertEqual(self.login(portal="provider").status_code, 200)

    def test_profile_needs_token(self):
        self.assertEqual(self.client.get(reverse("profile")).status_code, 401)
        token = self.login().data["access"]
        res = self.client.get(reverse("profile"), HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["role"], "provider")


class LogoutTests(AuthenticationTestCase):
    def setUp(self):
        super().setUp()
        self.register(email="logout@example.com")
    def login(self):
        return self.client.post(
            reverse("login"), {"phone": "+919876543210", "password": PW}, format="json"
        ).data

    def refresh(self, token):
        return self.client.post(reverse("token-refresh"), {"refresh": token}, format="json")

    def test_logout_blacklists_refresh_token(self):
        tokens = self.login()
        self.assertEqual(self.refresh(tokens["refresh"]).status_code, 200)  # works before
        tokens = self.login()
        res = self.client.post(reverse("logout"), {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(res.status_code, 204)
        self.assertEqual(self.refresh(tokens["refresh"]).status_code, 401)

    def test_logout_needs_no_access_token(self):
        tokens = self.login()
        res = self.client.post(
            reverse("logout"),
            {"refresh": tokens["refresh"]},
            format="json",
            HTTP_AUTHORIZATION="Bearer expired.garbage.token",
        )
        self.assertEqual(res.status_code, 204)

    def test_logout_rejects_bad_input_and_double_logout(self):
        tokens = self.login()
        self.assertEqual(self.client.post(reverse("logout"), {}, format="json").status_code, 400)
        bad = self.client.post(reverse("logout"), {"refresh": "garbage"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.client.post(reverse("logout"), {"refresh": tokens["refresh"]}, format="json")
        again = self.client.post(reverse("logout"), {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(again.status_code, 400)

    def test_refresh_rotates_and_old_token_is_rejected(self):
        old = self.login()["refresh"]
        res = self.refresh(old)
        self.assertEqual(res.status_code, 200)
        self.assertNotEqual(res.data["refresh"], old)
        self.assertEqual(self.refresh(old).status_code, 401)       # old one is dead
        self.assertEqual(self.refresh(res.data["refresh"]).status_code, 200)

    def test_logout_all_revokes_every_device(self):
        phone_tokens = self.login()
        laptop_tokens = self.login()
        auth = {"HTTP_AUTHORIZATION": f"Bearer {phone_tokens['access']}"}
        res = self.client.post(reverse("logout-all"), format="json", **auth)
        self.assertEqual(res.status_code, 204)
        self.assertEqual(self.refresh(phone_tokens["refresh"]).status_code, 401)
        self.assertEqual(self.refresh(laptop_tokens["refresh"]).status_code, 401)

    def test_logout_all_requires_authentication(self):
        self.assertEqual(self.client.post(reverse("logout-all")).status_code, 401)

    def test_deactivated_user_is_locked_out_immediately(self):
        tokens = self.login()
        auth = {"HTTP_AUTHORIZATION": f"Bearer {tokens['access']}"}
        self.assertEqual(self.client.get(reverse("profile"), **auth).status_code, 200)
        User.objects.update(is_active=False)
        self.assertEqual(self.client.get(reverse("profile"), **auth).status_code, 401)




class PasswordResetTests(AuthenticationTestCase):
    PHONE = "+919876543210"
    EMAIL = "password-reset@example.com"
    NEW_PW = "An0ther-Str0ng-Pw!"

    def setUp(self):
        super().setUp()
        cache.clear()
        self.register(email=self.EMAIL)
        self.reset_otp = None

    def request_reset(self, email=None):
        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            response = self.client.post(
                reverse("password-reset-request"),
                {"email": email or self.EMAIL},
                format="json",
            )

            if sender.called:
                self.reset_otp = sender.call_args.kwargs["otp"]

        return response

    def confirm(self, new_password=None, otp=None, **overrides):
        password = new_password or self.NEW_PW
        data = {
            "email": self.EMAIL,
            "otp": otp or self.reset_otp or "000000",
            "new_password": password,
            "new_password_confirm": password,
            **overrides,
        }
        return self.client.post(
            reverse("password-reset-confirm"),
            data,
            format="json",
        )

    def login(self, password):
        return self.client.post(
            reverse("login"),
            {"phone": self.PHONE, "password": password},
            format="json",
        )

    def test_full_email_reset_flow(self):
        request = self.request_reset()

        self.assertEqual(request.status_code, 200)
        self.assertIsNotNone(self.reset_otp)

        response = self.confirm()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.login(PW).status_code, 401)
        self.assertEqual(self.login(self.NEW_PW).status_code, 200)

    def test_reset_sends_email_not_sms(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as email_sender:
            response = self.client.post(
                reverse("password-reset-request"),
                {"email": self.EMAIL},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        email_sender.assert_called_once()
        self.assertEqual(
            email_sender.call_args.kwargs["purpose"],
            "password_reset",
        )

    def test_unknown_email_gets_generic_request_response(self):
        known = self.request_reset()
        cache.clear()
        unknown = self.request_reset("unknown-reset@example.com")

        self.assertEqual(known.status_code, 200)
        self.assertEqual(unknown.status_code, 200)
        self.assertEqual(unknown.data, known.data)

    def test_unverified_email_does_not_receive_reset_code(self):
        User.objects.filter(email=self.EMAIL).update(is_email_verified=False)

        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            response = self.client.post(
                reverse("password-reset-request"),
                {"email": self.EMAIL},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        sender.assert_not_called()

    def test_inactive_user_cannot_reset_password(self):
        User.objects.filter(email=self.EMAIL).update(is_active=False)

        response = self.confirm()

        self.assertEqual(response.status_code, 400)
        self.assertTrue(User.objects.get(email=self.EMAIL).check_password(PW))

    def test_invalid_otp_is_rejected(self):
        self.request_reset()

        response = self.confirm(otp="123456")

        self.assertEqual(response.status_code, 400)
        self.assertIn("otp", response.data)
        self.assertTrue(User.objects.get(email=self.EMAIL).check_password(PW))

    def test_password_mismatch_rejected(self):
        self.request_reset()

        response = self.confirm(new_password_confirm="something-else")

        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password_confirm", response.data)

    def test_weak_password_rejected(self):
        self.request_reset()

        response = self.confirm(new_password="123")

        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data)
        self.assertTrue(User.objects.get(email=self.EMAIL).check_password(PW))

    def test_unknown_email_confirm_is_rejected(self):
        self.request_reset()

        response = self.client.post(
            reverse("password-reset-confirm"),
            {
                "email": "unknown-reset@example.com",
                "otp": self.reset_otp,
                "new_password": self.NEW_PW,
                "new_password_confirm": self.NEW_PW,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("otp", response.data)

    def test_reset_revokes_existing_refresh_sessions(self):
        self.request_reset()
        tokens = self.login(PW).data
        self.assertIn("refresh", tokens)

        response = self.confirm()
        self.assertEqual(response.status_code, 200)

        refresh = self.client.post(
            reverse("token-refresh"),
            {"refresh": tokens["refresh"]},
            format="json",
        )
        self.assertEqual(refresh.status_code, 401)

    def test_reset_otp_is_single_use(self):
        self.request_reset()

        first = self.confirm()
        second = self.confirm()

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 400)

    def test_expired_reset_otp_is_rejected(self):
        self.request_reset()

        from apps.authentication.models import OneTimeCode

        OneTimeCode.objects.filter(
            user__email=self.EMAIL,
            purpose=OneTimeCode.Purpose.PASSWORD_RESET,
        ).update(expires_at=timezone.now() - timedelta(seconds=1))

        response = self.confirm()

        self.assertEqual(response.status_code, 400)
        self.assertTrue(User.objects.get(email=self.EMAIL).check_password(PW))

    def test_reset_otp_attempt_limit_is_enforced(self):
        self.request_reset()

        for _ in range(5):
            response = self.confirm(otp="123456")
            self.assertEqual(response.status_code, 400)

        response = self.confirm()

        self.assertEqual(response.status_code, 400)
        self.assertTrue(User.objects.get(email=self.EMAIL).check_password(PW))

    def test_resend_cooldown_prevents_second_email(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            first = self.client.post(
                reverse("password-reset-request"),
                {"email": self.EMAIL},
                format="json",
            )
            second = self.client.post(
                reverse("password-reset-request"),
                {"email": self.EMAIL},
                format="json",
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        sender.assert_called_once()

    def test_request_endpoint_is_throttled_per_ip(self):
        responses = [
            self.client.post(
                reverse("password-reset-request"),
                {"email": self.EMAIL},
                format="json",
            ).status_code
            for _ in range(6)
        ]

        self.assertEqual(responses[:5], [200] * 5)
        self.assertEqual(responses[5], 429)



class EmailVerificationTests(AuthenticationTestCase):
    PHONE = "+919876543210"
    EMAIL = "email-verification@example.com"

    def setUp(self):
        super().setUp()
        cache.clear()

        response = self.register(email=self.EMAIL)
        self.assertEqual(response.status_code, 201)

        # Registration verifies email immediately. Simulate an older account
        # whose email has not yet been verified.
        User.objects.filter(pk=response.data["id"]).update(
            is_email_verified=False,
            is_phone_verified=False,
        )

        login_response = self.client.post(
            reverse("login"),
            {"phone": self.PHONE, "password": PW},
            format="json",
        )
        self.assertEqual(login_response.status_code, 200)

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {login_response.data['access']}"
        )

    def request_otp(self, **kwargs):
        with mock.patch(
            "apps.authentication.services.send_otp_email",
            **kwargs,
        ) as sender:
            response = self.client.post(
                reverse("verify-email-request-otp"),
                {},
                format="json",
            )
            otp = (
                sender.call_args.kwargs["otp"]
                if sender.called
                else None
            )

        return response, otp, sender

    def confirm(self, otp):
        return self.client.post(
            reverse("verify-email-confirm"),
            {"otp": otp},
            format="json",
        )

    def get_user(self):
        return User.objects.get(email=self.EMAIL)

    def test_request_sends_email_verification_otp(self):
        response, otp, sender = self.request_otp()

        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(otp)
        self.assertRegex(otp, r"^\d{6}$")
        sender.assert_called_once()

        self.assertEqual(
            sender.call_args.kwargs["email"],
            self.EMAIL,
        )
        self.assertEqual(
            sender.call_args.kwargs["purpose"],
            "email_verification",
        )

        self.assertTrue(
            OneTimeCode.objects.filter(
                user=self.get_user(),
                purpose=OneTimeCode.Purpose.EMAIL_VERIFICATION,
                used_at__isnull=True,
            ).exists()
        )

    def test_request_uses_email_not_sms(self):
        with (
            mock.patch(
                "apps.authentication.services.send_otp_email"
            ) as email_sender,
        ):
            response = self.client.post(
                reverse("verify-email-request-otp"),
                {},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        email_sender.assert_called_once()

    def test_success_verifies_email_but_not_phone(self):
        _, otp, _ = self.request_otp()
        self.assertIsNotNone(otp)

        response = self.confirm(otp)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["user"]["is_email_verified"])
        self.assertFalse(response.data["user"]["is_phone_verified"])

        user = self.get_user()
        self.assertTrue(user.is_email_verified)
        self.assertFalse(user.is_phone_verified)

    def test_wrong_otp_is_rejected_and_increments_attempts(self):
        _, otp, _ = self.request_otp()
        wrong_otp = "000000" if otp != "000000" else "000001"

        response = self.confirm(wrong_otp)

        self.assertEqual(response.status_code, 400)
        self.assertIn("otp", response.data)

        code = OneTimeCode.objects.get(
            user=self.get_user(),
            purpose=OneTimeCode.Purpose.EMAIL_VERIFICATION,
        )
        self.assertEqual(code.attempts, 1)
        self.assertFalse(self.get_user().is_email_verified)

    def test_expired_otp_is_rejected(self):
        _, otp, _ = self.request_otp()

        OneTimeCode.objects.filter(
            user=self.get_user(),
            purpose=OneTimeCode.Purpose.EMAIL_VERIFICATION,
        ).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )

        response = self.confirm(otp)

        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.get_user().is_email_verified)

    def test_five_wrong_attempts_exhaust_the_code(self):
        _, otp, _ = self.request_otp()
        wrong_otp = "000000" if otp != "000000" else "000001"

        for _ in range(5):
            response = self.confirm(wrong_otp)
            self.assertEqual(response.status_code, 400)

        code = OneTimeCode.objects.get(
            user=self.get_user(),
            purpose=OneTimeCode.Purpose.EMAIL_VERIFICATION,
        )
        self.assertEqual(code.attempts, 5)

        response = self.confirm(otp)

        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.get_user().is_email_verified)

    def test_resend_is_blocked_during_cooldown(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            first = self.client.post(
                reverse("verify-email-request-otp"),
                {},
                format="json",
            )
            second = self.client.post(
                reverse("verify-email-request-otp"),
                {},
                format="json",
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        sender.assert_called_once()

    def test_email_delivery_failure_leaves_no_usable_code(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email",
            side_effect=RuntimeError("SMTP unavailable"),
        ):
            response = self.client.post(
                reverse("verify-email-request-otp"),
                {},
                format="json",
            )

        self.assertEqual(response.status_code, 503)
        self.assertFalse(
            OneTimeCode.objects.filter(
                user=self.get_user(),
                purpose=OneTimeCode.Purpose.EMAIL_VERIFICATION,
                used_at__isnull=True,
            ).exists()
        )

    def test_already_verified_email_cannot_request_another_code(self):
        User.objects.filter(email=self.EMAIL).update(
            is_email_verified=True
        )

        response = self.client.post(
            reverse("verify-email-request-otp"),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_confirmation_requires_authentication(self):
        _, otp, _ = self.request_otp()
        self.assertIsNotNone(otp)

        self.client.credentials()

        response = self.confirm(otp)

        self.assertEqual(response.status_code, 401)
        self.assertFalse(self.get_user().is_email_verified)

    def test_request_requires_authentication(self):
        self.client.credentials()

        response = self.client.post(
            reverse("verify-email-request-otp"),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    def test_confirmation_verifies_email(self):
        _, otp, _ = self.request_otp()

        response = self.confirm(otp)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["user"]["is_email_verified"])

    def test_profile_exposes_email_verification_state(self):
        response = self.client.get(reverse("profile"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("is_email_verified", response.data)
        self.assertFalse(response.data["is_email_verified"])


class ChangePasswordTests(AuthenticationTestCase):
    PHONE = "+919876543210"
    EMAIL = "change-password@example.com"
    NEW_PW = "An0ther-Str0ng-Pw!"

    def setUp(self):
        super().setUp()
        cache.clear()

        response = self.register(email=self.EMAIL)
        self.assertEqual(response.status_code, 201)

        login_response = self.login(PW)
        self.assertEqual(login_response.status_code, 200)

        self.tokens = login_response.data
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {self.tokens['access']}"
        )

    def login(self, password):
        return self.client.post(
            reverse("login"),
            {"phone": self.PHONE, "password": password},
            format="json",
        )

    def request_otp(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            response = self.client.post(
                reverse("change-password-request-otp"),
                {},
                format="json",
            )
            otp = (
                sender.call_args.kwargs["otp"]
                if sender.called
                else None
            )
        return response, otp, sender

    def confirm(self, otp, new_password=None, **overrides):
        password = new_password or self.NEW_PW
        data = {
            "otp": otp,
            "new_password": password,
            "new_password_confirm": password,
            **overrides,
        }
        return self.client.post(
            reverse("change-password"),
            data,
            format="json",
        )

    def refresh(self, token):
        return self.client.post(
            reverse("token-refresh"),
            {"refresh": token},
            format="json",
        )

    def test_request_sends_email_otp(self):
        response, otp, sender = self.request_otp()

        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(otp)
        self.assertEqual(len(otp), 6)
        sender.assert_called_once()
        self.assertEqual(
            sender.call_args.kwargs["email"],
            self.EMAIL,
        )
        self.assertEqual(
            sender.call_args.kwargs["purpose"],
            "change_password",
        )

    def test_request_sends_email_not_sms(self):
        with (
            mock.patch(
                "apps.authentication.services.send_otp_email"
            ) as email_sender,
        ):
            response = self.client.post(
                reverse("change-password-request-otp"),
                {},
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        email_sender.assert_called_once()

    def test_resend_is_blocked_during_cooldown(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            first = self.client.post(
                reverse("change-password-request-otp"),
                {},
                format="json",
            )
            second = self.client.post(
                reverse("change-password-request-otp"),
                {},
                format="json",
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 429)
        sender.assert_called_once()

    def test_email_delivery_failure_does_not_leave_usable_code(self):
        with mock.patch(
            "apps.authentication.services.send_otp_email",
            side_effect=RuntimeError("SMTP unavailable"),
        ):
            response = self.client.post(
                reverse("change-password-request-otp"),
                {},
                format="json",
            )

        self.assertEqual(response.status_code, 503)
        self.assertFalse(
            OneTimeCode.objects.filter(
                user__email=self.EMAIL,
                purpose=OneTimeCode.Purpose.CHANGE_PASSWORD,
                used_at__isnull=True,
            ).exists()
        )

    def test_success_changes_password(self):
        _, otp, _ = self.request_otp()
        self.assertIsNotNone(otp)

        response = self.confirm(otp)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.login(PW).status_code, 401)
        self.assertEqual(self.login(self.NEW_PW).status_code, 200)

    def test_wrong_otp_is_rejected_without_changing_password(self):
        _, otp, _ = self.request_otp()
        wrong_otp = "000000" if otp != "000000" else "000001"

        response = self.confirm(wrong_otp)

        self.assertEqual(response.status_code, 400)
        self.assertIn("otp", response.data)
        self.assertTrue(User.objects.get(email=self.EMAIL).check_password(PW))

    def test_otp_is_single_use(self):
        _, otp, _ = self.request_otp()

        first = self.confirm(otp)
        second = self.confirm(otp)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 400)

    def test_expired_otp_is_rejected(self):
        _, otp, _ = self.request_otp()

        OneTimeCode.objects.filter(
            user__email=self.EMAIL,
            purpose=OneTimeCode.Purpose.CHANGE_PASSWORD,
        ).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )

        response = self.confirm(otp)

        self.assertEqual(response.status_code, 400)
        self.assertTrue(User.objects.get(email=self.EMAIL).check_password(PW))

    def test_otp_attempt_limit_is_enforced(self):
        _, otp, _ = self.request_otp()
        wrong_otp = "000000" if otp != "000000" else "000001"

        for _ in range(5):
            response = self.confirm(wrong_otp)
            self.assertEqual(response.status_code, 400)

        response = self.confirm(otp)
        self.assertEqual(response.status_code, 400)
        self.assertTrue(User.objects.get(email=self.EMAIL).check_password(PW))

    def test_password_confirmation_mismatch_is_rejected(self):
        _, otp, _ = self.request_otp()

        response = self.confirm(
            otp,
            new_password_confirm="something-else",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password_confirm", response.data)

    def test_new_password_must_differ(self):
        _, otp, _ = self.request_otp()

        response = self.confirm(
            otp,
            new_password=PW,
            new_password_confirm=PW,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data)

    def test_weak_password_is_rejected(self):
        _, otp, _ = self.request_otp()

        response = self.confirm(
            otp,
            new_password="123",
            new_password_confirm="123",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data)
        self.assertTrue(User.objects.get(email=self.EMAIL).check_password(PW))

    def test_unverified_email_cannot_request_code(self):
        User.objects.filter(email=self.EMAIL).update(
            is_email_verified=False
        )

        with mock.patch(
            "apps.authentication.services.send_otp_email"
        ) as sender:
            response = self.client.post(
                reverse("change-password-request-otp"),
                {},
                format="json",
            )

        self.assertEqual(response.status_code, 400)
        sender.assert_not_called()

    def test_request_requires_authentication(self):
        self.client.credentials()

        response = self.client.post(
            reverse("change-password-request-otp"),
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 401)

    def test_confirmation_requires_authentication(self):
        self.client.credentials()

        response = self.confirm("123456")

        self.assertEqual(response.status_code, 401)

    def test_password_change_revokes_old_sessions_and_returns_new_tokens(self):
        other_device = self.login(PW)
        self.assertEqual(other_device.status_code, 200)

        _, otp, _ = self.request_otp()
        response = self.confirm(otp)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.refresh(self.tokens["refresh"]).status_code,
            401,
        )
        self.assertEqual(
            self.refresh(other_device.data["refresh"]).status_code,
            401,
        )
        self.assertEqual(
            self.refresh(response.data["refresh"]).status_code,
            200,
        )

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}"
        )
        self.assertEqual(
            self.client.get(reverse("profile")).status_code,
            200,
        )
