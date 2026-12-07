
from django.shortcuts import get_object_or_404



from django.db.models import F, Sum, Value, DecimalField
from django.db.models.functions import Greatest





from apps.providers import selectors as provider_selectors
from apps.users.permissions import IsProviderRole


from rest_framework import generics, status
from rest_framework.exceptions import ValidationError,NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.commissions.models import (ProviderPayout,CommissionRule,    ProviderEarning,
    ProviderPayoutItem,
    ProviderBalanceTransaction,
    ProviderPayoutRecoveryItem,)
from apps.commissions.serializers import (
    ProviderPayoutCreateSerializer,
    ProviderPayoutSerializer,
    ProviderPayoutConfirmSerializer,
    ProviderPayoutFailSerializer,
    AdminCommissionRuleSerializer,
        ProviderPaymentEarningSerializer,
    ProviderPaymentPayoutSerializer,
    ProviderBalanceTransactionSerializer,
)
from apps.commissions.services import (
    create_provider_payout_draft,
    start_provider_payout_processing,
    mark_provider_payout_paid,
    fail_provider_payout,
    cancel_provider_payout,
)
from apps.users.permissions import IsAdminRole

from apps.commissions.selectors import (
    get_admin_payout_queryset,
    get_admin_payout_eligibility,
        ACTIVE_PAYOUT_STATUSES,
    RESERVED_RECOVERY_STATUSES,
)
from apps.providers.models import ProviderProfile
from decimal import Decimal



class AdminProviderPayoutEligibilityView(APIView):
    """
    Return available earnings and outstanding recovery debits
    for an approved provider.
    """

    permission_classes = [IsAdminRole]

    def get(self, request):
        provider_id = request.query_params.get("provider_id")
        currency = request.query_params.get("currency", "INR").strip().upper()

        try:
            provider_id = int(provider_id)

            if provider_id <= 0:
                raise ValueError

        except (TypeError, ValueError):
            raise ValidationError({
                "provider_id": "Enter a valid provider ID."
            })

        if (
            len(currency) != 3
            or not currency.isascii()
            or not currency.isalpha()
        ):
            raise ValidationError({
                "currency": "Enter a valid three-letter currency code."
            })

        result = get_admin_payout_eligibility(
            provider_id=provider_id,
            currency=currency,
        )

        if result is None:
            raise ValidationError({
                "provider_id": "Provider not found."
            })

        provider = result["provider"]

        if provider.approval_status != ProviderProfile.ApprovalStatus.APPROVED:
            raise ValidationError({
                "provider": "Only approved providers can receive new payouts."
            })

        earnings = result["earnings"]
        recoveries = result["recoveries"]

        gross_available = sum(
            (item["available_amount"] for item in earnings),
            Decimal("0.00"),
        )

        recovery_available = sum(
            (item["available_amount"] for item in recoveries),
            Decimal("0.00"),
        )

        return Response({
            "provider": {
                "id": provider.pk,
                "name": provider.business_name or provider.user.full_name,
                "approval_status": provider.approval_status,
            },
            "currency": currency,
            "summary": {
                "available_earnings": str(gross_available),
                "outstanding_recoveries": str(recovery_available),
            },
            "earnings": [
                {
                    **item,
                    "provider_net_amount": str(item["provider_net_amount"]),
                    "paid_amount": str(item["paid_amount"]),
                    "recovered_amount": str(item["recovered_amount"]),
                    "remaining_payout_amount": str(item["remaining_payout_amount"]),
                    "reserved_amount": str(item["reserved_amount"]),
                    "available_amount": str(item["available_amount"]),
                    "created_at": item["created_at"],
                }
                for item in earnings
            ],
            "recoveries": [
                {
                    **item,
                    "original_amount": str(item["original_amount"]),
                    "reserved_or_recovered_amount": str(
                        item["reserved_or_recovered_amount"]
                    ),
                    "available_amount": str(item["available_amount"]),
                    "created_at": item["created_at"],
                }
                for item in recoveries
            ],
        })


