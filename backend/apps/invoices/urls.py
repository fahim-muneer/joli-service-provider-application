from django.urls import path

from apps.invoices.views import (
    CustomerInvoiceDetailView,
    CustomerInvoiceListView,
    CustomerInvoicePDFView,
)

urlpatterns = [
    path("", CustomerInvoiceListView.as_view(), name="customer-invoice-list"),
    path(
        "<int:invoice_id>/pdf/",
        CustomerInvoicePDFView.as_view(),
        name="customer-invoice-pdf",
    ),
    path(
        "<int:invoice_id>/",
        CustomerInvoiceDetailView.as_view(),
        name="customer-invoice-detail",
    ),
]