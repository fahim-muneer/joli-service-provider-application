
"""Booking creation and the provider accept / decline flow."""

import hmac
import secrets
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import IntegrityError, models, transaction
from django.utils import timezone

from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.commissions.models import CommissionRule, ProviderEarning
from apps.commissions.services import (
    recalculate_provider_earning_after_refund,
)
from apps.invoices.models import Invoice, InvoiceItem
from apps.notifications.models import Notification
from apps.notifications.services import create_notification, notify_admins
from apps.payments.models import Payment, Refund
from apps.payments.reconciliation import reconcile_invoice_payment
from apps.payments.services import (
    create_booking_payment_plan,
    validate_refund_allocations_for_invoice,
)
from apps.providers import selectors as provider_selectors
from apps.providers.models import ProviderProfile, ProviderService

from . import selectors
from .exceptions import Conflict
from .models import (
    ADMIN_REASONS,
    CUSTOMER_REASONS,
    PROVIDER_REASONS,
    Booking,
    BookingCompletionReport,
    BookingRequest,
    BookingStatusLog,
    CancelReason,
)


MIN_LEAD = timedelta(hours=1)
MAX_DAYS_AHEAD = 90
MAX_OFFERS = 5
REQUEST_TTL = timedelta(minutes=30)
FREE_CANCEL_WINDOW = timedelta(hours=2)
START_OPENS_BEFORE = timedelta(days=7)
START_CLOSES_AFTER = timedelta(hours=6)
MAX_START_ATTEMPTS = 5
PAYMENT_WINDOW = timedelta(minutes=30)   # time to pay a required advance

Status = Booking.Status
ReqStatus = BookingRequest.Status


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def new_start_code() -> str:
    """Generate a six-digit customer start code."""
    return f"{secrets.randbelow(10**6):06d}"


def ensure_start_code(booking) -> None:
    """Generate a start code for older accepted bookings."""
    if booking.status == Status.ACCEPTED and not booking.start_code:
        booking.start_code = new_start_code()
        booking.save(update_fields=["start_code", "updated_at"])


def _log(
    booking,
    to_status,
    *,
    by=None,
    remarks="",
    from_status="",
):
    BookingStatusLog.objects.create(
        booking=booking,
        changed_by=by,
        from_status=from_status,
        to_status=to_status,
        remarks=remarks,
    )


def _set_status(
    booking,
    to_status,
    *,
    by=None,
    remarks="",
):
    old_status = booking.status

    booking.status = to_status
    booking.save(update_fields=["status", "updated_at"])

    _log(
        booking,
        to_status,
        by=by,
        remarks=remarks,
        from_status=old_status,
    )


def _notify_on_commit(
    *,
    user,
    notification_type,
    title,
    body,
    booking=None,
):
    """Create a notification only after the transaction commits."""

    transaction.on_commit(
        lambda: create_notification(
            user=user,
            notification_type=notification_type,
            title=title,
            body=body,
            booking=booking,
        )
    )


def _address_snapshot(address) -> dict:
    area = address.area

    return {
        "label": address.label,
        "address_line": address.address_line,
        "landmark": address.landmark,
        "latitude": (
            str(address.latitude)
            if address.latitude is not None
            else None
        ),
        "longitude": (
            str(address.longitude)
            if address.longitude is not None
            else None
        ),
        "area": area.name,
        "pincode": area.pincode,
        "city": area.city.name,
    }


# ---------------------------------------------------------------------------
# Provider dispatch
# ---------------------------------------------------------------------------