class AdminProviderPayoutListCreateView(generics.ListCreateAPIView):
    """
    Admin endpoint to list payouts and create payout drafts.
    """

    permission_classes = [IsAdminRole]

    def get_queryset(self):
        queryset = get_admin_payout_queryset()
        params = self.request.query_params

        payout_status = params.get("status")
        provider_id = params.get("provider_id")
        currency = params.get("currency")

        if payout_status:
            if payout_status not in ProviderPayout.Status.values:
                raise ValidationError({
                    "status": "Select a valid payout status."
                })

            queryset = queryset.filter(status=payout_status)

        if provider_id:
            try:
                provider_id = int(provider_id)
                if provider_id <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                raise ValidationError({
                    "provider_id": "Enter a valid provider ID."
                })

            queryset = queryset.filter(provider_id=provider_id)

        if currency:
            currency = currency.strip().upper()

            if (
                len(currency) != 3
                or not currency.isascii()
                or not currency.isalpha()
            ):
                raise ValidationError({
                    "currency": "Enter a valid three-letter currency code."
                })

            queryset = queryset.filter(currency=currency)

        return queryset

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ProviderPayoutCreateSerializer

        return ProviderPayoutSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        payout = create_provider_payout_draft(
            provider_id=serializer.validated_data["provider_id"],
            currency=serializer.validated_data["currency"],
            method=serializer.validated_data["method"],
            earning_allocations=serializer.validated_data[
                "earning_allocations"
            ],
            recovery_allocations=serializer.validated_data.get(
                "recovery_allocations",
                [],
            ),
            admin_user=request.user,
            transaction_note=serializer.validated_data.get(
                "transaction_note",
                "",
            ),
        )

        return Response(
            ProviderPayoutSerializer(payout).data,
            status=status.HTTP_201_CREATED,
        )


class AdminProviderPayoutDetailView(generics.RetrieveAPIView):
    """
    Admin endpoint to retrieve one payout with its allocations.
    """

    serializer_class = ProviderPayoutSerializer
    permission_classes = [IsAdminRole]
    queryset = get_admin_payout_queryset()
    lookup_url_kwarg = "pk"


class AdminProviderPayoutActionView(APIView):
    """
    Base class for admin payout lifecycle actions.
    """

    permission_classes = [IsAdminRole]

    def get_payout(self, pk):
        return get_object_or_404(
            get_admin_payout_queryset(),
            pk=pk,
        )

    def payout_response(self, pk):
        payout = self.get_payout(pk)

        return Response(
            ProviderPayoutSerializer(payout).data,
            status=status.HTTP_200_OK,
        )


class AdminProviderPayoutProcessingView(AdminProviderPayoutActionView):
    """
    Move a draft payout into processing.
    """

    def post(self, request, pk):
        self.get_payout(pk)

        start_provider_payout_processing(
            payout_id=pk,
        )

        return self.payout_response(pk)


