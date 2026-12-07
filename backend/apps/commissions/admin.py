from django.contrib import admin

from .models import (
    ProviderBalanceTransaction,
    ProviderPayoutRecoveryItem,
)


@admin.register(ProviderBalanceTransaction)
class ProviderBalanceTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "provider",
        "direction",
        "amount",
        "currency",
        "refund",
        "created_at",
    )
    list_filter = ("direction", "currency", "created_at")
    search_fields = (
        "provider__business_name",
        "description",
    )
    readonly_fields = (
        "provider",
        "direction",
        "amount",
        "currency",
        "refund",
        "recovery_item",
        "description",
        "created_by",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ProviderPayoutRecoveryItem)
class ProviderPayoutRecoveryItemAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "payout",
        "debit_transaction",
        "amount",
        "created_at",
    )
    readonly_fields = (
        "payout",
        "debit_transaction",
        "amount",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False