from django.contrib import admin

from .models import Booking, BookingCompletionReport, BookingRequest, BookingStatusLog


class RequestInline(admin.TabularInline):
    model = BookingRequest
    extra = 0
    readonly_fields = ("provider", "status", "offered_at", "expires_at", "responded_at")


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("reference", "service_name", "customer", "assigned_provider", "scheduled_at", "status")
    list_filter = ("status", "payment_mode")
    search_fields = ("reference", "customer__phone", "service_name")
    inlines = [RequestInline]


@admin.register(BookingCompletionReport)
class BookingCompletionReportAdmin(admin.ModelAdmin):
    list_display = ("booking", "provider", "service_subtotal", "tax_amount", "status", "submitted_at")
    list_filter = ("status",)
    search_fields = ("booking__reference",)
    readonly_fields = tuple(f.name for f in BookingCompletionReport._meta.fields)

    def has_add_permission(self, request):
        return False


admin.site.register(BookingStatusLog)