@transaction.atomic
def dispatch_booking_to_providers(
    *,
    booking_id,
    by=None,
    offers=None,
) -> int:
    """
    Offer a booking to matching providers exactly once.

    Dispatch happens:
        - Immediately for cash bookings.
        - Immediately for online post-service bookings.
        - After successful payment capture for online advance bookings.

    The booking row is locked to prevent duplicate dispatches.
    """

    booking = (
        Booking.objects
        .select_for_update(of=("self",))
        .select_related(
            "service",
            "area",
            "preferred_provider",
        )
        .get(pk=booking_id)
        )

    # Never dispatch a cancelled, expired, or otherwise changed booking.
    if booking.status != Status.REQUESTED:
        return 0

    # Prevent duplicate offers if this function is called more than once.
    existing_requests = booking.requests.count()

    if existing_requests:
        return existing_requests

    # When called after payment capture, refresh provider availability.
    if offers is None:
        offers = list(
            provider_selectors.offers_for_service(
                booking.service_id,
                area_id=booking.area_id,
                available_at=booking.scheduled_at,
            )
        )

        if booking.preferred_provider_id is not None:
            offers = [
                offer
                for offer in offers
                if offer.provider_id == booking.preferred_provider_id
            ]

        offers = offers[:MAX_OFFERS]

    if not offers:
        # Payment may already have been captured.
        # Preserve the payment and expire the booking for admin review.
        _set_status(
            booking,
            Status.EXPIRED,
            by=by,
            remarks=(
                "No providers were available when the booking "
                "was ready for dispatch."
            ),
        )
        return 0

    expires_at = timezone.now() + REQUEST_TTL

    BookingRequest.objects.bulk_create([
        BookingRequest(
            booking=booking,
            provider_id=offer.provider_id,
            expires_at=expires_at,
        )
        for offer in offers
    ])

    _log(
        booking,
        Status.REQUESTED,
        by=by,
        remarks=(
            f"Booking offered to {len(offers)} provider(s)."
        ),
    )

    providers = (
        ProviderProfile.objects
        .filter(
            pk__in=[offer.provider_id for offer in offers]
        )
        .select_related("user")
    )

    for provider in providers:
        _notify_on_commit(
            user=provider.user,
            notification_type=Notification.Type.BOOKING_REQUEST,
            title="New service request",
            body=(
                f"A customer requested {booking.service_name}. "
                "Open your provider portal to review the booking."
            ),
            booking=booking,
        )

    return len(offers)


# ---------------------------------------------------------------------------
# Booking creation
# ---------------------------------------------------------------------------

@transaction.atomic
def create_booking(
    *,
    customer,
    service,
    address,
    scheduled_at,
    payment_mode,
    item_count=1,
    notes="",
    preferred_provider=None,
) -> Booking:
    """
    Create a booking and prepare its payment plan.

    Provider dispatch:
        Cash:
            Dispatch immediately.

        Online with POST_SERVICE policy:
            Dispatch immediately.

        Online with ADVANCE or FULL_UPFRONT policy:
            Wait for successful payment capture before dispatching.

    Multiple-provider booking:
        Uses the catalogue service price.

    Preferred-provider booking:
        Uses that provider's custom service price.
    """

    now = timezone.now()

    if scheduled_at < now + MIN_LEAD:
        raise ValidationError({
            "scheduled_at": "Choose a time at least 1 hour from now."
        })

    if scheduled_at > now + timedelta(days=MAX_DAYS_AHEAD):
        raise ValidationError({
            "scheduled_at": (
                f"Bookings can be made up to {MAX_DAYS_AHEAD} days ahead."
            )
        })

    if not (service.is_active and service.category.is_active):
        raise ValidationError({
            "service": "This service is not available."
        })

    area = address.area

    if not provider_selectors.available_service_ids(
        area.city_id
    ).filter(service_id=service.pk).exists():
        raise ValidationError({
            "service": "This service is not available in your city yet."
        })

    offers = list(
        provider_selectors.offers_for_service(
            service.pk,
            area_id=area.pk,
            available_at=scheduled_at,
        )
    )

    if preferred_provider is not None:
        offers = [
            offer
            for offer in offers
            if offer.provider_id == preferred_provider.pk
        ]

        if not offers:
            raise ValidationError({
                "provider": "This provider is not available at that time."
            })

        unit_price = offers[0].custom_price
        if unit_price is None:
            unit_price = service.base_price
        duration = offers[0].estimated_duration_minutes

    else:
        if not offers:
            raise ValidationError({
                "scheduled_at": (
                    "No provider is available at that time. "
                    "Please choose another time."
                )
            })

        offers = offers[:MAX_OFFERS]

        unit_price = service.base_price
        duration = service.estimated_duration_minutes

    booking = Booking.objects.create(
        customer=customer,
        service=service,
        address=address,
        area=area,
        preferred_provider=preferred_provider,
        scheduled_at=scheduled_at,
        duration_minutes=duration,
        ends_at=scheduled_at + timedelta(minutes=duration),
        item_count=item_count,
        customer_notes=notes,
        payment_mode=payment_mode,
        service_name=service.name,
        pricing_type=service.pricing_type,
        unit_price=unit_price,
        estimated_total=(
            Decimal(unit_price) * item_count
        ).quantize(Decimal("0.01")),
        address_snapshot=_address_snapshot(address),
    )

    booking.reference = f"JB{booking.pk:07d}"
    booking.save(update_fields=["reference"])

    # Create the payment-plan snapshot and initial payment transaction.
    plan = create_booking_payment_plan(
        booking=booking,
        payment_mode=payment_mode,
    )

    # Cash and online post-service bookings do not need an advance.
    if (
        payment_mode == "cash"
        or plan.required_advance <= Decimal("0.00")
    ):
        dispatch_booking_to_providers(
            booking_id=booking.pk,
            by=customer,
            offers=offers,
        )

    else:
        # Do not create provider offers or notifications yet.
        # The Razorpay capture webhook will dispatch this booking.
        _log(
            booking,
            Status.REQUESTED,
            by=customer,
            remarks=(
                "Booking created. Waiting for successful online "
                "advance payment before provider dispatch."
            ),
        )

    # Notify active admins after the booking transaction commits.
    payment_pending = (
        payment_mode != "cash"
        and plan.required_advance > Decimal("0.00")
    )

    notification_body = (
        f"Booking {booking.reference} for {booking.service_name} "
        f"was created by {customer.full_name}."
    )

    if payment_pending:
        notification_body += (
            " Waiting for successful online advance payment."
        )

    notify_admins(
        notification_type=Notification.Type.ADMIN_BOOKING_CREATED,
        title="New booking created",
        body=notification_body,
        booking=booking,
    )

    return booking


