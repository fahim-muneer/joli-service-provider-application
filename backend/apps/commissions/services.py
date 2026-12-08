from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from rest_framework.exceptions import ValidationError
from apps.payments.models import Refund

from apps.commissions.models import (
    ProviderBalanceTransaction,
    ProviderEarning,
    ProviderPayout,
    ProviderPayoutItem,
    ProviderPayoutRecoveryItem,
)
from apps.providers.models import (
    ProviderPayoutDestination,
    ProviderProfile,
)


ZERO = Decimal("0.00")
CENT = Decimal("0.01")

def calculate_commission(amount, rate):
    return (
        amount * rate / Decimal("100")
    ).quantize(CENT, rounding=ROUND_HALF_UP)

ACTIVE_PAYOUT_STATUSES = (
    ProviderPayout.Status.DRAFT,
    ProviderPayout.Status.PROCESSING,
)

RESERVED_RECOVERY_STATUSES = (
    ProviderPayout.Status.DRAFT,
    ProviderPayout.Status.PROCESSING,
    ProviderPayout.Status.PAID,
)

@transaction.atomic
def recalculate_provider_earning_after_refund(
    *,
    earning_id,
    refund,
    admin_user=None,
):
    """
    Recalculate provider entitlement using all successful service refunds.

    A debit is created only for newly increased recoverable money.
    """

    earning = (
        ProviderEarning.objects
        .select_for_update()
        .select_related("invoice")
        .get(pk=earning_id)
    )

    refund = Refund.objects.select_for_update().get(pk=refund.pk)

    if refund.status != Refund.Status.SUCCEEDED:
        raise ValueError(
            "Only successful refunds can change provider earnings."
        )

    if refund.payment.booking_id != earning.booking_id:
        raise ValueError(
            "Refund and earning belong to different bookings."
        )

    if refund.currency != earning.currency:
        raise ValueError(
            "Refund and earning currencies do not match."
        )

    # Calculate the total successful service refunds.
    refunded_service = (
        Refund.objects
        .filter(
            payment__booking_id=earning.booking_id,
            status=Refund.Status.SUCCEEDED,
        )
        .aggregate(total=Sum("service_amount"))["total"]
        or ZERO
    )

    if refunded_service > earning.approved_service_amount:
        raise ValueError(
            "Successful service refunds exceed the approved service amount."
        )

    previous_recoverable = earning.recoverable_amount

    commissionable = earning.approved_service_amount - refunded_service

    commission = calculate_commission(
        commissionable,
        earning.commission_rate,
    )

    provider_net = commissionable - commission

    earning.refunded_service_amount = refunded_service
    earning.commissionable_amount = commissionable
    earning.commission_amount = commission
    earning.provider_net_amount = provider_net

    # Preserve manually controlled financial states.
    if earning.status not in (
        ProviderEarning.Status.ON_HOLD,
        ProviderEarning.Status.REVERSED,
    ):
        settled_amount = (
    earning.paid_amount + earning.recovered_amount
)

        if settled_amount > ZERO:
            if settled_amount >= provider_net:
                earning.status = ProviderEarning.Status.PAID
            else:
                earning.status = ProviderEarning.Status.PARTIALLY_PAID

        elif earning.invoice.payment_status == "paid":
            earning.status = ProviderEarning.Status.AVAILABLE
            if earning.available_at is None:
                earning.available_at = timezone.now()

        else:
            earning.status = ProviderEarning.Status.PENDING
            earning.available_at = None

    earning.save(
        update_fields=[
            "refunded_service_amount",
            "commissionable_amount",
            "commission_amount",
            "provider_net_amount",
            "status",
            "available_at",
            "updated_at",
        ]
    )

    # Compare old and new recoverable balances. Never record the same
    # recovery amount twice for the same refund.
    new_recoverable = earning.recoverable_amount
    additional_recovery = new_recoverable - previous_recoverable

    if additional_recovery > ZERO:
        ProviderBalanceTransaction.objects.get_or_create(
            refund=refund,
            defaults={
                "provider": earning.provider,
                "direction": ProviderBalanceTransaction.Direction.DEBIT,
                "amount": additional_recovery,
                "currency": earning.currency,
                "description": (
                    f"Recovery from successful refund #{refund.pk} "
                    f"for booking #{earning.booking_id}."
                ),
                "created_by": admin_user or refund.processed_by,
            },
        )

    return earning


