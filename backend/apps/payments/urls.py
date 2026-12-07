from django.urls import path

from . import views

urlpatterns = [
    path(
        "history/",
        views.PaymentHistoryView.as_view(),
        name="payment-history",
    ),
    path(
        "admin/",
        views.AdminPaymentListView.as_view(),
        name="admin-payment-list",
    ),
    path(
        "<int:pk>/confirm-cash/",
        views.ConfirmCashPaymentView.as_view(),
        name="payment-confirm-cash",
    ),
    path(
        "<int:pk>/create-order/",
        views.CreateRazorpayOrderView.as_view(),
        name="payment-create-order",
    ),
    path(
        "<int:pk>/verify/",
        views.VerifyRazorpayPaymentView.as_view(),
        name="payment-verify",
    ),
    path(
        "webhook/",
        views.RazorpayWebhookView.as_view(),
        name="razorpay-webhook",
    ),
    path(
    "invoices/<int:invoice_id>/balance/",
    views.CreateInvoiceBalancePaymentView.as_view(),
    name="invoice-balance-payment",
),
    path(
    "admin/<int:payment_id>/refunds/",
    views.AdminCreateRefundRequestView.as_view(),
    name="admin-create-refund-request",
),
    path(
        "admin/<int:pk>/",
        views.AdminPaymentDetailView.as_view(),
        name="admin-payment-detail",
    ),
        path(
        "admin/policies/",
        views.AdminPaymentPolicyListCreateView.as_view(),
        name="admin-payment-policy-list",
    ),
    path(
        "admin/policies/<int:pk>/",
        views.AdminPaymentPolicyDetailView.as_view(),
        name="admin-payment-policy-detail",
    ),
        path(
        "admin/refunds/<int:refund_id>/process/",
        views.AdminProcessRazorpayRefundView.as_view(),
        name="admin-process-razorpay-refund",
    ),
    path(
        "admin/refunds/<int:refund_id>/cash-confirm/",
        views.AdminConfirmCashRefundView.as_view(),
        name="admin-confirm-cash-refund",
    ),
    path(
        "admin/refunds/<int:refund_id>/cancel/",
        views.AdminCancelRefundView.as_view(),
        name="admin-cancel-refund",
    ),


]
