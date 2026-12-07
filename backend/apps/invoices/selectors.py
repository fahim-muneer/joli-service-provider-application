from apps.invoices.models import Invoice


def get_customer_invoices(customer):
    return (
        Invoice.objects
        .filter(
            customer=customer,
            status=Invoice.Status.ISSUED,
        )
        .select_related(
            "booking",
            "booking__payment_plan",
            "customer",
            "provider",
        )
        .prefetch_related(
            "items",
            "booking__payments__refunds",
        )
        .order_by("-issued_at", "-created_at")
    )


def get_customer_invoice(*, customer, invoice_id):
    return get_customer_invoices(customer).filter(pk=invoice_id)