class AdminProviderPayoutConfirmView(AdminProviderPayoutActionView):
    """
    Confirm an externally completed bank transfer or UPI payment.
    """

    def post(self, request, pk):
        self.get_payout(pk)

        serializer = ProviderPayoutConfirmSerializer(
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        mark_provider_payout_paid(
            payout_id=pk,
            payment_reference=serializer.validated_data[
                "payment_reference"
            ],
            confirmed=serializer.validated_data["confirmed"],
            admin_user=request.user,
        )

        return self.payout_response(pk)


class AdminProviderPayoutFailView(AdminProviderPayoutActionView):
    """
    Record a failed payout.
    """

    def post(self, request, pk):
        self.get_payout(pk)

        serializer = ProviderPayoutFailSerializer(
            data=request.data,
        )
        serializer.is_valid(raise_exception=True)

        fail_provider_payout(
            payout_id=pk,
            failure_reason=serializer.validated_data[
                "failure_reason"
            ],
        )

        return self.payout_response(pk)


class AdminProviderPayoutCancelView(AdminProviderPayoutActionView):
    """
    Cancel an unpaid payout.
    """

    def post(self, request, pk):
        self.get_payout(pk)

        cancel_provider_payout(
            payout_id=pk,
        )

        return self.payout_response(pk)
class AdminCommissionRuleListCreateView(generics.ListCreateAPIView):
    """List historical commission rules or create a new dated rule."""

    serializer_class = AdminCommissionRuleSerializer
    permission_classes = [IsAdminRole]

    def get_queryset(self):
        return CommissionRule.objects.select_related(
            "service",
            "created_by",
        ).order_by("-effective_from", "-created_at")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

class ProviderFinancialOverviewView(APIView):
    """
    Read-only financial overview for the authenticated provider.

    A provider can only access records belonging to their own profile.
    Payout creation and settlement remain admin-controlled.
    """

    permission_classes = [IsProviderRole]

    ZERO = Decimal("0.00")

    def get(self, request):
        provider = provider_selectors.get_provider_profile(request.user)

        if provider is None:
            raise NotFound("This account has no provider profile.")

        zero_value = Value(
            self.ZERO,
            output_field=DecimalField(
                max_digits=12,
                decimal_places=2,
            ),
        )

        remaining_expression = Greatest(
            F("provider_net_amount")
            - F("paid_amount")
            - F("recovered_amount"),
            zero_value,
        )

        # All-time earning totals, grouped by currency.
        earning_groups = (
            ProviderEarning.objects
            .filter(provider=provider)
            .values("currency")
            .annotate(
                total_earnings=Sum("provider_net_amount"),
                paid_out=Sum("paid_amount"),
                recovered=Sum("recovered_amount"),
                remaining_entitlement=Sum(remaining_expression),
            )
        )

        summary_by_currency = {}

        for item in earning_groups:
            currency = item["currency"]

            summary_by_currency[currency] = {
                "currency": currency,
                "total_earnings": item["total_earnings"] or self.ZERO,
                "paid_out": item["paid_out"] or self.ZERO,
                "recovered": item["recovered"] or self.ZERO,
                "remaining_entitlement": (
                    item["remaining_entitlement"] or self.ZERO
                ),
                "reserved_for_payout": self.ZERO,
                "available_for_payout": self.ZERO,
                "outstanding_recovery": self.ZERO,
            }

        # Reserved earning allocations: draft and processing payouts only.
        reserved_groups = (
            ProviderPayoutItem.objects
            .filter(
                earning__provider=provider,
                payout__status__in=ACTIVE_PAYOUT_STATUSES,
            )
            .values("earning__currency")
            .annotate(total=Sum("amount"))
        )

        for item in reserved_groups:
            currency = item["earning__currency"]

            summary = summary_by_currency.setdefault(
                currency,
                {
                    "currency": currency,
                    "total_earnings": self.ZERO,
                    "paid_out": self.ZERO,
                    "recovered": self.ZERO,
                    "remaining_entitlement": self.ZERO,
                    "reserved_for_payout": self.ZERO,
                    "available_for_payout": self.ZERO,
                    "outstanding_recovery": self.ZERO,
                },
            )

            summary["reserved_for_payout"] = item["total"] or self.ZERO

        # Only available and partially-paid earnings can be paid out.
        eligible_remaining_groups = (
            ProviderEarning.objects
            .filter(
                provider=provider,
                status__in=[
                    ProviderEarning.Status.AVAILABLE,
                    ProviderEarning.Status.PARTIALLY_PAID,
                ],
            )
            .values("currency")
            .annotate(total=Sum(remaining_expression))
        )

        eligible_reserved_groups = (
            ProviderPayoutItem.objects
            .filter(
                earning__provider=provider,
                earning__status__in=[
                    ProviderEarning.Status.AVAILABLE,
                    ProviderEarning.Status.PARTIALLY_PAID,
                ],
                payout__status__in=ACTIVE_PAYOUT_STATUSES,
            )
            .values("earning__currency")
            .annotate(total=Sum("amount"))
        )

        eligible_remaining = {
            item["currency"]: item["total"] or self.ZERO
            for item in eligible_remaining_groups
        }

        eligible_reserved = {
            item["earning__currency"]: item["total"] or self.ZERO
            for item in eligible_reserved_groups
        }

        for currency in set(eligible_remaining) | set(eligible_reserved):
            summary = summary_by_currency.setdefault(
                currency,
                {
                    "currency": currency,
                    "total_earnings": self.ZERO,
                    "paid_out": self.ZERO,
                    "recovered": self.ZERO,
                    "remaining_entitlement": self.ZERO,
                    "reserved_for_payout": self.ZERO,
                    "available_for_payout": self.ZERO,
                    "outstanding_recovery": self.ZERO,
                },
            )

            summary["available_for_payout"] = max(
                eligible_remaining.get(currency, self.ZERO)
                - eligible_reserved.get(currency, self.ZERO),
                self.ZERO,
            )

        # A debit remains outstanding until its recovery allocation is
        # attached to a draft, processing, or paid payout.
        debit_groups = (
            ProviderBalanceTransaction.objects
            .filter(
                provider=provider,
                direction=ProviderBalanceTransaction.Direction.DEBIT,
            )
            .values("currency")
            .annotate(total=Sum("amount"))
        )

        recovery_groups = (
            ProviderPayoutRecoveryItem.objects
            .filter(
                debit_transaction__provider=provider,
                debit_transaction__direction=(
                    ProviderBalanceTransaction.Direction.DEBIT
                ),
                payout__status__in=RESERVED_RECOVERY_STATUSES,
            )
            .values("debit_transaction__currency")
            .annotate(total=Sum("amount"))
        )

        debit_totals = {
            item["currency"]: item["total"] or self.ZERO
            for item in debit_groups
        }

        recovery_totals = {
            item["debit_transaction__currency"]: (
                item["total"] or self.ZERO
            )
            for item in recovery_groups
        }

        for currency in set(debit_totals) | set(recovery_totals):
            summary = summary_by_currency.setdefault(
                currency,
                {
                    "currency": currency,
                    "total_earnings": self.ZERO,
                    "paid_out": self.ZERO,
                    "recovered": self.ZERO,
                    "remaining_entitlement": self.ZERO,
                    "reserved_for_payout": self.ZERO,
                    "available_for_payout": self.ZERO,
                    "outstanding_recovery": self.ZERO,
                },
            )

            summary["outstanding_recovery"] = max(
                debit_totals.get(currency, self.ZERO)
                - recovery_totals.get(currency, self.ZERO),
                self.ZERO,
            )

        # Convert Decimal values to JSON-safe strings.
        summaries = []

        for currency in sorted(summary_by_currency):
            item = summary_by_currency[currency]

            summaries.append({
                key: (
                    str(value)
                    if isinstance(value, Decimal)
                    else value
                )
                for key, value in item.items()
            })

        # Limit each history to the latest 50 records.
        earnings = (
            ProviderEarning.objects
            .filter(provider=provider)
            .order_by("-created_at", "-id")[:50]
        )

        payouts = (
            ProviderPayout.objects
            .filter(provider=provider)
            .order_by("-created_at", "-id")[:50]
        )

        balance_transactions = (
            ProviderBalanceTransaction.objects
            .filter(provider=provider)
            .order_by("-created_at", "-id")[:50]
        )

        return Response({
            "summary": {
                "currencies": summaries,
            },
            "earnings": ProviderPaymentEarningSerializer(
                earnings,
                many=True,
            ).data,
            "payouts": ProviderPaymentPayoutSerializer(
                payouts,
                many=True,
            ).data,
            "balance_transactions": ProviderBalanceTransactionSerializer(
                balance_transactions,
                many=True,
            ).data,
        })