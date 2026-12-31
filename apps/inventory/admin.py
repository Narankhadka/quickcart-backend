from django import forms
from django.contrib import admin

from apps.orders.models import Order

from .models import Inventory, StockMovement, Warehouse


class WarehouseAdminForm(forms.ModelForm):
    class Meta:
        model = Warehouse
        fields = "__all__"

    def clean_is_active(self):
        active = self.cleaned_data["is_active"]

        if active or self.instance._state.adding:
            return active

        # Wait for ongoing checkout transactions before deactivation.
        warehouse = Warehouse.objects.select_for_update().get(pk=self.instance.pk)

        closed = [
            Order.Status.CANCELLED,
            Order.Status.DELIVERED,
            Order.Status.RETURNED,
        ]

        if warehouse.is_active and warehouse.orders.exclude(status__in=closed).exists():
            raise forms.ValidationError(
                "Complete open orders and returns before deactivating this warehouse."
            )

        return active


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    form = WarehouseAdminForm
    list_display = ("id", "name", "area", "is_active")
    search_fields = ("name", "area")
    list_filter = ("is_active",)


@admin.register(Inventory)
class InventoryAdmin(admin.ModelAdmin):
    list_display = ("product", "warehouse", "available", "reserved")
    list_filter = ("warehouse",)
    search_fields = ("product__name", "product__sku")
    readonly_fields = ("available", "reserved")

    def has_change_permission(self, request, obj=None):
        # Prevent changes that could affect existing orders and stock history.
        return False


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("inventory", "type", "quantity", "created_by", "created_at")
    list_filter = ("type", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
