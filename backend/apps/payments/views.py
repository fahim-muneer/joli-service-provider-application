from decimal import Decimal
import json
from django.db.models import Q, Count, Sum
from django.conf import settings
from django.shortcuts import get_object_or_404

from apps.payments.serializers import (
    BalancePaymentCreateSerializer,
    CashPaymentConfirmationSerializer,
    PaymentSerializer,
    PaymentDetailSerializer,
    AdminPaymentPolicySerializer,
    RefundRequestSerializer,
    RefundSerializer,
)
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.payments.gateway import (
    RazorpayGatewayError,
    verify_webhook_signature,
)
from apps.bookings.models import Booking
from apps.payments.models import Payment, PaymentPolicy, Refund
from apps.payments.serializers import (
    BalancePaymentCreateSerializer,
    CashPaymentConfirmationSerializer,
    PaymentSerializer,
    AdminPaymentPolicySerializer,
    PaymentRefundDetailSerializer,
)
from apps.payments.services import (
    confirm_cash_payment,
    create_invoice_balance_payment,
    create_razorpay_order,
    process_razorpay_webhook,
    verify_razorpay_payment,
    create_admin_refund_request,
    process_admin_razorpay_refund,
    confirm_cash_refund,
    mark_refund_cancelled,
)
from apps.users.permissions import (
    IsAdminRole,
    IsCustomerRole,
)

import logging

class CreateInvoiceBalancePaymentView(APIView):
    """Create or reuse a payment for an invoice's remaining balance."""

    permission_classes = [IsCustomerRole]

    def post(self, request, invoice_id):
        serializer = BalancePaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        payment, created = create_invoice_balance_payment(
            invoice_id=invoice_id,
            customer=request.user,
            method=serializer.validated_data["method"],
        )

        return Response(
            {
                "payment": PaymentSerializer(payment).data,
                "created": created,
                "message": (
                    "Balance payment created."
                    if created
                    else "Existing balance payment reused."
                ),
            },
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            ),
        )



class CreateRazorpayOrderView(APIView):
    """Create a Razorpay order for the authenticated customer's payment."""

    permission_classes = [IsCustomerRole]

    def post(self, request, pk):
        payment = get_object_or_404(
            Payment.objects.select_related("booking"),
            pk=pk,
            booking__customer=request.user,
        )

        order = create_razorpay_order(payment=payment)

        return Response(
            {
                "payment_id": payment.pk,
                "key_id": settings.RAZORPAY_KEY_ID,
                "order_id": order["id"],
                "amount": order["amount"],
                "currency": order["currency"],
            },
            status=status.HTTP_200_OK,
        )


