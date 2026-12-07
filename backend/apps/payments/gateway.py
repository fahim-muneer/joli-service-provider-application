
import razorpay

from django.conf import settings


class RazorpayGatewayError(Exception):
    """Raised when Razorpay cannot complete a gateway operation."""


def get_client():
    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        raise RazorpayGatewayError(
            "Razorpay credentials are not configured."
        )

    return razorpay.Client(
        auth=(
            settings.RAZORPAY_KEY_ID,
            settings.RAZORPAY_KEY_SECRET,
        )
    )


def create_order(*, amount_paise, currency, receipt, notes):
    """Create a Razorpay order using server-side payment details."""

    client = get_client()

    try:
        order = client.order.create(
            data={
                "amount": amount_paise,
                "currency": currency,
                "receipt": receipt,
                "notes": notes,
            }
        )
    except Exception as exc:
        raise RazorpayGatewayError(
            "Razorpay could not create the order."
        ) from exc

    if not isinstance(order, dict) or not order.get("id"):
        raise RazorpayGatewayError(
            "Razorpay returned an invalid order response."
        )

    return order


def verify_payment_signature(*, order_id, payment_id, signature):
    """Verify the signature returned by Razorpay Checkout."""

    client = get_client()

    try:
        client.utility.verify_payment_signature({
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": signature,
        })
    except Exception as exc:
        raise RazorpayGatewayError(
            "Razorpay payment signature verification failed."
        ) from exc

    return True



def verify_webhook_signature(*, body, signature):
    """Verify a webhook using its original raw request body."""

    if not settings.RAZORPAY_WEBHOOK_SECRET:
        raise RazorpayGatewayError(
            "Razorpay webhook secret is not configured."
        )

    client = get_client()

    try:
        # The Razorpay Python SDK expects a string, not bytes.
        # Decoding and re-encoding UTF-8 preserves the original
        # request bytes used for signature verification.
        body_text = (
            body.decode("utf-8")
            if isinstance(body, bytes)
            else body
        )

        client.utility.verify_webhook_signature(
            body_text,
            signature,
            settings.RAZORPAY_WEBHOOK_SECRET,
        )

    except Exception as exc:
        raise RazorpayGatewayError(
            "Razorpay webhook signature verification failed."
        ) from exc

    return True
