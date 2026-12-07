from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.locations.pagination import StandardPagination

from .permissions import IsAdminRole
from .serializers import (
    AdminCustomerDetailSerializer,
    AdminCustomerListSerializer,
    CustomerReinstateSerializer,
    CustomerSuspendSerializer,
)
from . import services

User = get_user_model()


def admin_customer_queryset():
    return (
        User.objects.filter(role=User.Role.CUSTOMER)
        .annotate(booking_count=Count("bookings", distinct=True))
        .order_by("-date_joined", "-id")
    )


class AdminCustomerListView(generics.ListAPIView):
    """
    GET /api/v1/users/admin/customers/

    Optional query parameters:
      search: name, phone or email
      status: active or suspended
    """

    serializer_class = AdminCustomerListSerializer
    permission_classes = [IsAdminRole]
    pagination_class = StandardPagination

    def get_queryset(self):
        queryset = admin_customer_queryset()

        wanted_status = self.request.query_params.get("status", "").strip()
        if wanted_status == "active":
            queryset = queryset.filter(
                is_active=True,
                suspended_at__isnull=True,
            )
        elif wanted_status == "suspended":
            queryset = queryset.filter(suspended_at__isnull=False)
        elif wanted_status not in ("", "all"):
            raise ValidationError({
                "status": "Must be one of: active, suspended, all."
            })

        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(full_name__icontains=search)
                | Q(phone__icontains=search)
                | Q(email__icontains=search)
            )

        return queryset


class AdminCustomerDetailView(generics.RetrieveAPIView):
    serializer_class = AdminCustomerDetailSerializer
    permission_classes = [IsAdminRole]
    lookup_url_kwarg = "pk"

    def get_queryset(self):
        return admin_customer_queryset()


class _AdminCustomerActionView(APIView):
    permission_classes = [IsAdminRole]

    def respond(self, customer_id):
        customer = admin_customer_queryset().filter(pk=customer_id).first()
        if customer is None:
            from rest_framework.exceptions import NotFound
            raise NotFound("Customer not found.")

        return Response(
            AdminCustomerDetailSerializer(customer).data
        )


class AdminCustomerSuspendView(_AdminCustomerActionView):
    def post(self, request, pk):
        serializer = CustomerSuspendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        services.suspend_customer(
            customer_id=pk,
            admin=request.user,
            reason=serializer.validated_data["reason"],
        )
        return self.respond(pk)


class AdminCustomerReinstateView(_AdminCustomerActionView):
    def post(self, request, pk):
        serializer = CustomerReinstateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        services.reinstate_customer(
            customer_id=pk,
            admin=request.user,
            note=serializer.validated_data["note"],
        )
        return self.respond(pk)
