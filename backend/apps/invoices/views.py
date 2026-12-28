from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from apps.invoices.serializers import CustomerInvoiceSerializer
from apps.invoices.selectors import (
    get_customer_invoice,
    get_customer_invoices,
)
from apps.users.permissions import IsCustomerRole
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView

from apps.invoices.pdf_service import generate_invoice_pdf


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

class CustomerInvoicePDFView(APIView):
    permission_classes = [IsAuthenticated, IsCustomerRole]

    def get(self, request, invoice_id):
        invoice = get_object_or_404(
            get_customer_invoice(
                customer=request.user,
                invoice_id=invoice_id,
            )
        )

        pdf_buffer = generate_invoice_pdf(invoice)

        return FileResponse(
            pdf_buffer,
            as_attachment=True,
            filename=f"{invoice.invoice_number}.pdf",
            content_type="application/pdf",
        )