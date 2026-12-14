"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.authentication.urls")),
    path("api/v1/locations/", include("apps.locations.urls")),
    path("api/v1/services/", include("apps.services.urls")),
    path("api/v1/providers/", include("apps.providers.urls")),
    path("api/v1/bookings/", include("apps.bookings.urls")),
    path("api/v1/notifications/", include("apps.notifications.urls")),
    path("api/v1/payments/", include("apps.payments.urls")),
    path("api/v1/invoices/", include("apps.invoices.urls")),
    path("api/v1/commissions/", include("apps.commissions.urls")),
    path("api/v1/users/", include("apps.users.urls")),
    path("api/v1/reviews/", include("apps.reviews.urls")),
    path("api/v1/ai/", include("apps.ai_assistant.urls")),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
