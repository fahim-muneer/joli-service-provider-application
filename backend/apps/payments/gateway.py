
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


def create_refund(
    *,
    gateway_payment_id,
    amount_paise,
    idempotency_key,
    notes=None,
):
    """Submit an idempotent refund request to Razorpay."""

    if not gateway_payment_id:
        raise RazorpayGatewayError(
            "The Razorpay payment ID is missing."
        )

    if not isinstance(amount_paise, int) or amount_paise <= 0:
        raise RazorpayGatewayError(
            "The refund amount must be a positive integer in paise."
        )

    if (
        not idempotency_key
        or len(idempotency_key) < 10
        or len(idempotency_key) > 100
        or not all(
            character.isalnum() or character in "-_"
            for character in idempotency_key
        )
    ):
        raise RazorpayGatewayError(
            "The Razorpay refund idempotency key is invalid."
        )

    client = get_client()

    try:
        response = client.payment.refund(
            gateway_payment_id,
            {
                "amount": amount_paise,
                "notes": notes or {},
            },
            headers={
                "X-Refund-Idempotency": idempotency_key,
            },
        )
    except Exception as exc:
        raise RazorpayGatewayError(
            "Razorpay refund submission failed or its outcome is unknown."
        ) from exc

    if not isinstance(response, dict) or not response.get("id"):
        raise RazorpayGatewayError(
            "Razorpay returned an invalid refund response."
        )

    return response


def fetch_refund(gateway_refund_id):
    """Fetch the latest refund status from Razorpay."""

    if not gateway_refund_id:
        raise RazorpayGatewayError(
            "The Razorpay refund ID is missing."
        )

    client = get_client()

    try:
        response = client.refund.fetch(gateway_refund_id)
    except Exception as exc:
        raise RazorpayGatewayError(
            "Unable to retrieve the Razorpay refund status."
        ) from exc

    if not isinstance(response, dict) or not response.get("id"):
        raise RazorpayGatewayError(
            "Razorpay returned an invalid refund status response."
        )

    return response

def fetch_payment(gateway_payment_id):
    """Fetch the authoritative payment status from Razorpay."""
    if not gateway_payment_id:
        raise RazorpayGatewayError(
            "The Razorpay payment ID is missing."
        )

    client = get_client()

    try:
        response = client.payment.fetch(gateway_payment_id)
    except Exception as exc:
        raise RazorpayGatewayError(
            "Unable to retrieve the Razorpay payment status."
        ) from exc

    if not isinstance(response, dict) or not response.get("id"):
        raise RazorpayGatewayError(
            "Razorpay returned an invalid payment response."
        )

    return response