def _payout_amount(value, field_name):
    """Parse a positive monetary amount with exactly two decimal places."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError({
            field_name: "Enter a valid monetary amount."
        })

    if not amount.is_finite():
        raise ValidationError({
            field_name: "Enter a valid monetary amount."
        })

    if amount <= ZERO:
        raise ValidationError({
            field_name: "Amount must be greater than zero."
        })

    if amount != amount.quantize(CENT):
        raise ValidationError({
            field_name: "Amount can have at most two decimal places."
        })

    return amount.quantize(CENT)


def _allocation_id(value, field_name):
    """Validate a positive database identifier."""
    if isinstance(value, bool):
        raise ValidationError({
            field_name: "Enter a valid ID."
        })

    try:
        value = int(value)
    except (TypeError, ValueError):
        raise ValidationError({
            field_name: "Enter a valid ID."
        })

    if value <= 0:
        raise ValidationError({
            field_name: "Enter a valid ID."
        })

    return value


def _normalize_allocations(items, *, field_name, recovery=False):
    """Validate allocation payloads and reject duplicate references."""
    if not isinstance(items, (list, tuple)):
        raise ValidationError({
            field_name: "Expected a list of allocations."
        })

    normalized = []
    seen = set()

    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValidationError({
                field_name: f"Allocation {index + 1} must be an object."
            })

        if recovery:
            reference_id = _allocation_id(
                item.get("debit_transaction_id"),
                field_name,
            )
            earning_id = _allocation_id(
                item.get("earning_id"),
                field_name,
            )
            duplicate_key = reference_id

            normalized.append({
                "debit_transaction_id": reference_id,
                "earning_id": earning_id,
                "amount": _payout_amount(
                    item.get("amount"),
                    field_name,
                ),
            })
        else:
            reference_id = _allocation_id(
                item.get("earning_id"),
                field_name,
            )
            duplicate_key = reference_id

            normalized.append({
                "earning_id": reference_id,
                "amount": _payout_amount(
                    item.get("amount"),
                    field_name,
                ),
            })

        if duplicate_key in seen:
            raise ValidationError({
                field_name: "Duplicate allocation references are not allowed."
            })

        seen.add(duplicate_key)

    return normalized


@transaction.atomic
def create_provider_payout_draft(
    *,
    provider_id,
    currency,
    method,
    earning_allocations,
    recovery_allocations=None,
    admin_user=None,
    transaction_note="",
):
    """
    Create a payout draft and reserve its earning and recovery allocations.

    This function does not transfer money, update earning settlement
    amounts, or create recovery CREDIT ledger transactions.
    """

    provider_id = _allocation_id(provider_id, "provider_id")

    if not isinstance(currency, str):
        raise ValidationError({
            "currency": "Enter a valid three-letter currency code."
        })

    currency = currency.strip().upper()

    if len(currency) != 3 or not currency.isalpha():
        raise ValidationError({
            "currency": "Enter a valid three-letter currency code."
        })

    valid_methods = {
        ProviderPayout.Method.BANK_TRANSFER,
        ProviderPayout.Method.UPI,
    }

    if method not in valid_methods:
        raise ValidationError({
            "method": "Only bank transfer and UPI payouts are supported."
        })

    if transaction_note is None:
        transaction_note = ""

    if not isinstance(transaction_note, str):
        raise ValidationError({
            "transaction_note": "Enter a valid text value."
        })

    earning_allocations = _normalize_allocations(
        earning_allocations,
        field_name="earning_allocations",
    )

    if not earning_allocations:
        raise ValidationError({
            "earning_allocations": "At least one earning is required."
        })

    recovery_allocations = _normalize_allocations(
        recovery_allocations or [],
        field_name="recovery_allocations",
        recovery=True,
    )

    # Lock the provider first. All payout draft creation and settlement
    # operations for this provider should follow this lock order.
    try:
        provider = (
            ProviderProfile.objects
            .select_for_update()
            .get(pk=provider_id)
        )
    except ProviderProfile.DoesNotExist:
        raise ValidationError({
            "provider_id": "Provider does not exist."
        })

    if (
        provider.approval_status
        != ProviderProfile.ApprovalStatus.APPROVED
    ):
        raise ValidationError({
            "provider_id": "Only approved providers can receive payouts."
        })


    # Lock and select the provider's approved destination.
    # Provider is already locked above, preserving payout lock order.
    destination = (
        ProviderPayoutDestination.objects
        .select_for_update()
        .filter(
            provider=provider,
            method=method,
            status=ProviderPayoutDestination.Status.APPROVED,
        )
        .first()
    )

    if destination is None:
        raise ValidationError({
            "method": (
                "The provider does not have an approved "
                "payout destination for this method."
            )
        })
    earning_ids = sorted({
        item["earning_id"]
        for item in earning_allocations
    })

    # Lock earnings in a consistent order.
    earnings = list(
        ProviderEarning.objects
        .select_for_update()
        .filter(pk__in=earning_ids)
        .order_by("pk")
    )

    earnings_by_id = {
        earning.pk: earning
        for earning in earnings
    }

    if len(earnings_by_id) != len(earning_ids):
        raise ValidationError({
            "earning_allocations": "One or more earnings do not exist."
        })

    gross_by_earning = {}

    for item in earning_allocations:
        earning = earnings_by_id[item["earning_id"]]

        if earning.provider_id != provider.pk:
            raise ValidationError({
                "earning_allocations": (
                    "Every earning must belong to the selected provider."
                )
            })

        if earning.currency != currency:
            raise ValidationError({
                "currency": "Earning and payout currencies must match."
            })

        if earning.status not in (
            ProviderEarning.Status.AVAILABLE,
            ProviderEarning.Status.PARTIALLY_PAID,
        ):
            raise ValidationError({
                "earning_allocations": (
                    f"Earning {earning.pk} is not available for payout."
                )
            })

        # Existing active payouts reserve their gross allocations.
        reserved = (
            ProviderPayoutItem.objects
            .filter(
                earning_id=earning.pk,
                payout__status__in=ACTIVE_PAYOUT_STATUSES,
            )
            .aggregate(total=Sum("amount"))["total"]
            or ZERO
        )

        available = (
            earning.remaining_payout_amount - reserved
        )

        if item["amount"] > available:
            raise ValidationError({
                "earning_allocations": (
                    f"Earning {earning.pk} has only "
                    f"{available} available for allocation."
                )
            })

        gross_by_earning[earning.pk] = item["amount"]

    recovery_by_earning = {}

    for item in recovery_allocations:
        earning_id = item["earning_id"]

        if earning_id not in gross_by_earning:
            raise ValidationError({
                "recovery_allocations": (
                    "Every recovery must reference an earning "
                    "included in this payout."
                )
            })

        recovery_by_earning[earning_id] = (
            recovery_by_earning.get(earning_id, ZERO)
            + item["amount"]
        )

    for earning_id, recovery_amount in recovery_by_earning.items():
        if recovery_amount > gross_by_earning[earning_id]:
            raise ValidationError({
                "recovery_allocations": (
                    f"Recovery for earning {earning_id} cannot exceed "
                    "its gross payout allocation."
                )
            })

    debit_ids = sorted({
        item["debit_transaction_id"]
        for item in recovery_allocations
    })

    debits = list(
        ProviderBalanceTransaction.objects
        .select_for_update()
        .filter(pk__in=debit_ids)
        .order_by("pk")
    )

    debits_by_id = {
        debit.pk: debit
        for debit in debits
    }

    if len(debits_by_id) != len(debit_ids):
        raise ValidationError({
            "recovery_allocations": (
                "One or more recovery debit transactions do not exist."
            )
        })

    for item in recovery_allocations:
        debit = debits_by_id[item["debit_transaction_id"]]

        if debit.provider_id != provider.pk:
            raise ValidationError({
                "recovery_allocations": (
                    "Every recovery debit must belong to the selected provider."
                )
            })

        if debit.direction != ProviderBalanceTransaction.Direction.DEBIT:
            raise ValidationError({
                "recovery_allocations": (
                    "Only debit transactions can be recovered."
                )
            })

        if debit.currency != currency:
            raise ValidationError({
                "recovery_allocations": (
                    "Recovery debit and payout currencies must match."
                )
            })

        # A settled recovery must have its corresponding CREDIT ledger entry.
        missing_credit = (
            debit.recovery_allocations
            .filter(payout__status=ProviderPayout.Status.PAID)
            .filter(balance_transaction__isnull=True)
            .exists()
        )

        if missing_credit:
            raise ValidationError({
                "recovery_allocations": (
                    f"Debit {debit.pk} has an inconsistent settled recovery."
                )
            })

        already_reserved_or_recovered = (
            debit.recovery_allocations
            .filter(payout__status__in=RESERVED_RECOVERY_STATUSES)
            .aggregate(total=Sum("amount"))["total"]
            or ZERO
        )

        outstanding = debit.amount - already_reserved_or_recovered

        if item["amount"] > outstanding:
            raise ValidationError({
                "recovery_allocations": (
                    f"Debit {debit.pk} has only "
                    f"{outstanding} available for recovery."
                )
            })

        recovery_earning = earnings_by_id[item["earning_id"]]

        if (
            recovery_earning.provider_id != debit.provider_id
            or recovery_earning.currency != debit.currency
        ):
            raise ValidationError({
                "recovery_allocations": (
                    "Recovery earning and debit must belong to "
                    "the same provider and currency."
                )
            })

    gross_total = sum(
        (item["amount"] for item in earning_allocations),
        ZERO,
    )

    recovery_total = sum(
        (item["amount"] for item in recovery_allocations),
        ZERO,
    )

    actual_transfer = gross_total - recovery_total

    if actual_transfer <= ZERO:
        raise ValidationError({
            "recovery_allocations": (
                "Recovery deductions must be less than the gross payout."
            )
        })

    payout = ProviderPayout.objects.create(
        provider=provider,
        destination=destination,
        amount=actual_transfer,
        currency=currency,
        method=method,
        status=ProviderPayout.Status.DRAFT,
        created_by=admin_user,
        transaction_note=transaction_note,
    )

    ProviderPayoutItem.objects.bulk_create([
        ProviderPayoutItem(
            payout=payout,
            earning_id=item["earning_id"],
            amount=item["amount"],
        )
        for item in earning_allocations
    ])

    ProviderPayoutRecoveryItem.objects.bulk_create([
        ProviderPayoutRecoveryItem(
            payout=payout,
            debit_transaction_id=item["debit_transaction_id"],
            earning_id=item["earning_id"],
            amount=item["amount"],
        )
        for item in recovery_allocations
    ])

    return payout

def _get_locked_payout(payout_id):
    """
    Lock the provider first, then the payout.

    This follows the provider-first lock order used by draft creation.
    Must be called inside transaction.atomic().
    """
    payout_id = _allocation_id(payout_id, "payout_id")

    try:
        provider_id = (
            ProviderPayout.objects
            .values_list("provider_id", flat=True)
            .get(pk=payout_id)
        )
    except ProviderPayout.DoesNotExist:
        raise ValidationError({
            "payout_id": "Payout does not exist."
        })

    try:
        ProviderProfile.objects.select_for_update().get(pk=provider_id)
    except ProviderProfile.DoesNotExist:
        raise ValidationError({
            "payout_id": "The payout provider does not exist."
        })

    try:
        return (
            ProviderPayout.objects
            .select_for_update()
            .get(pk=payout_id)
        )
    except ProviderPayout.DoesNotExist:
        raise ValidationError({
            "payout_id": "Payout does not exist."
        })


@transaction.atomic
def start_provider_payout_processing(*, payout_id):
    """Move a payout from DRAFT to PROCESSING."""
    payout = _get_locked_payout(payout_id)

    if payout.status != ProviderPayout.Status.DRAFT:
        raise ValidationError({
            "status": "Only draft payouts can be moved to processing."
        })

    payout.status = ProviderPayout.Status.PROCESSING
    payout.save(update_fields=["status", "updated_at"])

    return payout


@transaction.atomic
def mark_provider_payout_paid(
    *,
    payout_id,
    payment_reference,
    confirmed,
    admin_user=None,
):
    """
    Confirm an externally completed transfer and settle its allocations.

    This function does not initiate a bank transfer or UPI payment.
    The admin must confirm that the transfer has actually succeeded.
    """
    if confirmed is not True:
        raise ValidationError({
            "confirmed": "Explicit payment confirmation is required."
        })

    if not isinstance(payment_reference, str):
        raise ValidationError({
            "payment_reference": "Enter a valid payment reference."
        })

    payment_reference = payment_reference.strip()

    if not payment_reference:
        raise ValidationError({
            "payment_reference": "Payment reference is required."
        })

    if len(payment_reference) > 150:
        raise ValidationError({
            "payment_reference": "Payment reference cannot exceed 150 characters."
        })

    payout = _get_locked_payout(payout_id)

    # Safe retry: do not settle the same payout twice.
    if payout.status == ProviderPayout.Status.PAID:
        if payout.payment_reference == payment_reference:
            return payout

        raise ValidationError({
            "payment_reference": (
                "This payout has already been settled with another reference."
            )
        })

    if payout.status != ProviderPayout.Status.PROCESSING:
        raise ValidationError({
            "status": "Only processing payouts can be marked as paid."
        })

    payout_items = list(
        ProviderPayoutItem.objects
        .select_for_update()
        .filter(payout_id=payout.pk)
        .order_by("earning_id", "pk")
    )

    if not payout_items:
        raise ValidationError({
            "payout": "This payout has no earning allocations."
        })

    recovery_items = list(
        ProviderPayoutRecoveryItem.objects
        .select_for_update()
        .filter(payout_id=payout.pk)
        .order_by("debit_transaction_id", "pk")
    )

    gross_by_earning = {}

    for item in payout_items:
        gross_by_earning[item.earning_id] = (
            gross_by_earning.get(item.earning_id, ZERO)
            + item.amount
        )

    recovery_by_earning = {}

    for item in recovery_items:
        recovery_by_earning[item.earning_id] = (
            recovery_by_earning.get(item.earning_id, ZERO)
            + item.amount
        )

    earning_ids = sorted(gross_by_earning)

    earnings = list(
        ProviderEarning.objects
        .select_for_update()
        .filter(pk__in=earning_ids)
        .order_by("pk")
    )

    earnings_by_id = {
        earning.pk: earning
        for earning in earnings
    }

    if len(earnings_by_id) != len(earning_ids):
        raise ValidationError({
            "payout": "One or more allocated earnings no longer exist."
        })

    gross_total = sum(gross_by_earning.values(), ZERO)
    recovery_total = sum(recovery_by_earning.values(), ZERO)

    if recovery_total > gross_total:
        raise ValidationError({
            "payout": "Recovery deductions exceed gross payout allocations."
        })

    expected_transfer = gross_total - recovery_total

    if expected_transfer <= ZERO or payout.amount != expected_transfer:
        raise ValidationError({
            "payout": "Payout amount does not match its allocations."
        })

    # Revalidate each earning. A refund or another payout may have
    # changed the available entitlement after this draft was created.
    for earning_id, gross_amount in gross_by_earning.items():
        earning = earnings_by_id[earning_id]

        if earning.provider_id != payout.provider_id:
            raise ValidationError({
                "payout": "An allocated earning belongs to another provider."
            })

        if earning.currency != payout.currency:
            raise ValidationError({
                "payout": "An allocated earning has a different currency."
            })

        if earning.status not in (
            ProviderEarning.Status.AVAILABLE,
            ProviderEarning.Status.PARTIALLY_PAID,
        ):
            raise ValidationError({
                "payout": (
                    f"Earning {earning.pk} is no longer available for payout."
                )
            })

        other_reserved = (
            ProviderPayoutItem.objects
            .filter(
                earning_id=earning.pk,
                payout__status__in=ACTIVE_PAYOUT_STATUSES,
            )
            .exclude(payout_id=payout.pk)
            .aggregate(total=Sum("amount"))["total"]
            or ZERO
        )

        if gross_amount + other_reserved > earning.remaining_payout_amount:
            raise ValidationError({
                "payout": (
                    f"Earning {earning.pk} no longer has enough "
                    "unreserved entitlement."
                )
            })

    # Lock all referenced debit transactions in a consistent order.
    debit_ids = sorted({
        item.debit_transaction_id
        for item in recovery_items
    })

    debits = list(
        ProviderBalanceTransaction.objects
        .select_for_update()
        .filter(pk__in=debit_ids)
        .order_by("pk")
    )

    debits_by_id = {
        debit.pk: debit
        for debit in debits
    }

    if len(debits_by_id) != len(debit_ids):
        raise ValidationError({
            "payout": "A recovery debit transaction no longer exists."
        })

    for item in recovery_items:
        debit = debits_by_id[item.debit_transaction_id]
        earning = earnings_by_id[item.earning_id]

        if debit.provider_id != payout.provider_id:
            raise ValidationError({
                "payout": "A recovery debit belongs to another provider."
            })

        if debit.direction != ProviderBalanceTransaction.Direction.DEBIT:
            raise ValidationError({
                "payout": "Only debit transactions can be recovered."
            })

        if debit.currency != payout.currency:
            raise ValidationError({
                "payout": "A recovery debit has a different currency."
            })

        if (
            earning.provider_id != debit.provider_id
            or earning.currency != debit.currency
        ):
            raise ValidationError({
                "payout": "Recovery earning and debit do not match."
            })

        if item.amount <= ZERO:
            raise ValidationError({
                "payout": "Recovery amounts must be positive."
            })

        if ProviderBalanceTransaction.objects.filter(
            recovery_item_id=item.pk
        ).exists():
            raise ValidationError({
                "payout": (
                    f"Recovery item {item.pk} already has a ledger transaction."
                )
            })

    # Validate each debit against all active reservations and paid recoveries.
    for debit_id in debit_ids:
        debit = debits_by_id[debit_id]

        allocated = (
            ProviderPayoutRecoveryItem.objects
            .filter(
                debit_transaction_id=debit.pk,
                payout__status__in=RESERVED_RECOVERY_STATUSES,
            )
            .aggregate(total=Sum("amount"))["total"]
            or ZERO
        )

        if allocated > debit.amount:
            raise ValidationError({
                "payout": (
                    f"Recovery allocations exceed debit {debit.pk}."
                )
            })

    # Apply settlement to each earning.
    for earning_id, gross_amount in gross_by_earning.items():
        earning = earnings_by_id[earning_id]
        recovered = recovery_by_earning.get(earning_id, ZERO)
        cash_paid = gross_amount - recovered

        earning.paid_amount += cash_paid
        earning.recovered_amount += recovered

        settled = earning.paid_amount + earning.recovered_amount

        if settled > earning.provider_net_amount:
            raise ValidationError({
                "payout": (
                    f"Settlement would exceed earning {earning.pk}'s entitlement."
                )
            })

        if settled >= earning.provider_net_amount:
            earning.status = ProviderEarning.Status.PAID
        elif settled > ZERO:
            earning.status = ProviderEarning.Status.PARTIALLY_PAID

        earning.save(
            update_fields=[
                "paid_amount",
                "recovered_amount",
                "status",
                "updated_at",
            ]
        )

    # Each recovery creates exactly one CREDIT ledger transaction.
    for item in recovery_items:
        debit = debits_by_id[item.debit_transaction_id]

        ProviderBalanceTransaction.objects.create(
            provider=payout.provider,
            direction=ProviderBalanceTransaction.Direction.CREDIT,
            amount=item.amount,
            currency=payout.currency,
            recovery_item=item,
            description=(
                f"Recovery settled through payout #{payout.pk}; "
                f"original debit #{debit.pk}."
            ),
            created_by=admin_user,
        )

    payout.status = ProviderPayout.Status.PAID
    payout.payment_reference = payment_reference

    if not payout.reference:
        payout.reference = f"JOLI-PAYOUT-{payout.pk:08d}"

    payout.processed_at = timezone.now()

    payout.save(
        update_fields=[
            "status",
            "payment_reference",
            "reference",
            "processed_at",
            "updated_at",
        ]
    )

    return payout


@transaction.atomic
def fail_provider_payout(*, payout_id, failure_reason):
    """Mark an unpaid payout as failed without changing financial balances."""
    if not isinstance(failure_reason, str):
        raise ValidationError({
            "failure_reason": "Enter a valid failure reason."
        })

    failure_reason = failure_reason.strip()

    if not failure_reason:
        raise ValidationError({
            "failure_reason": "A failure reason is required."
        })

    payout = _get_locked_payout(payout_id)

    if payout.status not in (
        ProviderPayout.Status.DRAFT,
        ProviderPayout.Status.PROCESSING,
    ):
        raise ValidationError({
            "status": "Only draft or processing payouts can be failed."
        })

    payout.status = ProviderPayout.Status.FAILED
    payout.failure_reason = failure_reason
    payout.processed_at = timezone.now()

    payout.save(
        update_fields=[
            "status",
            "failure_reason",
            "processed_at",
            "updated_at",
        ]
    )

    return payout


@transaction.atomic
def cancel_provider_payout(*, payout_id):
    """Cancel an unpaid payout and release its reservations."""
    payout = _get_locked_payout(payout_id)

    if payout.status not in (
        ProviderPayout.Status.DRAFT,
        ProviderPayout.Status.PROCESSING,
    ):
        raise ValidationError({
            "status": "Only draft or processing payouts can be cancelled."
        })

    payout.status = ProviderPayout.Status.CANCELLED
    payout.processed_at = timezone.now()

    payout.save(
        update_fields=[
            "status",
            "processed_at",
            "updated_at",
        ]
    )

    return payout