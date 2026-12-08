import logging

logger = logging.getLogger(__name__)


def send_otp_email(email: str, otp: str, purpose: str, full_name: str = "") -> None:
    """
    Send a Joli one-time password through Django's configured email backend.

    Raises delivery exceptions so the calling service can handle a failed send.
    Never logs the OTP or the recipient's complete email address.
    """
    from html import escape

    from django.core.mail import EmailMultiAlternatives
    from django.core.validators import validate_email

    recipient = (email or "").strip().lower()

    # Validate the destination before attempting delivery.
    validate_email(recipient)

    purpose_labels = {
        "registration": "email verification",
        "password_reset": "password reset",
        "change_password": "password change",
        "phone_change": "phone number change",
        "email_change_current": "email change verification",
        "email_change_new": "new email verification",
        "phone_verification": "email verification",
    }

    purpose_label = purpose_labels.get(purpose, "account verification")
    subject = f"Your Joli {purpose_label} code"

    display_name = (full_name or "").strip()
    safe_name = escape(display_name) if display_name else "there"

    text_body = (
        f"Hello {display_name or 'there'},\n\n"
        f"Your Joli {purpose_label} code is: {otp}\n\n"
        "This code expires in 10 minutes.\n"
        "Do not share this code with anyone.\n\n"
        "If you did not request this code, you can ignore this email.\n\n"
        "Regards,\n"
        "Joli Team"
    )

    html_body = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Joli verification code</title>
    </head>
    <body style="margin:0;padding:24px;background:#f5f6f8;
                 font-family:Arial,sans-serif;color:#202124;">
        <div style="max-width:480px;margin:0 auto;background:#ffffff;
                    padding:32px;border:1px solid #e5e7eb;">
            <h1 style="margin:0 0 24px;color:#202124;">Joli</h1>

            <p>Hello {safe_name},</p>

            <p>Your Joli {purpose_label} code is:</p>

            <div style="margin:24px 0;padding:18px;background:#f5f6f8;
                        text-align:center;font-size:30px;font-weight:bold;
                        letter-spacing:8px;color:#202124;">
                {escape(str(otp))}
            </div>

            <p>This code expires in <strong>10 minutes</strong>.</p>

            <p style="color:#b42318;">
                Never share this code with anyone.
            </p>

            <p>If you did not request this code, you can ignore this email.</p>

            <hr style="border:0;border-top:1px solid #e5e7eb;margin:28px 0;">

            <p style="font-size:13px;color:#667085;">
                Regards,<br>Joli Team
            </p>
        </div>
    </body>
    </html>
    """

    message = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=None,  # Uses DEFAULT_FROM_EMAIL.
        to=[recipient],
    )
    message.attach_alternative(html_body, "text/html")

    try:
        sent_count = message.send(fail_silently=False)

        if sent_count != 1:
            logger.error(
                "Email backend did not confirm OTP delivery to recipient %s.",
                recipient.split("@")[-1],
            )
            raise RuntimeError("The email backend did not confirm message delivery.")

        logger.info(
            "Joli OTP email accepted by the configured email backend "
            "for recipient domain %s.",
            recipient.split("@")[-1],
        )

    except Exception as exc:
        logger.error(
            "Failed to send Joli OTP email to recipient domain %s "
            "(error type: %s).",
            recipient.split("@")[-1],
            type(exc).__name__,
        )

        raise