# ---------------------------------------------------------------------------
# Provider request expiry
# ---------------------------------------------------------------------------

@transaction.atomic
def expire_stale_requests(*, booking_id=None, now=None) -> int:
    """
    Expire unanswered provider offers.

    A booking expires when it has no outstanding offers.
    """

    now = now or timezone.now()

    stale_requests = BookingRequest.objects.filter(
        status=ReqStatus.OFFERED,
        expires_at__lte=now,
    )

    if booking_id:
        stale_requests = stale_requests.filter(
            booking_id=booking_id
        )

    booking_ids = list(
        stale_requests.values_list(
            "booking_id",
            flat=True,
        ).distinct()
    )

    count = stale_requests.update(
        status=ReqStatus.EXPIRED,
        responded_at=now,
    )

    bookings = (
        Booking.objects
        .select_for_update()
        .select_related("customer", "service")
        .filter(
            pk__in=booking_ids,
            status=Status.REQUESTED,
        )
    )

    for booking in bookings:
        if not booking.requests.filter(
            status=ReqStatus.OFFERED
        ).exists():

            _set_status(
                booking,
                Status.EXPIRED,
                remarks="No provider accepted in time.",
            )

            _notify_on_commit(
                user=booking.customer,
                notification_type=Notification.Type.BOOKING_DECLINED,
                title="Booking request expired",
                body=(
                    f"No provider accepted your {booking.service.name} "
                    "booking in time. Please choose another time."
                ),
                booking=booking,
            )

    return count


@transaction.atomic
def expire_unpaid_bookings(*, now=None) -> int:
    """
    Expire bookings whose required online advance was never paid.

    Such bookings are never dispatched, so they have no provider offers
    and expire_stale_requests() can't see them. A booking is released only
    when no payment for it is in flight or captured.
    """

    now = now or timezone.now()

    candidates = (
        Booking.objects
        .select_for_update(of=("self",))
        .filter(
            status=Status.REQUESTED,
            created_at__lte=now - PAYMENT_WINDOW,
            requests__isnull=True,
            payment_plan__required_advance__gt=0,
        )
    )

    count = 0

    for booking in candidates:
        in_flight = booking.payments.filter(
            status__in=(
                Payment.Status.PROCESSING,
                Payment.Status.AUTHORIZED,
                Payment.Status.CAPTURED,
            )
        ).exists()

        if in_flight:
            continue

        booking.payments.filter(
            status=Payment.Status.PENDING,
        ).update(
            status=Payment.Status.CANCELLED,
            failure_reason="Booking expired before payment.",
        )

        _set_status(
            booking,
            Status.EXPIRED,
            remarks="The advance payment was not made in time.",
        )

        count += 1

    return count


# ---------------------------------------------------------------------------
# Provider accept / decline
# ---------------------------------------------------------------------------

