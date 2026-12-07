from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from apps.services.models import Service

from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.locations.pagination import StandardPagination
from apps.providers.models import ProviderProfile
from apps.users.permissions import (
    IsAdminRole,
    IsCustomerRole,
    IsProviderRole,
)

from .models import Review
from .serializers import (
    ReviewCreateSerializer,
    ReviewModerationSerializer,
    ReviewReadSerializer,
    AdminReviewReadSerializer,
    PublicReviewReadSerializer
)


def review_queryset():
    return Review.objects.select_related(
        "booking",
        "customer",
        "provider",
        "provider__user",
        "service",
    )


class CustomerReviewCreateView(generics.CreateAPIView):
    serializer_class = ReviewCreateSerializer
    permission_classes = [IsCustomerRole]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        review = serializer.save()

        return Response(
            ReviewReadSerializer(review).data,
            status=status.HTTP_201_CREATED,
        )



class CustomerBookingReviewView(APIView):
    permission_classes = [IsCustomerRole]

    def get(self, request, booking_id):
        from apps.bookings.models import Booking

        booking = get_object_or_404(
            Booking.objects.select_related(
                "assigned_provider",
                "service",
            ),
            pk=booking_id,
            customer=request.user,
        )

        review = review_queryset().filter(
            booking=booking,
            customer=request.user,
        ).first()

        can_review = (
            booking.status == Booking.Status.COMPLETED
            and booking.completed_at is not None
            and booking.assigned_provider_id is not None
            and review is None
        )

        reason = None

        if review is not None:
            reason = "already_reviewed"
        elif booking.status != Booking.Status.COMPLETED or not booking.completed_at:
            reason = "booking_not_completed"
        elif booking.assigned_provider_id is None:
            reason = "provider_not_assigned"

        return Response({
            "review": (
                ReviewReadSerializer(review).data
                if review else None
            ),
            "can_review": can_review,
            "reason": reason,
        })


class ProviderReviewListView(generics.ListAPIView):
    serializer_class = ReviewReadSerializer
    permission_classes = [IsProviderRole]
    pagination_class = StandardPagination

    def get_queryset(self):
        try:
            provider = ProviderProfile.objects.get(user=self.request.user)
        except ProviderProfile.DoesNotExist:
            return Review.objects.none()

        queryset = review_queryset().filter(
                provider=provider,
                is_visible=True,
            )

        rating = self.request.query_params.get("rating")
        if rating:
            if rating not in {"1", "2", "3", "4", "5"}:
                raise ValidationError({
                    "rating": "Choose a rating from 1 to 5."
                })
            queryset = queryset.filter(rating=int(rating))

        return queryset


class AdminReviewListView(generics.ListAPIView):
    serializer_class = AdminReviewReadSerializer
    permission_classes = [IsAdminRole]
    pagination_class = StandardPagination

    def get_queryset(self):
        queryset = review_queryset()

        visibility = self.request.query_params.get("is_visible")
        if visibility is not None:
            if visibility not in {"true", "false"}:
                raise ValidationError({
                    "is_visible": "Choose true or false."
                })
            queryset = queryset.filter(
                is_visible=(visibility == "true")
            )

        rating = self.request.query_params.get("rating")
        if rating:
            if rating not in {"1", "2", "3", "4", "5"}:
                raise ValidationError({
                    "rating": "Choose a rating from 1 to 5."
                })
            queryset = queryset.filter(rating=int(rating))

        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(booking__reference__icontains=search)
                | Q(customer__full_name__icontains=search)
                | Q(provider__business_name__icontains=search)
                | Q(provider__user__full_name__icontains=search)
                | Q(service__name__icontains=search)
                | Q(comment__icontains=search)
            )

        return queryset


class AdminReviewModerateView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        review = get_object_or_404(Review, pk=pk)

        serializer = ReviewModerationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        review.is_visible = serializer.validated_data["is_visible"]
        review.moderation_note = serializer.validated_data[
            "moderation_note"
        ]
        review.moderated_by = request.user
        review.moderated_at = timezone.now()

        review.save(update_fields=[
            "is_visible",
            "moderation_note",
            "moderated_by",
            "moderated_at",
            "updated_at",
        ])

        return Response({
            "message": (
                "Review restored."
                if review.is_visible
                else "Review hidden."
            ),
            "review": AdminReviewReadSerializer(review).data,
        })


class PublicServiceReviewListView(generics.ListAPIView):
    """
    Public, read-only reviews for a service.

    Only moderated-visible reviews contribute to the
    review list and aggregate statistics.
    """

    serializer_class = PublicReviewReadSerializer
    permission_classes = []
    authentication_classes = []
    pagination_class = StandardPagination

    def get_queryset(self):
        service_id = self.kwargs["service_id"]

        self.service = get_object_or_404(
            Service,
            pk=service_id,
        )

        return review_queryset().filter(
            service=self.service,
            is_visible=True,
        )

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())

        stats = queryset.aggregate(
            total=Count("id"),
            average=Avg("rating"),
            five=Count("id", filter=Q(rating=5)),
            four=Count("id", filter=Q(rating=4)),
            three=Count("id", filter=Q(rating=3)),
            two=Count("id", filter=Q(rating=2)),
            one=Count("id", filter=Q(rating=1)),
        )

        page = self.paginate_queryset(queryset)

        if page is not None:
            serializer = self.get_serializer(page, many=True)
            pagination_data = self.get_paginated_response(
                serializer.data
            ).data
        else:
            serializer = self.get_serializer(queryset, many=True)
            pagination_data = {
                "count": len(serializer.data),
                "next": None,
                "previous": None,
                "results": serializer.data,
            }

        return Response({
            "average_rating": (
                round(float(stats["average"]), 1)
                if stats["average"] is not None
                else 0
            ),
            "total_reviews": stats["total"],
            "rating_distribution": {
                "5": stats["five"],
                "4": stats["four"],
                "3": stats["three"],
                "2": stats["two"],
                "1": stats["one"],
            },
            **pagination_data,
        })
