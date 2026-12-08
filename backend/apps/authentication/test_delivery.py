from unittest import mock

from django.core import mail
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, override_settings

from apps.authentication.delivery import send_otp_email


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="Joli <no-reply@example.com>",
)
class OTPEmailDeliveryTests(SimpleTestCase):

    def setUp(self):
        mail.outbox.clear()

    def test_sends_registration_otp_email(self):
        send_otp_email(
            email="customer@example.com",
            otp="123456",
            purpose="registration",
            full_name="Test Customer",
        )

        self.assertEqual(len(mail.outbox), 1)

        message = mail.outbox[0]

        self.assertEqual(message.to, ["customer@example.com"])
        self.assertEqual(
            message.from_email,
            "Joli <no-reply@example.com>",
        )
        self.assertIn("Joli", message.subject)
        self.assertIn("123456", message.body)
        self.assertIn("Test Customer", message.body)

        html_alternatives = [
            content
            for content, content_type in message.alternatives
            if content_type == "text/html"
        ]

        self.assertEqual(len(html_alternatives), 1)
        self.assertIn("123456", html_alternatives[0])

    def test_sends_password_reset_email(self):
        send_otp_email(
            email="customer@example.com",
            otp="654321",
            purpose="password_reset",
        )

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("password reset", mail.outbox[0].subject.lower())
        self.assertIn("654321", mail.outbox[0].body)

    def test_normalizes_recipient_email(self):
        send_otp_email(
            email="  CUSTOMER@Example.COM ",
            otp="123456",
            purpose="registration",
        )

        self.assertEqual(
            mail.outbox[0].to,
            ["customer@example.com"],
        )

    def test_rejects_invalid_email(self):
        with self.assertRaises(ValidationError):
            send_otp_email(
                email="not-an-email",
                otp="123456",
                purpose="registration",
            )

        self.assertEqual(len(mail.outbox), 0)

    def test_smtp_delivery_failure_is_raised(self):
        with mock.patch(
            "django.core.mail.backends.locmem.EmailBackend.send_messages",
            side_effect=OSError("Simulated SMTP failure"),
        ):
            with self.assertRaises(OSError):
                send_otp_email(
                    email="customer@example.com",
                    otp="123456",
                    purpose="registration",
                )

    def test_html_escapes_user_name(self):
        send_otp_email(
            email="customer@example.com",
            otp="123456",
            purpose="registration",
            full_name="<script>alert('test')</script>",
        )

        html_body = mail.outbox[0].alternatives[0][0]

        self.assertNotIn("<script>", html_body)
        self.assertIn("&lt;script&gt;", html_body)