def _require_open_offer(
    booking_request,
    provider,
    booking,
):
    """Validate that an offer is still available to this provider."""

    if booking_request.provider_id != provider.pk:
        raise ValidationError({
            "detail": "This request belongs to another provider."
        })

    if (
        booking_request.status == ReqStatus.EXPIRED
        or booking.status == Status.EXPIRED
    ):
        raise ValidationError({
            "detail": "This offer has expired."
        })

    if booking.status == Status.CANCELLED:
        raise ValidationError({
            "detail": "This booking was cancelled."
        })

    if booking.assigned_provider_id == provider.pk:
        raise ValidationError({
            "detail": "You have already accepted this booking."
        })

    if booking.status != Status.REQUESTED:
        raise Conflict(
            "This booking was already taken by another provider."
        )

    if booking_request.status != ReqStatus.OFFERED:
        raise ValidationError({
            "detail": (
                f"This request is already {booking_request.status}."
            )
        })


def accept_request(
    *,
    booking_request,
    provider,
) -> Booking:
    """Accept an offer while preventing concurrent booking conflicts."""

    expire_stale_requests(
        booking_id=booking_request.booking_id
    )

    with transaction.atomic():
        booking = (
            Booking.objects
            .select_for_update()
            .select_related("service", "customer")
            .get(pk=booking_request.booking_id)
        )

        booking_request = (
            BookingRequest.objects
            .select_for_update()
            .get(pk=booking_request.pk)
        )

        _require_open_offer(
            booking_request,
            provider,
            booking,
        )

        locked_provider = (
            ProviderProfile.objects
            .select_for_update()
            .get(pk=provider.pk)
        )

        if (
            locked_provider.approval_status
            != ProviderProfile.ApprovalStatus.APPROVED
        ):
            raise PermissionDenied(
                "Your account is not approved to accept jobs."
            )

        offer = ProviderService.objects.filter(
            provider=locked_provider,
            service=booking.service,
            is_active=True,
        ).first()

        minutes = (
            offer.estimated_duration_minutes
            if offer
            else booking.duration_minutes
        )

        if not provider_selectors.is_within_availability(
            locked_provider,
            booking.scheduled_at,
            minutes,
        ):
            raise ValidationError({
                "detail": (
                    "You are not available at this time. "
                    "Update your schedule first."
                )
            })

        if selectors.provider_conflicts(
            locked_provider.pk,
            booking.scheduled_at,
            minutes,
            exclude_booking_id=booking.pk,
        ).exists():
            raise ValidationError({
                "detail": (
                    "You already have a booking that overlaps this time."
                )
            })

        now = timezone.now()

        booking.assigned_provider = locked_provider
        booking.accepted_at = now
        booking.duration_minutes = minutes
        booking.ends_at = (
            booking.scheduled_at + timedelta(minutes=minutes)
        )
        booking.start_code = new_start_code()

        booking.save(update_fields=[
            "assigned_provider",
            "accepted_at",
            "duration_minutes",
            "ends_at",
            "start_code",
            "updated_at",
        ])

        _set_status(
            booking,
            Status.ACCEPTED,
            by=locked_provider.user,
            remarks="Accepted by the provider.",
        )

        booking_request.status = ReqStatus.ACCEPTED
        booking_request.responded_at = now

        booking_request.save(update_fields=[
            "status",
            "responded_at",
        ])

        booking.requests.filter(
            status=ReqStatus.OFFERED
        ).exclude(
            pk=booking_request.pk
        ).update(
            status=ReqStatus.WITHDRAWN,
            responded_at=now,
        )

        _notify_on_commit(
            user=booking.customer,
            notification_type=Notification.Type.BOOKING_ACCEPTED,
            title="Booking accepted",
            body=(
                f"Your booking for {booking.service.name} "
                "has been accepted by a provider."
            ),
            booking=booking,
        )

        return booking


def decline_request(
    *,
    booking_request,
    provider,
    reason="",
) -> BookingRequest:
    """Decline a provider offer."""

    expire_stale_requests(
        booking_id=booking_request.booking_id
    )

    with transaction.atomic():
        booking = (
            Booking.objects
            .select_for_update()
            .select_related("customer", "service")
            .get(pk=booking_request.booking_id)
        )

        booking_request = (
            BookingRequest.objects
            .select_for_update()
            .get(pk=booking_request.pk)
        )

        _require_open_offer(
            booking_request,
            provider,
            booking,
        )

        booking_request.status = ReqStatus.DECLINED
        booking_request.responded_at = timezone.now()
        booking_request.decline_reason = (reason or "").strip()

        booking_request.save(update_fields=[
            "status",
            "responded_at",
            "decline_reason",
        ])

        if not booking.requests.filter(
            status=ReqStatus.OFFERED
        ).exists():

            _set_status(
                booking,
                Status.EXPIRED,
                remarks="Every provider declined or did not answer.",
            )

            _notify_on_commit(
                user=booking.customer,
                notification_type=Notification.Type.BOOKING_DECLINED,
                title="No provider available",
                body=(
                    f"No provider is available for your "
                    f"{booking.service.name} booking. "
                    "Please choose another time."
                ),
                booking=booking,
            )

        return booking_request