class VerifyRazorpayPaymentView(APIView):
    """Verify the signature returned by Razorpay Checkout."""

    permission_classes = [IsCustomerRole]

    def post(self, request, pk):
        payment = get_object_or_404(
            Payment.objects.select_related("booking"),
            pk=pk,
            booking__customer=request.user,
        )

        order_id = request.data.get("razorpay_order_id")
        payment_id = request.data.get("razorpay_payment_id")
        signature = request.data.get("razorpay_signature")

        if not all((order_id, payment_id, signature)):
            return Response(
                {"detail": "Order ID, payment ID and signature are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        verified_payment = verify_razorpay_payment(
            payment=payment,
            razorpay_order_id=order_id,
            razorpay_payment_id=payment_id,
            razorpay_signature=signature,
        )

        return Response(
            {
                "payment_id": verified_payment.pk,
                "status": verified_payment.status,
                "message": (
                    "Payment captured successfully."
                    if verified_payment.status == Payment.Status.CAPTURED
                    else (
                        "Payment is authorized. Waiting for capture confirmation."
                        if verified_payment.status == Payment.Status.AUTHORIZED
                        else "Payment verification completed."
                    )
                ),
            },
            status=status.HTTP_200_OK,
        )
class PaymentHistoryView(generics.ListAPIView):
    """List payments belonging only to the authenticated customer."""

    serializer_class = PaymentSerializer
    permission_classes = [IsCustomerRole]

    def get_queryset(self):
        return (
            Payment.objects
            .filter(booking__customer=self.request.user)
            .select_related("booking")
            .order_by("-created_at", "-id")
        )


class AdminPaymentListView(generics.ListAPIView):
    """Admin payment overview with optional filters."""

    serializer_class = PaymentSerializer
    permission_classes = [IsAdminRole]

    def get_queryset(self):
        queryset = (
            Payment.objects
            .select_related("booking", "booking__customer")
            .all()
            .order_by("-created_at", "-id")
        )

        payment_status = self.request.query_params.get("status")
        method = self.request.query_params.get("method")
        booking_reference = self.request.query_params.get(
            "booking_reference"
        )
        search = self.request.query_params.get("search", "").strip()

        valid_statuses = Payment.Status.values
        valid_methods = Payment.Method.values

        if payment_status in valid_statuses:
            queryset = queryset.filter(status=payment_status)

        if method in valid_methods:
            queryset = queryset.filter(method=method)

        if booking_reference:
            queryset = queryset.filter(
                booking__reference__icontains=booking_reference.strip()
            )

        if search:
            queryset = queryset.filter(
                Q(booking__reference__icontains=search)
                | Q(booking__customer__full_name__icontains=search)
                | Q(booking__customer__phone__icontains=search)
                | Q(gateway_payment_id__icontains=search)
                | Q(gateway_order_id__icontains=search)
            )

        return queryset

class AdminDashboardSummaryView(APIView):
    """Database-backed booking and customer-payment metrics for admins."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        booking_counts = {
            row["status"]: row["count"]
            for row in Booking.objects.values("status").annotate(count=Count("id"))
        }
        payment_counts = {
            row["status"]: row["count"]
            for row in Payment.objects.values("status").annotate(count=Count("id"))
        }

        collected_statuses = (
            Payment.Status.CAPTURED,
            Payment.Status.PARTIALLY_REFUNDED,
            Payment.Status.REFUNDED,
        )

        gross_by_currency = {
            row["currency"]: row["total"] or Decimal("0.00")
            for row in (
                Payment.objects
                .filter(status__in=collected_statuses)
                .values("currency")
                .annotate(total=Sum("amount"))
            )
        }
        refunded_by_currency = {
            row["currency"]: row["total"] or Decimal("0.00")
            for row in (
                Refund.objects
                .filter(status=Refund.Status.SUCCEEDED)
                .values("currency")
                .annotate(total=Sum("amount"))
            )
        }

        currencies = sorted(set(gross_by_currency) | set(refunded_by_currency))
        collections = []

        for currency in currencies:
            gross = gross_by_currency.get(currency, Decimal("0.00"))
            refunded = refunded_by_currency.get(currency, Decimal("0.00"))
            net = gross - refunded

            collections.append({
                "currency": currency,
                "gross_collected": format(gross, ".2f"),
                "refunded": format(refunded, ".2f"),
                "net_collected": format(net, ".2f"),
            })

        return Response({
            "bookings": {
                "total": sum(booking_counts.values()),
                "by_status": {
                    status: booking_counts.get(status, 0)
                    for status in Booking.Status.values
                },
            },
            "payments": {
                "total": sum(payment_counts.values()),
                "by_status": {
                    status: payment_counts.get(status, 0)
                    for status in Payment.Status.values
                },
            },
            "collections": collections,
        })


class AdminPaymentDetailView(generics.RetrieveAPIView):
    """Retrieve one payment and its related transaction records for admins."""

    serializer_class = PaymentDetailSerializer
    permission_classes = [IsAdminRole]
    lookup_field = "pk"

    def get_queryset(self):
        return (
            Payment.objects
            .select_related(
                "booking",
                "booking__customer",
                "plan",
            )
            .prefetch_related(
                "attempts",
                "refunds",
            )
        )

class ConfirmCashPaymentView(APIView):
    """Allow an admin to confirm physical cash received by Joli."""

    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        serializer = CashPaymentConfirmationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        payment = get_object_or_404(Payment, pk=pk)

        confirmed_payment = confirm_cash_payment(
            payment_id=payment.pk,
            admin_user=request.user,
            receipt_reference=serializer.validated_data["receipt_reference"],
        )

        return Response(
            PaymentSerializer(confirmed_payment).data,
            status=status.HTTP_200_OK,
        )


class RazorpayWebhookView(APIView):
    """Receive and verify Razorpay webhook events."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        raw_body = request._request.body
        signature = request.headers.get("X-Razorpay-Signature")
        event_id = request.headers.get("X-Razorpay-Event-Id")
        logger = logging.getLogger(__name__)

        logger.warning(
            "Razorpay webhook received: event_id_present=%s, "
            "signature_present=%s, content_type=%s",
            bool(event_id),
            bool(signature),
            request.content_type,
        )
        if not signature or not event_id:
            return Response(
                {"detail": "Webhook signature and event ID are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            verify_webhook_signature(
                body=raw_body,
                signature=signature,
            )
        except RazorpayGatewayError:
            logger.exception(
                "Razorpay webhook signature verification failed."
            )
            return Response(
                {"detail": "Invalid Razorpay webhook signature."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return Response(
                {"detail": "Invalid webhook JSON payload."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        event_type = payload.get("event")

        if not event_type:
            return Response(
                {"detail": "Webhook event type is missing."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            result = process_razorpay_webhook(
                event_id=event_id,
                event_type=event_type,
                payload=payload,
            )
        except ValidationError as exc:
            return Response(
                {"detail": exc.detail},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {"status": result},
            status=status.HTTP_200_OK,
        )

class AdminCreateRefundRequestView(APIView):
    """Allow an admin to reserve a refund against a captured payment."""

    permission_classes = [IsAdminRole]

    def post(self, request, payment_id):
        idempotency_key = request.headers.get("Idempotency-Key", "").strip()

        if not idempotency_key:
            return Response(
                {"detail": "The Idempotency-Key header is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if len(idempotency_key) > 100:
            return Response(
                {"detail": "Idempotency-Key cannot exceed 100 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = RefundRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        refund, created = create_admin_refund_request(
            payment_id=payment_id,
            admin_user=request.user,
            idempotency_key=idempotency_key,
            service_amount=serializer.validated_data["service_amount"],
            tax_amount=serializer.validated_data["tax_amount"],
            reason=serializer.validated_data["reason"],
        )

        return Response(
            {
                "refund": RefundSerializer(refund).data,
                "created": created,
                "message": (
                    "Refund request created and amount reserved."
                    if created
                    else "Existing refund request returned."
                ),
            },
            status=(
                status.HTTP_201_CREATED
                if created
                else status.HTTP_200_OK
            ),
        )

class AdminProcessRazorpayRefundView(APIView):
    """Submit or safely retry a Razorpay refund."""

    permission_classes = [IsAdminRole]

    def post(self, request, refund_id):
        try:
            refund = process_admin_razorpay_refund(
                refund_id=refund_id,
                admin_user=request.user,
            )
        except RazorpayGatewayError as exc:
            return Response(
                {
                    "detail": str(exc),
                    "refund_status": "processing",
                    "message": (
                        "The gateway outcome is not confirmed. "
                        "Check the refund status before retrying."
                    ),
                },
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response(
            {
                "refund": PaymentRefundDetailSerializer(refund).data,
                "message": "Razorpay refund status checked successfully.",
            },
            status=status.HTTP_200_OK,
        )


class AdminConfirmCashRefundView(APIView):
    """Confirm that a cash refund has actually been returned."""

    permission_classes = [IsAdminRole]

    def post(self, request, refund_id):
        refund, created = confirm_cash_refund(
            refund_id=refund_id,
            admin_user=request.user,
        )

        return Response(
            {
                "refund": PaymentRefundDetailSerializer(refund).data,
                "confirmed": created,
                "message": (
                    "Cash refund confirmed."
                    if created
                    else "Cash refund was already confirmed."
                ),
            },
            status=status.HTTP_200_OK,
        )


class AdminCancelRefundView(APIView):
    """Cancel a refund that has not entered processing."""

    permission_classes = [IsAdminRole]

    def post(self, request, refund_id):
        refund, cancelled = mark_refund_cancelled(
            refund_id=refund_id,
            admin_user=request.user,
        )

        return Response(
            {
                "refund": PaymentRefundDetailSerializer(refund).data,
                "cancelled": cancelled,
                "message": (
                    "Refund request cancelled."
                    if cancelled
                    else "Refund request was already cancelled."
                ),
            },
            status=status.HTTP_200_OK,
        )

class AdminPaymentPolicyListCreateView(generics.ListCreateAPIView):
    """List payment policies or create a policy for a new scope."""

    serializer_class = AdminPaymentPolicySerializer
    permission_classes = [IsAdminRole]

    def get_queryset(self):
        return PaymentPolicy.objects.select_related("service").order_by(
            "-is_global",
            "service__name",
        )


class AdminPaymentPolicyDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update an existing payment policy."""

    serializer_class = AdminPaymentPolicySerializer
    permission_classes = [IsAdminRole]
    queryset = PaymentPolicy.objects.select_related("service")