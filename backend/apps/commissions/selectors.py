
from decimal import Decimal

from django.db.models import Sum

from apps.commissions.models import (
    ProviderBalanceTransaction,
    ProviderEarning,
    ProviderPayout,
    ProviderPayoutItem,
)
from apps.providers.models import ProviderProfile


ZERO = Decimal("0.00")

ACTIVE_PAYOUT_STATUSES = (
    ProviderPayout.Status.DRAFT,
    ProviderPayout.Status.PROCESSING,
)

RESERVED_RECOVERY_STATUSES = (
    ProviderPayout.Status.DRAFT,
    ProviderPayout.Status.PROCESSING,
    ProviderPayout.Status.PAID,
)


def get_admin_payout_queryset():
    """
    Return payout records with related data loaded
    for admin list and detail endpoints.
    """
    return (
        ProviderPayout.objects
        .select_related(
            "provider",
            "created_by",
        )
        .prefetch_related(
            "items__earning",
            "recovery_items__earning",
            "recovery_items__debit_transaction",
        )
        .order_by("-created_at", "-id")
    )


def get_admin_payout_eligibility(*, provider_id, currency):
    """
    Return unreserved provider earnings and outstanding
    recovery debits for creating a payout draft.
    """
    provider = (
        ProviderProfile.objects
        .select_related("user")
        .filter(pk=provider_id)
        .first()
    )

    if provider is None:
        return None

    earnings = ProviderEarning.objects.filter(
        provider=provider,
        currency=currency,
        status__in=(
            ProviderEarning.Status.AVAILABLE,
            ProviderEarning.Status.PARTIALLY_PAID,
        ),
    ).select_related(
        "booking",
        "invoice",
    ).order_by("created_at", "id")

    earning_results = []

    for earning in earnings:
        reserved = (
            ProviderPayoutItem.objects
            .filter(
                earning=earning,
                payout__status__in=ACTIVE_PAYOUT_STATUSES,
            )
            .aggregate(total=Sum("amount"))["total"]
            or ZERO
        )

        available = max(
            earning.remaining_payout_amount - reserved,
            ZERO,
        )

        if available <= ZERO:
            continue

        earning_results.append({
            "earning_id": earning.pk,
            "booking_id": earning.booking_id,
            "invoice_id": earning.invoice_id,
            "currency": earning.currency,
            "provider_net_amount": earning.provider_net_amount,
            "paid_amount": earning.paid_amount,
            "recovered_amount": earning.recovered_amount,
            "remaining_payout_amount": earning.remaining_payout_amount,
            "reserved_amount": reserved,
            "available_amount": available,
            "created_at": earning.created_at,
        })

    debits = ProviderBalanceTransaction.objects.filter(
        provider=provider,
        currency=currency,
        direction=ProviderBalanceTransaction.Direction.DEBIT,
    ).order_by("created_at", "id")

    recovery_results = []

    for debit in debits:
        reserved_or_recovered = (
            debit.recovery_allocations
            .filter(
                payout__status__in=RESERVED_RECOVERY_STATUSES,
            )
            .aggregate(total=Sum("amount"))["total"]
            or ZERO
        )

        outstanding = max(
            debit.amount - reserved_or_recovered,
            ZERO,
        )

        if outstanding <= ZERO:
            continue

        recovery_results.append({
            "debit_transaction_id": debit.pk,
            "refund_id": debit.refund_id,
            "currency": debit.currency,
            "original_amount": debit.amount,
            "reserved_or_recovered_amount": reserved_or_recovered,
            "available_amount": outstanding,
            "created_at": debit.created_at,
        })

    return {
        "provider": provider,
        "earnings": earning_results,
        "recoveries": recovery_results,
    }