# ---------------------------------------------------------------------------
# Booking cancellation
# ---------------------------------------------------------------------------

_ROLE_REASONS = {
    "customer": CUSTOMER_REASONS,
    "provider": PROVIDER_REASONS,
    "admin": ADMIN_REASONS,
}

_CANCELLABLE = {
    "customer": {
        Status.REQUESTED,
        Status.ACCEPTED,
    },
    "provider": {
        Status.ACCEPTED,
    },
    "admin": {
        Status.REQUESTED,
        Status.ACCEPTED,
        Status.IN_PROGRESS,
    },
}


def cancel_booking(
    *,
    booking,
    by,
    role,
    reason_code,
    note="",
) -> Booking:
    """Cancel a booking with a role-specific reason."""

    note = (note or "").strip()

    if reason_code not in _ROLE_REASONS[role]:
        raise ValidationError({
            "reason_code": "Choose one of the listed reasons."
        })

    if reason_code == CancelReason.OTHER and not note:
        raise ValidationError({
            "note": "Please describe the reason."
        })

    with transaction.atomic():
        booking = (
            Booking.objects
            .select_for_update()
            .select_related("customer", "service")
            .get(pk=booking.pk)
        )

        if booking.status not in _CANCELLABLE[role]:
            if booking.status == Status.IN_PROGRESS:
                raise ValidationError({
                    "detail": (
                        "A job that has started cannot be cancelled here. "
                        "Please contact support."
                    )
                })

            if (
                booking.status == Status.REQUESTED
                and role == "provider"
            ):
                raise ValidationError({
                    "detail": "Decline the request instead."
                })

            raise ValidationError({
                "detail": (
                    f"This booking is already {booking.status} "
                    "and cannot be cancelled."
                )
            })

        now = timezone.now()

        late = (
            role in ("customer", "provider")
            and booking.status == Status.ACCEPTED
            and booking.scheduled_at - now < FREE_CANCEL_WINDOW
        )

        booking.cancelled_at = now
        booking.cancelled_by = by
        booking.cancelled_by_role = role
        booking.cancellation_reason_code = reason_code
        booking.cancellation_note = note
        booking.cancelled_late = late

        booking.save(update_fields=[
            "cancelled_at",
            "cancelled_by",
            "cancelled_by_role",
            "cancellation_reason_code",
            "cancellation_note",
            "cancelled_late",
            "updated_at",
        ])

        label = CancelReason(reason_code).label

        remarks = (
            f"Cancelled by the {role}: {label}."
            + (f" {note}" if note else "")
            + (" (late cancellation)" if late else "")
        )

        _set_status(
            booking,
            Status.CANCELLED,
            by=by,
            remarks=remarks,
        )

        booking.requests.filter(
            status=ReqStatus.OFFERED
        ).update(
            status=ReqStatus.WITHDRAWN,
            responded_at=now,
        )

        notification_body = (
            f"Booking {booking.reference} for "
            f"{booking.service_name} was cancelled by the {role}."
        )

        if role == "customer":
            if booking.assigned_provider:
                _notify_on_commit(
                    user=booking.assigned_provider.user,
                    notification_type=Notification.Type.BOOKING_CANCELLED,
                    title="Booking cancelled",
                    body=notification_body,
                    booking=booking,
                )

        elif role == "provider":
            _notify_on_commit(
                user=booking.customer,
                notification_type=Notification.Type.BOOKING_CANCELLED,
                title="Booking cancelled",
                body=notification_body,
                booking=booking,
            )

        elif role == "admin":
            _notify_on_commit(
                user=booking.customer,
                notification_type=Notification.Type.BOOKING_CANCELLED,
                title="Booking cancelled by admin",
                body=notification_body,
                booking=booking,
            )

            if booking.assigned_provider:
                _notify_on_commit(
                    user=booking.assigned_provider.user,
                    notification_type=Notification.Type.BOOKING_CANCELLED,
                    title="Booking cancelled by admin",
                    body=notification_body,
                    booking=booking,
                )

        return booking


# ---------------------------------------------------------------------------
# Provider starts a job
# ---------------------------------------------------------------------------

