from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from apps.invoices.serializers import CustomerInvoiceSerializer
from apps.invoices.selectors import (
    get_customer_invoice,
    get_customer_invoices,
)
from apps.users.permissions import IsCustomerRole


class CustomerInvoiceListView(generics.ListAPIView):
    serializer_class = CustomerInvoiceSerializer
    permission_classes = [IsAuthenticated, IsCustomerRole]

    def get_queryset(self):
        return get_customer_invoices(self.request.user)


class CustomerInvoiceDetailView(generics.RetrieveAPIView):
    serializer_class = CustomerInvoiceSerializer
    permission_classes = [IsAuthenticated, IsCustomerRole]
    lookup_url_kwarg = "invoice_id"

    def get_queryset(self):
        return get_customer_invoice(
            customer=self.request.user,
            invoice_id=self.kwargs["invoice_id"],
        )
