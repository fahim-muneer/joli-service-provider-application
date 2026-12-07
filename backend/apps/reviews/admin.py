from django.contrib import admin

from .models import Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "booking",
        "customer",
        "provider",
        "rating",
        "is_visible",
        "created_at",
    )
    list_filter = ("rating", "is_visible", "created_at")
    search_fields = (
        "booking__reference",
        "customer__full_name",
        "provider__business_name",
        "comment",
    )
    readonly_fields = (
        "booking",
        "customer",
        "provider",
        "service",
        "rating",
        "comment",
        "created_at",
        "updated_at",
    )