def start_window(booking):
    """Return the permitted start window."""

    opens = booking.scheduled_at - START_OPENS_BEFORE
    closes = booking.scheduled_at + START_CLOSES_AFTER

    return opens, closes


def start_job(
    *,
    booking,
    provider,
    code,
) -> Booking:
    """
    Start an accepted booking using the customer's start code.

    Wrong attempts are committed before the validation error is raised.
    """

    outcome = "ok"

    with transaction.atomic():
        booking = (
            Booking.objects
            .select_for_update()
            .get(pk=booking.pk)
        )

        if booking.assigned_provider_id != provider.pk:
            raise ValidationError({
                "detail": "This booking is not assigned to you."
            })

        if booking.status != Status.ACCEPTED:
            raise ValidationError({
                "detail": "Only an accepted booking can be started."
            })

        now = timezone.now()
        opens, closes = start_window(booking)

        if now < opens:
            raise ValidationError({
                "detail": (
                    "You can start this job from "
                    f"{timezone.localtime(opens):%d %b %Y, %H:%M}."
                )
            })

        if now > closes:
            raise ValidationError({
                "detail": (
                    "The start window has passed. "
                    "Please contact support."
                )
            })

        if booking.start_attempts >= MAX_START_ATTEMPTS:
            raise ValidationError({
                "detail": (
                    "Too many wrong codes. Please contact support."
                )
            })

        if not booking.start_code:
            ensure_start_code(booking)
            outcome = "no_code"

        elif not hmac.compare_digest(
            booking.start_code,
            str(code),
        ):
            booking.start_attempts += 1

            booking.save(update_fields=[
                "start_attempts",
                "updated_at",
            ])

            outcome = "wrong"

        else:
            booking.started_at = now

            booking.save(update_fields=[
                "started_at",
                "updated_at",
            ])

            _set_status(
                booking,
                Status.IN_PROGRESS,
                by=provider.user,
                remarks=(
                    "Job started: the customer's code was entered."
                ),
            )

            _notify_on_commit(
                user=booking.customer,
                notification_type=Notification.Type.JOB_STARTED,
                title="Service started",
                body=(
                    f"Your {booking.service_name} service has started. "
                    "You can track your booking in Joli."
                ),
                booking=booking,
            )

    if outcome == "no_code":
        raise ValidationError({
            "detail": (
                "Ask the customer for the start code shown in their app, "
                "then try again."
            )
        })

    if outcome == "wrong":
        attempts_left = MAX_START_ATTEMPTS - booking.start_attempts

        raise ValidationError({
            "code": (
                f"That code is not correct. "
                f"{attempts_left} attempt(s) left."
            )
        })

    return booking


# ---------------------------------------------------------------------------
# Provider submits completion report
# ---------------------------------------------------------------------------

@transaction.atomic
def complete_job(
    *,
    booking,
    provider,
    service_subtotal,
    discount_amount=Decimal("0.00"),
    tax_amount=Decimal("0.00"),
    work_description,
    note="",
):
    """
    Submit a final service report for admin review.

    This does not complete the booking.
    The booking remains IN_PROGRESS until admin approval.
    """

    booking = (
        Booking.objects
        .select_for_update()
        .get(pk=booking.pk)
    )

    if booking.assigned_provider_id != provider.pk:
        raise ValidationError({
            "detail": "This booking is not assigned to you."
        })

    if booking.status != Status.IN_PROGRESS:
        raise ValidationError({
            "detail": (
                "Only a job that has been started can be submitted."
            )
        })

    existing_report = BookingCompletionReport.objects.filter(
        booking=booking,
        status__in=[
            BookingCompletionReport.Status.PENDING,
            BookingCompletionReport.Status.APPROVED,
        ],
    ).exists()

    if existing_report:
        raise ValidationError({
            "detail": (
                "A pending or approved completion report "
                "already exists."
            )
        })

    try:
        with transaction.atomic():
            report = BookingCompletionReport.objects.create(
                booking=booking,
                provider=provider,
                submitted_by=provider.user,
                service_subtotal=service_subtotal,
                discount_amount=discount_amount,
                tax_amount=tax_amount,
                work_description=work_description.strip(),
                provider_note=note.strip(),
            )
    except IntegrityError:
        raise ValidationError({
            "detail": (
                "A pending or approved completion report "
                "already exists."
            )
        })

    notify_admins(
        notification_type=(
            Notification.Type.ADMIN_COMPLETION_REPORT_SUBMITTED
        ),
        title="Completion report submitted",
        body=(
            f"Provider {provider.user.full_name} submitted a "
            f"completion report for booking {booking.reference}."
        ),
        booking=booking,
    )

    return report


