from django.urls import path

from . import views

urlpatterns = [
    # Customer
    path(
        "",
        views.CustomerReviewCreateView.as_view(),
        name="review-create",
    ),
    path(
        "bookings/<int:booking_id>/",
        views.CustomerBookingReviewView.as_view(),
        name="customer-booking-review",
    ),

    # Provider
    path(
        "provider/",
        views.ProviderReviewListView.as_view(),
        name="provider-review-list",
    ),

    # Admin
    path(
        "admin/",
        views.AdminReviewListView.as_view(),
        name="admin-review-list",
    ),
    path(
        "admin/<int:pk>/moderate/",
        views.AdminReviewModerateView.as_view(),
        name="admin-review-moderate",
    ),
    # Public
path(
    "services/<int:service_id>/",
    views.PublicServiceReviewListView.as_view(),
    name="public-service-review-list",
),
]