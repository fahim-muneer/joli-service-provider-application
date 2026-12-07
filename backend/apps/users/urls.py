from django.urls import path

from . import views

urlpatterns = [
    path(
        "admin/customers/",
        views.AdminCustomerListView.as_view(),
        name="admin-customer-list",
    ),
    path(
        "admin/customers/<int:pk>/",
        views.AdminCustomerDetailView.as_view(),
        name="admin-customer-detail",
    ),
    path(
        "admin/customers/<int:pk>/suspend/",
        views.AdminCustomerSuspendView.as_view(),
        name="admin-customer-suspend",
    ),
    path(
        "admin/customers/<int:pk>/reinstate/",
        views.AdminCustomerReinstateView.as_view(),
        name="admin-customer-reinstate",
    ),
]