# ---------------------------------------------------------------------------
# Commission rule selection
# ---------------------------------------------------------------------------

def get_active_commission_rule(
    *,
    service,
    at=None,
):
    """
    Get the active commission rule.

    Priority:
        1. Service-specific rule.
        2. Global rule.

    Returns None if no active rule exists.
    """

    at = at or timezone.now()

    active_rules = (
        CommissionRule.objects
        .filter(
            is_active=True,
            effective_from__lte=at,
        )
        .filter(
            models.Q(effective_until__isnull=True)
            | models.Q(effective_until__gt=at)
        )
    )

    service_rule = (
        active_rules
        .filter(
            service=service,
            is_global=False,
        )
        .order_by(
            "-effective_from",
            "-created_at",
        )
        .first()
    )

    if service_rule:
        return service_rule

    return (
        active_rules
        .filter(
            is_global=True,
            service__isnull=True,
        )
        .order_by(
            "-effective_from",
            "-created_at",
        )
        .first()
    )


# ---------------------------------------------------------------------------
# Invoice and provider earning creation
# ---------------------------------------------------------------------------

def create_invoice_and_provider_earning(
    *,
    booking,
    report,
    approved_by,
    at,
):
    """
    Create an issued invoice and provider earning.

    This function is called from the atomic approval workflow.
    """

    if Invoice.objects.filter(booking=booking).exists():
        raise ValidationError({
            "invoice": (
                "An invoice already exists for this booking."
            )
        })

    rule = get_active_commission_rule(
        service=booking.service,
        at=at,
    )

    if rule is None:
        raise ValidationError({
            "commission": (
                "No active commission rule is configured for this "
                "service. Configure a service-specific or global "
                "rule before approval."
            )
        })

    service_amount = report.approved_service_amount.quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )

    tax_amount = report.tax_amount.quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )

    total_amount = service_amount + tax_amount

    validate_refund_allocations_for_invoice(
        booking_id=booking.pk,
        service_amount=service_amount,
        tax_amount=tax_amount,
    )

    invoice_number = f"JOLI-{booking.reference or booking.pk}"

    invoice = Invoice.objects.create(
        booking=booking,
        customer=booking.customer,
        provider=report.provider,
        invoice_number=invoice_number,
        customer_name=booking.customer.full_name,
        customer_phone=booking.customer.phone,
        customer_email=booking.customer.email or "",
        provider_name=report.provider.user.full_name,
        provider_business_name=report.provider.business_name,
        service_subtotal=report.service_subtotal,
        discount_amount=report.discount_amount,
        approved_service_amount=service_amount,
        tax_amount=tax_amount,
        total_amount=total_amount,
        currency=booking.currency,
        status=Invoice.Status.ISSUED,
        issued_at=at,
        due_at=at + timedelta(days=30),
        notes=report.work_description,
    )

    InvoiceItem.objects.create(
        invoice=invoice,
        description=report.work_description[:255],
        quantity=Decimal("1.00"),
        unit_price=report.service_subtotal,
        discount_amount=report.discount_amount,
        tax_rate=Decimal("0.000"),
        tax_amount=tax_amount,
        service_amount=service_amount,
        total_amount=total_amount,
    )

    commission_rate = Decimal(rule.percentage)

    commissionable_amount = service_amount

    commission_amount = (
        commissionable_amount
        * commission_rate
        / Decimal("100")
    ).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )

    provider_net_amount = (
        commissionable_amount - commission_amount
    )

    earning = ProviderEarning.objects.create(
        invoice=invoice,
        booking=booking,
        provider=report.provider,
        commission_rule=rule,
        currency=booking.currency,
        approved_service_amount=service_amount,
        excluded_tax_amount=tax_amount,
        refunded_service_amount=Decimal("0.00"),
        commissionable_amount=commissionable_amount,
        commission_rate=commission_rate,
        commission_amount=commission_amount,
        provider_net_amount=provider_net_amount,
        paid_amount=Decimal("0.00"),
        status=ProviderEarning.Status.PENDING,
        approved_at=at,
        notes=(
            f"Created after admin approval by user {approved_by.pk}."
        ),
    )

    # A refund may have succeeded before this invoice and earning existed.
    # Recalculate using the already successful refund records.
    previous_successful_refund = (
        Refund.objects
        .filter(
            payment__booking_id=booking.pk,
            status=Refund.Status.SUCCEEDED,
        )
        .order_by("created_at", "pk")
        .first()
    )

    if previous_successful_refund:
        recalculate_provider_earning_after_refund(
            earning_id=earning.pk,
            refund=previous_successful_refund,
            admin_user=approved_by,
        )

    return invoice


