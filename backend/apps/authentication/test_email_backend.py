from unittest.mock import Mock, patch

from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMultiAlternatives
from django.test import SimpleTestCase, override_settings

from apps.authentication.email_backend import BrevoEmailBackend


@override_settings(
    BREVO_API_KEY="test-brevo-api-key",
    EMAIL_TIMEOUT=10,
)
class BrevoEmailBackendTests(SimpleTestCase):

    def make_message(self):
        message = EmailMultiAlternatives(
            subject="Joli verification code",
            body="Your verification code is 123456.",
            from_email="Joli <verified@example.com>",
            to=["customer@example.com"],
        )
        message.attach_alternative(
            "<p>Your verification code is <strong>123456</strong>.</p>",
            "text/html",
        )
        return message

    @patch("apps.authentication.email_backend.requests.post")
    def test_sends_email_through_brevo_api(self, mock_post):
        response = Mock()
        response.raise_for_status.return_value = None
        mock_post.return_value = response

        backend = BrevoEmailBackend()
        result = backend.send_messages([self.make_message()])

        self.assertEqual(result, 1)
        mock_post.assert_called_once()

        call_kwargs = mock_post.call_args.kwargs
        self.assertEqual(
            call_kwargs["headers"]["api-key"],
            "test-brevo-api-key",
        )
        self.assertEqual(call_kwargs["timeout"], 10)

        payload = call_kwargs["json"]
        self.assertEqual(
            payload["sender"]["email"],
            "verified@example.com",
        )
        self.assertEqual(
            payload["to"],
            [{"email": "customer@example.com"}],
        )
        self.assertIn("htmlContent", payload)

    @override_settings(BREVO_API_KEY="")
    def test_missing_api_key_raises_configuration_error(self):
        backend = BrevoEmailBackend()

        with self.assertRaises(ImproperlyConfigured):
            backend.send_messages([self.make_message()])

    @patch("apps.authentication.email_backend.requests.post")
    def test_brevo_api_failure_is_propagated(self, mock_post):
        response = Mock()
        response.raise_for_status.side_effect = Exception(
            "Simulated Brevo API failure"
        )
        mock_post.return_value = response

        backend = BrevoEmailBackend()

        with self.assertRaisesRegex(Exception, "Simulated Brevo API failure"):
            backend.send_messages([self.make_message()])
