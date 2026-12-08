import base64
import logging
from email.utils import parseaddr

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoEmailBackend(BaseEmailBackend):
    """
    Django email backend using Brevo's transactional email HTTPS API.
    """

    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        self.api_key = getattr(settings, "BREVO_API_KEY", "").strip()
        self.timeout = getattr(settings, "EMAIL_TIMEOUT", 15)

    def send_messages(self, email_messages):
        if not email_messages:
            return 0

        if not self.api_key:
            raise ImproperlyConfigured(
                "BREVO_API_KEY is required for Brevo email delivery."
            )

        sent_count = 0

        for message in email_messages:
            try:
                if self._send(message):
                    sent_count += 1
            except Exception:
                logger.exception("Brevo email delivery failed.")

                if not self.fail_silently:
                    raise

        return sent_count

    def _send(self, message):
        sender_name, sender_email = parseaddr(message.from_email)

        if not sender_email:
            raise ImproperlyConfigured(
                "A valid DEFAULT_FROM_EMAIL is required."
            )

        recipients = [
            {"email": address}
            for address in message.to
        ]

        if not recipients:
            return False

        payload = {
            "sender": {
                "name": sender_name or "Joli",
                "email": sender_email,
            },
            "to": recipients,
            "subject": message.subject,
            "textContent": message.body,
        }

        html_content = next(
            (
                content
                for content, content_type in getattr(
                    message, "alternatives", []
                )
                if content_type == "text/html"
            ),
            None,
        )

        if html_content:
            payload["htmlContent"] = html_content

        if message.cc:
            payload["cc"] = [
                {"email": address} for address in message.cc
            ]

        if message.bcc:
            payload["bcc"] = [
                {"email": address} for address in message.bcc
            ]

        if message.reply_to:
            reply_name, reply_email = parseaddr(message.reply_to[0])
            payload["replyTo"] = {
                "email": reply_email,
                **({"name": reply_name} if reply_name else {}),
            }

        attachments = []

        for attachment in message.attachments:
            if isinstance(attachment, tuple):
                filename, content, mimetype = attachment
                if isinstance(content, str):
                    content = content.encode("utf-8")
            else:
                filename = attachment.get_filename() or "attachment"
                content = attachment.as_bytes()
                mimetype = attachment.get_content_type()

            attachments.append({
                "name": filename,
                "content": base64.b64encode(content).decode("ascii"),
            })

        if attachments:
            payload["attachment"] = attachments

        response = requests.post(
            BREVO_API_URL,
            json=payload,
            headers={
                "api-key": self.api_key,
                "accept": "application/json",
                "content-type": "application/json",
            },
            timeout=self.timeout,
        )

        response.raise_for_status()

        logger.info("Brevo accepted an outgoing email.")
        return True