# ---------------------------------------------------------------------------
# Admin approves completion report
# ---------------------------------------------------------------------------

@transaction.atomic
def approve_completion_report(
    *,
    report_id,
    admin_user,
    review_note="",
):
    """
    Approve a completion report.

    Atomic workflow:
        1. Lock booking.
        2. Lock completion report.
        3. Validate report and booking.
        4. Create invoice.
        5. Create provider earning.
        6. Reconcile previously captured payments.
        7. Approve report.
        8. Complete booking.

    Payment reconciliation:
        - Includes any advance payments captured before invoice creation.
        - Updates invoice payment status.
        - Makes provider earning AVAILABLE only when the invoice
          is fully paid.
    """

    # Always lock the booking first. This matches complete_job().
    report_booking_id = (
        BookingCompletionReport.objects
        .filter(pk=report_id)
        .values_list("booking_id", flat=True)
        .first()
    )

    if report_booking_id is None:
        raise NotFound("Completion report not found.")

    booking = (
        Booking.objects
        .select_for_update()
        .select_related(
            "customer",
            "service",
        )
        .get(pk=report_booking_id)
    )

    report = (
        BookingCompletionReport.objects
        .select_for_update()
        .select_related(
            "provider__user",
        )
        .get(pk=report_id)
    )

    if report.status != BookingCompletionReport.Status.PENDING:
        raise ValidationError({
            "report": (
                "Only pending completion reports can be approved."
            )
        })

    if booking.status != Status.IN_PROGRESS:
        raise ValidationError({
            "booking": (
                "Only an in-progress booking can be completed."
            )
        })

    if booking.assigned_provider_id != report.provider_id:
        raise ValidationError({
            "provider": (
                "The report provider does not match "
                "the assigned provider."
            )
        })

    now = timezone.now()

    # 1. Create the issued invoice and provider earning.
    invoice = create_invoice_and_provider_earning(
        booking=booking,
        report=report,
        approved_by=admin_user,
        at=now,
    )

    # 2. Reconcile payments already captured for this booking.
    # This includes an advance paid before invoice generation.
    reconcile_invoice_payment(
        invoice_id=invoice.pk,
    )

    # 3. Approve the completion report.
    report.status = BookingCompletionReport.Status.APPROVED
    report.reviewed_by = admin_user
    report.reviewed_at = now
    report.review_note = (review_note or "").strip()

    report.save(update_fields=[
        "status",
        "reviewed_by",
        "reviewed_at",
        "review_note",
    ])

    # 4. The database constraint requires completed_at
    # before changing the booking to COMPLETED.
    booking.completed_at = now

    booking.save(update_fields=[
        "completed_at",
        "updated_at",
    ])

    # 5. Complete the booking and record its status history.
    _set_status(
        booking,
        Status.COMPLETED,
        by=admin_user,
        remarks="Completion report approved by admin.",
    )

    return report, invoice


# ---------------------------------------------------------------------------
# Admin rejects completion report
# ---------------------------------------------------------------------------

@transaction.atomic
def reject_completion_report(
    *,
    report_id,
    admin_user,
    reason,
):
    """
    Reject a completion report.

    The booking remains IN_PROGRESS, allowing provider resubmission.
    Previous rejected reports remain in the database for audit history.
    """

    report_booking_id = (
        BookingCompletionReport.objects
        .filter(pk=report_id)
        .values_list("booking_id", flat=True)
        .first()
    )

    if report_booking_id is None:
        raise NotFound("Completion report not found.")

    booking = (
        Booking.objects
        .select_for_update()
        .get(pk=report_booking_id)
    )

    report = (
        BookingCompletionReport.objects
        .select_for_update()
        .get(pk=report_id)
    )

    if report.status != BookingCompletionReport.Status.PENDING:
        raise ValidationError({
            "report": (
                "Only pending completion reports can be rejected."
            )
        })

    reason = (reason or "").strip()

    if not reason:
        raise ValidationError({
            "reason": "A rejection reason is required."
        })

    report.status = BookingCompletionReport.Status.REJECTED
    report.reviewed_by = admin_user
    report.reviewed_at = timezone.now()
    report.review_note = reason

    report.save(update_fields=[
        "status",
        "reviewed_by",
        "reviewed_at",
        "review_note",
    ])

    return report