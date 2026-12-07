
from django.urls import path

from apps.commissions import views


urlpatterns = [
    path(
        "admin/payouts/",
        views.AdminProviderPayoutListCreateView.as_view(),
        name="admin-provider-payout-list",
    ),
    path(
        "admin/payouts/<int:pk>/",
        views.AdminProviderPayoutDetailView.as_view(),
        name="admin-provider-payout-detail",
    ),
    path(
        "admin/payouts/<int:pk>/processing/",
        views.AdminProviderPayoutProcessingView.as_view(),
        name="admin-provider-payout-processing",
    ),
    path(
        "admin/payouts/<int:pk>/confirm/",
        views.AdminProviderPayoutConfirmView.as_view(),
        name="admin-provider-payout-confirm",
    ),
    path(
        "admin/payouts/<int:pk>/fail/",
        views.AdminProviderPayoutFailView.as_view(),
        name="admin-provider-payout-fail",
    ),
    path(
        "admin/payouts/<int:pk>/cancel/",
        views.AdminProviderPayoutCancelView.as_view(),
        name="admin-provider-payout-cancel",
    ),
    path(
    "admin/payouts/eligible/",
    views.AdminProviderPayoutEligibilityView.as_view(),
    name="admin-provider-payout-eligibility",
),
        path(
        "admin/rules/",
        views.AdminCommissionRuleListCreateView.as_view(),
        name="admin-commission-rule-list",
    ),
            path(
        "provider/financial-overview/",
        views.ProviderFinancialOverviewView.as_view(),
        name="provider-financial-overview",
    ),

]
